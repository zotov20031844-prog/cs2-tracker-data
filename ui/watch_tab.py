"""Сторінка «Бажане»: скіни, за якими стежите, з цільовою ціною.

Коли ціна на будь-якому маркеті досягає цілі — біля годинника приходить сповіщення (один раз,
поки ціна знову не відійде від цілі). Додати скін: пошук угорі або кнопка «☆ У бажане» на сторінці скіна.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QVBoxLayout, QWidget

import db
from ui.chart_window import show_chart
from ui.common import (ItemSearch, TargetDialog, cell, make_table, money, pct_color, pct_text,
                       photo_cell, spark_cell)
from ui.hub import hub
from ui.theme import AMBER, GREEN, MUTED

HEADERS = ["", "Скін", "Тренд 30 днів", "Ціна зараз", "Ціль", "До цілі", "Від додавання", "Пропозицій", ""]
COL_PHOTO, COL_NAME, COL_TREND, COL_PRICE, COL_TARGET, COL_DIST, COL_SINCE, COL_OFFERS, COL_REMOVE = range(9)


class WatchTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.search = ItemSearch("Додати скін у бажане: почніть вводити назву…")
        self.search.picked.connect(self.add)
        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        self.summary = QLabel()
        self.summary.setObjectName("Hint")
        top.addWidget(self.summary)

        self.table = make_table(HEADERS, spark_col=COL_TREND)
        self.table.cellDoubleClicked.connect(self.on_double)
        self.table.cellClicked.connect(self.on_click)
        self.empty = QLabel("Тут поки порожньо. Знайдіть скін у полі вище або натисніть «☆ У бажане» "
                            "на сторінці скіна, задайте ціль — і програма скаже, коли ціна її досягне.")
        self.empty.setObjectName("Hint")
        self.empty.setWordWrap(True)
        hint = QLabel("Подвійний клік по рядку — сторінка скіна, по колонці «Ціль» — змінити ціль.")
        hint.setObjectName("Hint")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(top)
        layout.addWidget(self.empty)
        layout.addWidget(self.table, 1)
        layout.addWidget(hint)
        hub.watch_changed.connect(self.reload)
        self.reload()

    def add(self, name):
        current = db.watch_get(name)
        dialog = TargetDialog(name, db.best_price(name), current, self)
        if dialog.exec():
            target, direction = dialog.values()
            db.watch_add(name, target, direction)
            hub.watch_changed.emit()

    def reload(self):
        rows = db.get_watch_rows()
        market = db.current_market()
        sparks = db.get_sparklines([r["market_hash_name"] for r in rows], market)
        self.table.setRowCount(len(rows))
        reached = 0
        for i, r in enumerate(rows):
            name = r["market_hash_name"]
            self.table.setItem(i, COL_PHOTO, photo_cell(name, r.get("icon_url")))
            self.table.setItem(i, COL_NAME, cell(name, Qt.AlignLeft, data=name))
            self.table.setItem(i, COL_TREND, spark_cell(sparks.get(name)))
            self.table.setItem(i, COL_PRICE, cell(money(r["price"]), bold=True))
            arrow = "≤" if r["direction"] == "below" else "≥"
            self.table.setItem(i, COL_TARGET, cell(f"{arrow} {money(r['target'])}" if r["target"] else "—",
                                                   tip="Подвійний клік — змінити ціль"))
            if r["reached"]:
                reached += 1
                self.table.setItem(i, COL_DIST, cell("✓ ціль досягнута", color=GREEN, bold=True))
            elif r["distance"] is not None:
                self.table.setItem(i, COL_DIST, cell(f"ще {abs(r['distance']):.1f}%", color=AMBER))
            else:
                self.table.setItem(i, COL_DIST, cell("—", color=MUTED))
            self.table.setItem(i, COL_SINCE, cell(pct_text(r["change"]), color=pct_color(r["change"]),
                                                  tip=f"Ціна при додаванні: {money(r['price_then'])}"))
            self.table.setItem(i, COL_OFFERS, cell(str(r["offers"] or "—")))
            self.table.setItem(i, COL_REMOVE, cell("✕ Прибрати", color=MUTED, tip="Прибрати з бажаного"))
        self.empty.setVisible(not rows)
        self.summary.setText(f"Стежу за {len(rows)} · досягли цілі: {reached}" if rows else "")

    def remove(self, name):
        if QMessageBox.question(self, "Бажане", f"Прибрати «{name}» з бажаного?") == QMessageBox.Yes:
            db.watch_remove(name)
            hub.watch_changed.emit()

    def on_click(self, row, col):
        item = self.table.item(row, COL_NAME)
        if col == COL_REMOVE and item:
            self.remove(item.data(Qt.UserRole))

    def on_double(self, row, col):
        item = self.table.item(row, COL_NAME)
        if not item:
            return
        name = item.data(Qt.UserRole)
        if col == COL_TARGET:
            self.add(name)
        else:
            show_chart(name)
