"""Сторінка «Порівняння»: 2–3 скіни поруч — фото, ціни, «чи вигідно», зміни і спільний графік.

На графіку — зміна ціни у відсотках від початку періоду, щоб дорогий і дешевий скіни було видно
на одній шкалі. Додати скін: пошук угорі або кнопка «⇄ Порівняти» на сторінці скіна.
"""
import time

import pyqtgraph as pg
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)

import db
from api import ext_history
from ui.chart_window import show_chart
from ui.common import ItemSearch, money, pct_color, pct_text
from ui.hub import hub
from ui.theme import BORDER, GREEN, MUTED, RED, SURFACE_2, TEXT_2, AMBER, style_plot
from ui.widgets import IconCache

COLORS = ["#6f9fd8", "#d9a548", "#c77dbb"]
PERIODS = [("7 днів", 7), ("30 днів", 30), ("90 днів", 90), ("1 рік", 365)]
DAY = 24 * 3600
TONE = {"good": GREEN, "fair": TEXT_2, "bad": RED, None: MUTED}


class HistoryLoader(QThread):
    """Фоном докачує історію продажів CSFloat для скінів, у яких її ще немає."""

    done = Signal()

    def __init__(self, names):
        super().__init__()
        self.names = names

    def run(self):
        for name in self.names:
            try:
                if not db.get_ext_history("csfloat", name, 12 * 3600):
                    ext_history.get_history("csfloat", name)
            except Exception:       # немає інтернету / ліміт — графік просто буде з наших знімків
                pass
        self.done.emit()


class CompareCard(QFrame):
    def __init__(self, name, color, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.name = name
        self.info = db.get_item_info(name) or {}
        self.icon_url = self.info.get("icon_url")
        meta = db.get_item_meta(name)
        self.rarity = meta.get("rarity_color")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        head = QHBoxLayout()
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {color}; font-size: 14pt;")
        title = QLabel(name)
        title.setObjectName("SectionTitle")
        title.setWordWrap(True)
        remove = QPushButton("✕")
        remove.setFixedWidth(34)
        remove.setToolTip("Прибрати з порівняння")
        remove.clicked.connect(self.remove)
        head.addWidget(dot, 0, Qt.AlignTop)
        head.addWidget(title, 1)
        head.addWidget(remove, 0, Qt.AlignTop)
        self.photo = QLabel()
        self.photo.setFixedHeight(190)
        self.photo.setAlignment(Qt.AlignCenter)
        layout.addLayout(head)
        layout.addWidget(self.photo)

        prices = db.get_item_prices(name)
        buys = [(p["price"], p["title"]) for p in prices if p["price"]]
        orders = [(p["buy_order"], p["title"]) for p in prices if p["buy_order"]]
        buy = min(buys) if buys else (None, "")
        sell = max(orders) if orders else (None, "")
        verdict = db.item_verdict(name, buy[0])
        grid = QGridLayout()
        grid.setVerticalSpacing(6)
        rows = [
            ("Купити від", f"<b style='font-size:13pt'>{money(buy[0])}</b> <span style='color:{MUTED}'>{buy[1]}</span>"),
            ("Продати одразу", f"<b style='color:{GREEN}'>{money(sell[0])}</b> <span style='color:{MUTED}'>{sell[1]}</span>"),
            ("Чи вигідно", f"<b style='color:{TONE[verdict['tone']]}'>{verdict['label']}</b>"),
            ("Від сер. 30 дн.", f"<span style='color:{pct_color(verdict['vs_30'], True)}'>{pct_text(verdict['vs_30'])}</span>"),
            ("Від сер. 90 дн.", f"<span style='color:{pct_color(verdict['vs_90'], True)}'>{pct_text(verdict['vs_90'])}</span>"),
            ("Рідкість", f"<span style='color:{self.rarity or MUTED}'>●</span> {meta.get('rarity_ua') or '—'}"),
            ("Якість", meta.get("wear_ua") or "—"),
            ("Пропозицій", str(sum(p["offers"] or 0 for p in prices) or "—")),
        ]
        self.change_labels = {}
        for label in ("24 год", "7 днів", "30 днів"):
            value = QLabel("—")
            value.setTextFormat(Qt.RichText)
            self.change_labels[label] = value
        for i, (key, value) in enumerate(rows):
            k = QLabel(key)
            k.setObjectName("Hint")
            v = QLabel(value)
            v.setTextFormat(Qt.RichText)
            grid.addWidget(k, i, 0)
            grid.addWidget(v, i, 1, Qt.AlignRight)
        for j, (label, value) in enumerate(self.change_labels.items()):
            k = QLabel(f"Зміна {label}")
            k.setObjectName("Hint")
            grid.addWidget(k, len(rows) + j, 0)
            grid.addWidget(value, len(rows) + j, 1, Qt.AlignRight)
        layout.addLayout(grid)
        open_button = QPushButton("Сторінка скіна →")
        open_button.clicked.connect(lambda: show_chart(name))
        layout.addStretch(1)
        layout.addWidget(open_button)
        self.set_photo()
        IconCache.instance().loaded.connect(self.on_icon)
        self.fill_changes()

    def fill_changes(self):
        points, _ = db.get_best_history(self.name, days=30)
        now = time.time()
        for label, days in (("24 год", 1), ("7 днів", 7), ("30 днів", 30)):
            old = next((p for p in points if p[0] >= now - days * DAY), None)
            pct = db.percent_change(points[-1][1], old[1]) if points and old and old is not points[-1] else None
            self.change_labels[label].setText(f"<b style='color:{pct_color(pct)}'>{pct_text(pct)}</b>")

    def set_photo(self):
        self.photo.setPixmap(IconCache.instance().scaled(self.icon_url, 300, 190, self.devicePixelRatioF(),
                                                         "l", 10, self.rarity))

    def on_icon(self, url):
        if url == self.icon_url:
            self.set_photo()

    def remove(self):
        db.set_compare([n for n in db.get_compare() if n != self.name])
        hub.compare_changed.emit()


class CompareTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.loader = None
        self.search = ItemSearch("Додати скін до порівняння (до 3)…")
        self.search.picked.connect(self.add)
        clear = QPushButton("Очистити")
        clear.clicked.connect(lambda: (db.set_compare([]), hub.compare_changed.emit()))
        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        top.addWidget(clear)

        self.cards_box = QHBoxLayout()
        self.cards_box.setSpacing(12)
        self.empty = QLabel("Додайте 2–3 скіни: пошуком вище або кнопкою «⇄ Порівняти» на сторінці скіна.")
        self.empty.setObjectName("Hint")

        chart_card = QFrame()
        chart_card.setObjectName("Card")
        chart_layout = QVBoxLayout(chart_card)
        chart_layout.setContentsMargins(16, 12, 16, 10)
        head = QHBoxLayout()
        title = QLabel("Зміна ціни, %")
        title.setObjectName("SectionTitle")
        self.chart_note = QLabel()
        self.chart_note.setObjectName("CardNote")
        head.addWidget(title)
        head.addSpacing(8)
        head.addWidget(self.chart_note, 0, Qt.AlignVCenter)
        head.addStretch(1)
        self.period_group = QButtonGroup(self)
        for i, (label, _) in enumerate(PERIODS):
            button = QPushButton(label)
            button.setObjectName("Segment")
            button.setCheckable(True)
            self.period_group.addButton(button, i)
            head.addWidget(button)
        self.period_group.button(1).setChecked(True)
        self.period_group.idClicked.connect(lambda _i: self.draw())
        self.plot = pg.PlotWidget(axisItems={"bottom": pg.DateAxisItem()})
        style_plot(self.plot)
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        self.plot.setMinimumHeight(260)
        self.plot.addLine(y=0, pen=pg.mkPen(BORDER, width=1))
        chart_layout.addLayout(head)
        chart_layout.addWidget(self.plot, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addLayout(top)
        layout.addWidget(self.empty)
        layout.addLayout(self.cards_box, 3)
        layout.addWidget(chart_card, 2)
        hub.compare_changed.connect(self.reload)
        self.reload()

    def add(self, name):
        db.compare_add(name)
        hub.compare_changed.emit()

    def reload(self):
        while self.cards_box.count():
            item = self.cards_box.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        self.names = db.get_compare()
        for i, name in enumerate(self.names):
            self.cards_box.addWidget(CompareCard(name, COLORS[i % len(COLORS)]), 1)
        for _ in range(len(self.names), db.COMPARE_MAX):
            slot = QLabel("+ додайте скін")
            slot.setAlignment(Qt.AlignCenter)
            slot.setStyleSheet(f"border: 1px dashed {BORDER}; border-radius: 10px; color: {MUTED};"
                               f" background: transparent;")
            self.cards_box.addWidget(slot, 1)
        self.empty.setVisible(not self.names)
        self.draw()
        missing = [n for n in self.names if not db.get_ext_history("csfloat", n, 12 * 3600)]
        if missing and (self.loader is None or not self.loader.isRunning()):
            self.loader = HistoryLoader(missing)
            self.loader.done.connect(self.draw)
            self.loader.start()

    def draw(self):
        for item in list(self.plot.listDataItems()):
            self.plot.removeItem(item)
        days = PERIODS[max(self.period_group.checkedId(), 0)][1]
        since = time.time() - days * DAY
        sources = set()
        for i, name in enumerate(self.names):
            points, source = db.get_best_history(name, days=days)
            points = [p for p in points if p[0] >= since]
            if len(points) < 2:
                continue
            sources.add(source)
            base = points[0][1]
            self.plot.plot([p[0] for p in points], [(p[1] - base) * 100 / base for p in points],
                           pen=pg.mkPen(COLORS[i % len(COLORS)], width=2.4))
        self.chart_note.setText("за даними: " + ", ".join(sorted(sources)) if sources else
                                "історії поки немає — вона докачується з CSFloat")

    def shutdown(self):
        if self.loader is not None and self.loader.isRunning():
            self.loader.wait(2000)


__all__ = ["CompareTab", "AMBER", "SURFACE_2"]
