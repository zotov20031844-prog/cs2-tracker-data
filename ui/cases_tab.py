"""Сторінка «Кейси й наліпки».

Кейси: ліворуч список кейсів і капсул з цінами, праворуч — що в них може випасти
(колір — рідкість, ціна — найдешевша якість на маркетах). Наліпки й брелоки — окремою таблицею.
Вміст кейсів — з відкритої бази ByMykel/CSGO-API (через GitHub-збирач).
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

import db
from ui.chart_window import show_chart
from ui.common import ItemSearch, cell, make_table, money, photo_cell, spark_cell
from ui.theme import BORDER, MUTED, SURFACE, TEXT_2
from ui.widgets import IconCache

RARITY_RANK = {"Consumer Grade": 0, "Industrial Grade": 1, "Mil-Spec Grade": 2, "Restricted": 3,
               "Classified": 4, "Covert": 5, "Extraordinary": 6, "Contraband": 7}


class SkinTile(QFrame):
    """Плитка предмета у вмісті кейса."""

    def __init__(self, item, parent=None):
        super().__init__(parent)
        self.item = item
        color = item.get("color") or BORDER
        self.setStyleSheet(f"SkinTile {{ background: {SURFACE}; border: 1px solid {BORDER};"
                           f" border-bottom: 2px solid {color}; border-radius: 8px; }}"
                           f"SkinTile:hover {{ border-color: #4a4a4a; border-bottom: 2px solid {color}; }}")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(196, 196)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(4)
        self.photo = QLabel()
        self.photo.setFixedSize(176, 112)
        layout.addWidget(self.photo)
        name = QLabel(item["name"])
        name.setWordWrap(True)
        name.setStyleSheet("background: transparent; font-weight: 600;")
        price = QLabel("від " + money(item["price"]) if item.get("price") else "немає пропозицій")
        price.setStyleSheet(f"background: transparent; color: {TEXT_2 if item.get('price') else MUTED};")
        layout.addWidget(name)
        layout.addStretch(1)
        layout.addWidget(price)
        self.set_photo()
        IconCache.instance().loaded.connect(self.on_icon)

    def set_photo(self):
        self.photo.setPixmap(IconCache.instance().scaled(self.item.get("icon_url"), 176, 112,
                                                         self.devicePixelRatioF(), "s", 8, self.item.get("color")))

    def on_icon(self, url):
        if url == self.item.get("icon_url"):
            self.set_photo()

    def mouseDoubleClickEvent(self, _event):
        wanted = self.item["name"] + " ("
        for name in db.search_item_names(self.item["name"], limit=20):
            if name["market_hash_name"].startswith(wanted):
                show_chart(name["market_hash_name"])
                return


class CasesTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.cases = []
        self.mode = QButtonGroup(self)
        top = QHBoxLayout()
        for i, label in enumerate(("Кейси й капсули", "Наліпки й брелоки")):
            button = QPushButton(label)
            button.setObjectName("Segment")
            button.setCheckable(True)
            self.mode.addButton(button, i)
            top.addWidget(button)
        self.mode.button(0).setChecked(True)
        top.addStretch(1)
        self.search = ItemSearch("Знайти кейс або наліпку…")
        self.search.picked.connect(show_chart)
        self.search.setFixedWidth(360)
        top.addWidget(self.search)

        # ---- кейси
        self.case_table = make_table(["", "Кейс", "Ціна", "Пропоз."], spark_col=None)
        self.case_table.setFixedWidth(520)
        self.case_table.currentCellChanged.connect(lambda row, *_: self.show_case(row))
        self.case_table.cellDoubleClicked.connect(
            lambda row, _c: show_chart(self.case_table.item(row, 1).data(Qt.UserRole)))
        self.case_title = QLabel()
        self.case_title.setObjectName("SectionTitle")
        self.case_note = QLabel()
        self.case_note.setObjectName("Hint")
        self.case_note.setWordWrap(True)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(10)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.grid_host)
        right = QFrame()
        right.setObjectName("Card")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(16, 12, 16, 12)
        right_layout.addWidget(self.case_title)
        right_layout.addWidget(self.case_note)
        right_layout.addWidget(scroll, 1)
        cases_page = QWidget()
        cases_layout = QHBoxLayout(cases_page)
        cases_layout.setContentsMargins(0, 0, 0, 0)
        cases_layout.setSpacing(12)
        cases_layout.addWidget(self.case_table)
        cases_layout.addWidget(right, 1)

        # ---- наліпки
        self.sticker_table = make_table(["", "Предмет", "Тренд 30 днів", "Ціна від", "Пропозицій"], spark_col=2)
        self.sticker_table.cellDoubleClicked.connect(
            lambda row, _c: show_chart(self.sticker_table.item(row, 1).data(Qt.UserRole)))

        self.pages = QStackedWidget()
        self.pages.addWidget(cases_page)
        self.pages.addWidget(self.sticker_table)
        self.mode.idClicked.connect(self.on_mode)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addLayout(top)
        layout.addWidget(self.pages, 1)
        self.loaded = False

    def showEvent(self, event):
        if not self.loaded:            # вміст збирається лише коли сторінку відкрили
            self.reload()
        super().showEvent(event)

    def on_mode(self, index):
        self.pages.setCurrentIndex(index)
        if index == 1 and self.sticker_table.rowCount() == 0:
            self.fill_stickers()

    def reload(self):
        if not self.isVisible():
            self.loaded = False
            return
        self.loaded = True
        self.cases = sorted(db.get_cases(), key=lambda c: -(c["offers"] or 0))
        current = self.case_table.currentRow()
        self.case_table.setRowCount(len(self.cases))
        for i, c in enumerate(self.cases):
            self.case_table.setItem(i, 0, photo_cell(c["name"], c.get("icon_url")))
            self.case_table.setItem(i, 1, cell(c["name"], Qt.AlignLeft, data=c["name"]))
            self.case_table.setItem(i, 2, cell(money(c["price"]), bold=True))
            self.case_table.setItem(i, 3, cell(str(c["offers"] or "—")))
        if not self.cases:
            self.case_title.setText("Вміст кейсів ще не завантажено")
            self.case_note.setText("Він приходить з GitHub разом з картинками — натисніть «Оновити ціни».")
        elif current < 0:
            self.case_table.selectRow(0)
        if self.pages.currentIndex() == 1:
            self.fill_stickers()

    def show_case(self, row):
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        if row < 0 or row >= len(self.cases):
            return
        case = self.cases[row]
        contents = sorted(case["contents"], key=lambda c: (-RARITY_RANK.get(c["rarity"], 0), -(c["price"] or 0)))
        self.case_title.setText(f"{case['name']} — {money(case['price'])}")
        rare = case.get("rare") or []
        note = f"{len(contents)} скінів"
        if rare:
            kinds = sorted({r.split(" | ")[0] for r in rare})
            note += f" + рідкісний предмет ★ ({', '.join(kinds[:6])}{'…' if len(kinds) > 6 else ''})"
        self.case_note.setText(note + ". Подвійний клік по плитці — сторінка скіна.")
        columns = max(1, (self.grid_host.width() - 10) // 206)
        for i, item in enumerate(contents):
            self.grid.addWidget(SkinTile(item), i // columns, i % columns)

    def fill_stickers(self):
        rows = db.get_stickers(1500)
        sparks = db.get_sparklines([r["market_hash_name"] for r in rows[:300]], db.current_market())
        self.sticker_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            name = r["market_hash_name"]
            self.sticker_table.setItem(i, 0, photo_cell(name, r.get("icon_url")))
            self.sticker_table.setItem(i, 1, cell(name, Qt.AlignLeft, data=name))
            self.sticker_table.setItem(i, 2, spark_cell(sparks.get(name)))
            self.sticker_table.setItem(i, 3, cell(money(r["price"]), bold=True))
            self.sticker_table.setItem(i, 4, cell(str(r["offers"] or "—")))
