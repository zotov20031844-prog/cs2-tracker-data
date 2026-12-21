"""Сторінка скіна (як на маркетах): велике фото, опис, ціни кожної якості, маркети і графік.

Відкривається окремим вікном на весь екран і показує все одразу з локальної бази — без очікування.
Угорі — велике фото з кольором рідкості, тип / рідкість / якість / діапазон float / колекція,
найнижча ціна купівлі й найвищий ордер на продаж, зміна ціни за 24 год / 7 / 30 днів.
Під ними — плитки якостей (Прямо з заводу … Закалене в боях): скільки пропозицій і від якої ціни;
клік по плитці або по «Звичайний / StatTrak™ / Сувенірний» перемикає сторінку на той предмет.
Нижче ліворуч — графік. Кнопки 24 год / 7 днів / 30 днів / 90 днів / 1 рік / 5 років / Усе
показують ціни саме за цей період:
  * синя лінія — ціна на Skinport (ваші знімки + GitHub-збирач);
  * фіолетова лінія — ціна на Market.CSGO (ваші знімки + GitHub-збирач);
  * помаранчева лінія — середня ціна продажу на CSFloat за кожен день (історія з 2020 року);
  * бірюзова лінія — середня ціна продажу на DMarket (по тижнях за рік, по днях за місяць).
Праворуч — таблиця «де купити / де продати» по всіх маркетах:
  * «Купити» — найдешевша пропозиція (стільки заплатите ви);
  * «Продати одразу» — найвищий ордер на купівлю (стільки отримаєте, якщо продати миттєво).

Перемикач «Статистика продажів Skinport» додає таблицю продажів за періоди,
смугу мін–макс і медіану продажів за вибраний період.
"""
import time
from contextlib import closing
from datetime import datetime
from urllib.parse import quote

import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QFrame,
                               QGridLayout, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

import currency
import db
from api import ext_history
from ui.app_icon import make_app_icon
from ui.theme import (AMBER, BG, BORDER, BORDER_STRONG, FONT_FAMILY, GREEN, MARKET_COLORS, MUTED,
                      RED, SURFACE, SURFACE_2, TEXT, TEXT_2, fill_brush, style_plot)
from core import calc
from ui.hub import hub
from ui.widgets import IconCache

DAY = 24 * 3600
# (назва кнопки, секунди (None — усе), суфікс колонок статистики Skinport)
PERIODS = [("24 год", DAY, "24h"), ("7 днів", 7 * DAY, "7d"), ("30 днів", 30 * DAY, "30d"),
           ("90 днів", 90 * DAY, "90d"), ("1 рік", 365 * DAY, None), ("5 років", 5 * 365 * DAY, None),
           ("Усе", None, None)]
STAT_PERIODS = [p for p in PERIODS if p[2]]

# Лінії графіка: ключ -> (назва в легенді, колір, заливка або None)
LINES = {
    "skinport": ("Skinport", MARKET_COLORS["skinport"], 30),
    "csgomarket": ("Market.CSGO", MARKET_COLORS["csgomarket"], 22),
    "csfloat": ("CSFloat (продажі)", MARKET_COLORS["csfloat"], None),
    "dmarket": ("DMarket (продажі)", MARKET_COLORS["dmarket"], None),
}
OWN_LINES = ("skinport", "csgomarket")     # з наших знімків
EXT_LINES = ("csfloat", "dmarket")         # з сайтів, завантажуються у фоні

_open_windows = {}  # назва предмета -> вікно (щоб не відкривати те саме двічі)


def show_chart(name, parent=None):
    """Відкрити (або підняти наверх) сторінку скіна — на весь екран."""
    window = _open_windows.get(name)
    if window is None:
        window = ChartWindow(name)
        _open_windows[name] = window
    window.showMaximized()
    window.raise_()
    window.activateWindow()
    return window


class ChartWindow(QWidget):
    """Окреме вікно зі сторінкою скіна. Перемикання якості / StatTrak — у тому ж вікні."""

    def __init__(self, name):
        super().__init__(None, Qt.Window)
        self.name = name
        self.page = None
        self.old_pages = []
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowIcon(make_app_icon())
        self.resize(1440, 900)
        from ui.background import Backdrop
        self.setStyleSheet(f"ChartWindow {{ background: {BG}; }}"
                           "QScrollArea, QScrollArea > QWidget > QWidget, QWidget#PageHost { background: transparent; }")
        backdrop = Backdrop()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.viewport().setAutoFillBackground(False)
        inner = QVBoxLayout(backdrop)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.addWidget(self.scroll)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(backdrop)
        from ui.snow import attach_snow
        self.snow = attach_snow(backdrop)
        self.go(name)

    def go(self, name):
        if self.page is not None:
            self.page.stop()
            self.old_pages.append(self.page)      # потік історії ще може працювати — тримаємо
            self.scroll.takeWidget()
            self.page.hide()
        _open_windows.pop(self.name, None)
        self.name = name
        _open_windows[name] = self
        self.setWindowTitle(f"{name} — CS2 Skin Tracker")
        self.page = ItemPage(name)
        self.page.setObjectName("PageHost")
        self.page.open_item.connect(self.go)
        self.scroll.setWidget(self.page)
        self.old_pages = [p for p in self.old_pages if p.busy()]

    def closeEvent(self, event):
        _open_windows.pop(self.name, None)
        for page in [self.page, *self.old_pages]:
            if page is not None:
                page.stop(wait=True)
        super().closeEvent(event)


WEAR_COLORS = {"Factory New": "#6fb3d2", "Minimal Wear": "#7fc48a", "Field-Tested": "#d4bf62",
               "Well-Worn": "#d99a5f", "Battle-Scarred": "#e0645c"}


class FloatBar(QWidget):
    """Шкала зносу 0…1: п'ять зон якості, діапазон цього скіна і зона вибраної якості."""

    def __init__(self, min_float, max_float, wear, parent=None):
        super().__init__(parent)
        self.min_float = 0.0 if min_float is None else float(min_float)
        self.max_float = 1.0 if max_float is None else float(max_float)
        self.wear = wear
        self.setFixedHeight(34)
        self.setMinimumWidth(220)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width() - 2
        bar = QRectF(1, 6, w, 8)
        for wear, (lo, hi) in db.WEAR_FLOATS.items():
            color = QColor(WEAR_COLORS[wear])
            if not (hi > self.min_float and lo < self.max_float):
                color.setAlpha(45)                 # цей скін не буває такої якості
            elif wear != self.wear and self.wear:
                color.setAlpha(150)
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawRect(QRectF(1 + w * lo, bar.y(), w * (hi - lo), bar.height()))
        # межі діапазону скіна
        p.setPen(QPen(QColor(TEXT), 2))
        for value in (self.min_float, self.max_float):
            x = 1 + w * value
            p.drawLine(QPointF(x, 2), QPointF(x, 18))
        p.setPen(QColor(MUTED))
        font = p.font()
        font.setPointSizeF(font.pointSizeF() * 0.85)
        p.setFont(font)
        p.drawText(QRectF(0, 18, w, 16), Qt.AlignLeft | Qt.AlignVCenter, "0.00")
        p.drawText(QRectF(0, 18, w + 1, 16), Qt.AlignRight | Qt.AlignVCenter, "1.00")
        p.setPen(QColor(TEXT_2))
        p.drawText(QRectF(0, 18, w, 16), Qt.AlignHCenter | Qt.AlignVCenter,
                   f"цей скін: {self.min_float:.2f} – {self.max_float:.2f}")
        p.end()


class RangeBar(QWidget):
    """Діапазон ціни за 90 днів: мінімум ─── середня за 30 днів ─── максимум, і де ціна зараз."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.low = self.high = self.price = self.avg = None
        self.setFixedHeight(46)

    def set_values(self, low, high, price, avg):
        self.low, self.high, self.price, self.avg = low, high, price, avg
        self.update()

    def paintEvent(self, _event):
        if self.low is None or self.high is None or self.high <= self.low or not self.price:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width() - 16
        x0 = 8
        y = 14

        def pos(value):
            return x0 + w * min(max((value - self.low) / (self.high - self.low), 0), 1)

        gradient = QLinearGradient(x0, 0, x0 + w, 0)
        gradient.setColorAt(0, QColor(GREEN))
        gradient.setColorAt(0.5, QColor(MUTED))
        gradient.setColorAt(1, QColor(RED))
        p.setPen(Qt.NoPen)
        p.setBrush(gradient)
        p.drawRoundedRect(QRectF(x0, y, w, 6), 3, 3)
        if self.avg:
            p.setPen(QPen(QColor(TEXT_2), 1, Qt.DashLine))
            p.drawLine(QPointF(pos(self.avg), y - 5), QPointF(pos(self.avg), y + 11))
        p.setPen(QPen(QColor(BG), 2))
        p.setBrush(QColor(TEXT))
        p.drawEllipse(QPointF(pos(self.price), y + 3), 7, 7)
        p.setPen(QColor(MUTED))
        p.drawText(QRectF(0, y + 12, w + 16, 18), Qt.AlignLeft | Qt.AlignVCenter, f"мін. 90 дн. {money(self.low)}")
        p.drawText(QRectF(0, y + 12, w + 16, 18), Qt.AlignRight | Qt.AlignVCenter, f"макс. {money(self.high)}")
        if self.avg:
            p.drawText(QRectF(0, y + 12, w + 16, 18), Qt.AlignHCenter | Qt.AlignVCenter,
                       f"┆ середня 30 дн. {money(self.avg)}")
        p.end()


class WearTile(QPushButton):
    """Плитка якості: «Прямо з заводу / 87 пропозицій від $4 823»."""

    def __init__(self, variant, parent=None):
        super().__init__(parent)
        self.variant = variant
        self.setCheckable(True)
        self.setChecked(variant["current"])
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(64)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        color = WEAR_COLORS[variant["wear"]]
        price = variant["price"]
        offers = variant["offers"]
        if price is None:
            sub = "немає пропозицій"
            self.setEnabled(variant["current"])
        else:
            sub = f"{offers} пропоз. від {currency.money(price)}" if offers else f"від {currency.money(price)}"
        self.setText("")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 8, 12, 8)
        layout.setSpacing(2)
        title = QLabel(f"{variant['ua']}  <span style='color:{MUTED}'>{variant['short']}</span>")
        title.setTextFormat(Qt.RichText)
        title.setStyleSheet(f"color: {color}; font-weight: 600; background: transparent;")
        note = QLabel(sub)
        note.setStyleSheet(f"color: {TEXT_2 if price else MUTED}; background: transparent;")
        for label in (title, note):
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            layout.addWidget(label)
        self.setStyleSheet(
            f"QPushButton {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 0; text-align: left; }}"
            f"QPushButton:hover {{ background: {SURFACE_2}; }}"
            f"QPushButton:checked {{ background: {SURFACE_2}; border-bottom: 2px solid {color}; }}")


def money(value):
    """Ціна (у доларах з бази) у вибраній валюті."""
    return currency.money(value)


def disp(value):
    """Число для графіка у вибраній валюті."""
    return currency.to_display(value)


def duration_text(seconds):
    """Людський запис тривалості: 40 хв, 5 год, 3 дні, 2 роки."""
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{max(minutes, 1)} хв"
    hours = minutes // 60
    if hours < 48:
        return f"{hours} год"
    days = hours // 24
    if days < 730:
        return f"{days} дн."
    return f"{days / 365:.1f} р."


def change_html(new, old):
    pct = db.percent_change(new, old)
    if pct is None:
        return "—"
    color = GREEN if pct > 0 else RED if pct < 0 else MUTED
    return f"<b style='color:{color}'>{pct:+.1f}% ({currency.money(new - old, sign=True)})</b>"


class ExtHistoryWorker(QThread):
    """Фоновий потік: качає історію продажів з CSFloat і DMarket для одного предмета."""

    loaded = Signal(str, list)     # джерело, точки
    failed = Signal(str)

    def __init__(self, name):
        super().__init__()
        self.name = name

    def run(self):
        for source in EXT_LINES:
            try:
                self.loaded.emit(source, ext_history.get_history(source, self.name))
            except ext_history.ExtHistoryError as error:
                self.failed.emit(str(error))
            except Exception as error:   # будь-яка несподівана помилка — не падаємо
                self.failed.emit(f"{ext_history.SOURCES[source]}: неочікувана помилка: {error}")


class ItemPage(QWidget):
    """Уся сторінка одного скіна (лежить у вікні ChartWindow)."""

    open_item = Signal(str)        # перейти на інший варіант (якість / StatTrak)

    def __init__(self, name, parent=None):
        super().__init__(parent)
        self.name = name
        self.info = db.get_item_info(name) or {"market_hash_name": name}
        self.history = {m: [(p[0], p[1]) for p in db.get_price_history(name, m)] for m in OWN_LINES}
        self.history.update({m: [] for m in EXT_LINES})
        self.visible = {m: [] for m in LINES}
        self.ext_errors = []
        self.ext_pending = True

        self.market = db.current_market()
        self.meta = db.get_item_meta(name)
        self.icon_url = self.info.get("icon_url")
        hero = self.build_hero()
        wears_row = self.build_wears()

        # ---- кнопки періоду і перемикачі ліній
        period_row = QHBoxLayout()
        self.period_group = QButtonGroup(self)
        for index, (label, _, _) in enumerate(PERIODS):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setObjectName("Segment")
            button.setMinimumWidth(70)
            button.setCursor(Qt.PointingHandCursor)
            self.period_group.addButton(button, index)
            period_row.addWidget(button)
        period_row.addSpacing(20)
        self.show_stats = QCheckBox("Статистика продажів Skinport")
        self.show_stats.toggled.connect(self.draw)
        period_row.addWidget(self.show_stats)
        period_row.addStretch()
        self.period_group.idToggled.connect(lambda _id, checked: checked and self.draw())

        lines_row = QHBoxLayout()
        lines_row.addWidget(QLabel("Лінії:"))
        self.line_checks = {}
        for key, (label, color, _) in LINES.items():
            check = QCheckBox(label)
            check.setChecked(True)
            check.setStyleSheet(f"QCheckBox {{ color: {color}; font-weight: bold; }}")
            check.toggled.connect(self.draw)
            self.line_checks[key] = check
            lines_row.addWidget(check)
        lines_row.addStretch()

        # ---- підсумок за період (великим шрифтом)
        self.summary = QLabel()
        self.summary.setStyleSheet("font-size: 12pt; padding: 2px 0;")
        self.summary.setTextFormat(Qt.RichText)

        # ---- таблиця статистики продажів Skinport (схована, поки не ввімкнуто перемикач)
        self.stats = QTableWidget(len(STAT_PERIODS), 6)
        self.stats.setHorizontalHeaderLabels(["Період", "Мін.", "Медіана", "Середня", "Макс.",
                                              "Продано на Skinport"])
        self.stats.verticalHeader().setVisible(False)
        self.stats.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.stats.setSelectionMode(QAbstractItemView.NoSelection)
        self.stats.setFocusPolicy(Qt.NoFocus)
        self.stats.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.stats.verticalHeader().setDefaultSectionSize(26)
        self.stats.setFixedHeight(26 * len(STAT_PERIODS) + 32)
        self.stats.hide()

        # ---- графік
        self.plot = pg.PlotWidget(axisItems={"bottom": pg.DateAxisItem()})
        style_plot(self.plot)
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        axis_font = QFont()
        axis_font.setPointSize(10)
        for side in ("left", "bottom"):
            self.plot.getAxis(side).setTickFont(axis_font)
        self.plot.getAxis("left").setWidth(72)
        legend = self.plot.addLegend(offset=(15, 10), labelTextSize="10pt", labelTextColor=TEXT_2)
        legend.setBrush(pg.mkBrush(27, 27, 27, 220))

        self.band_low = pg.PlotDataItem([], [])
        self.band_high = pg.PlotDataItem([], [])
        self.band = pg.FillBetweenItem(self.band_low, self.band_high,
                                       brush=QBrush(QColor(231, 229, 224, 18)))
        self.plot.addItem(self.band)
        self.period_median = self.plot.plot([], [], name=None,
                                            pen=pg.mkPen(TEXT_2, width=1, style=Qt.DashLine))

        self.curves = {}
        self.end_labels = {}
        self.end_dots = {}
        for key, (label, color, fill) in LINES.items():
            if fill:
                curve = self.plot.plot([], [], name=label, pen=pg.mkPen(color, width=2.5),
                                       fillLevel=0, brush=fill_brush(color, fill))
            else:
                curve = self.plot.plot([], [], name=label, pen=pg.mkPen(color, width=2))
            self.curves[key] = curve
            dot = pg.ScatterPlotItem(size=9, brush=pg.mkBrush(color), pen=pg.mkPen(SURFACE, width=2))
            self.plot.addItem(dot)
            self.end_dots[key] = dot
            end_label = pg.TextItem(color=color, anchor=(1, 1.2))
            end_label.setFont(QFont(FONT_FAMILY, 11, QFont.DemiBold))
            self.plot.addItem(end_label)
            self.end_labels[key] = end_label

        # Лінія під курсором і точки на кривих
        self.vline = pg.InfiniteLine(angle=90, movable=False,
                                     pen=pg.mkPen(BORDER_STRONG, width=1, style=Qt.DashLine))
        self.plot.addItem(self.vline, ignoreBounds=True)
        self.hover = pg.ScatterPlotItem(size=10, pen=pg.mkPen(SURFACE, width=2))
        self.plot.addItem(self.hover)
        # Підписи ціни прямо на лініях біля курсора + дата внизу вертикальної лінії
        self.hover_labels = {}
        for key, (_, color, _) in LINES.items():
            label = pg.TextItem(color=BG, fill=pg.mkBrush(color), border=pg.mkPen(color))
            label.setFont(QFont(FONT_FAMILY, 10, QFont.DemiBold))
            label.setZValue(50)
            label.hide()
            self.plot.addItem(label, ignoreBounds=True)
            self.hover_labels[key] = label
        self.date_label = pg.TextItem(color=TEXT, fill=pg.mkBrush(35, 35, 35, 240),
                                      border=pg.mkPen(BORDER_STRONG), anchor=(0.5, 1))
        self.date_label.setFont(QFont(FONT_FAMILY, 10))
        self.date_label.setZValue(50)
        self.date_label.hide()
        self.plot.addItem(self.date_label, ignoreBounds=True)
        self.plot.scene().sigMouseMoved.connect(self.on_mouse_moved)

        self.cursor_label = QLabel("Наведіть мишку на графік — ціни з'являться прямо на лініях.")
        self.cursor_label.setObjectName("Hint")

        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"color: {AMBER};")

        left_card = QFrame()
        left_card.setObjectName("Card")
        left = QVBoxLayout(left_card)
        left.setContentsMargins(16, 14, 16, 12)
        left.addLayout(period_row)
        left.addLayout(lines_row)
        left.addWidget(self.summary)
        left.addWidget(self.stats)
        left.addWidget(self.plot, 1)
        left.addWidget(self.cursor_label)
        left.addWidget(self.note)

        # ---- праворуч: де купити / де продати
        right_box = QFrame()
        right_box.setObjectName("Card")
        right = QVBoxLayout(right_box)
        right.setContentsMargins(16, 14, 16, 12)
        markets_title = QLabel("Ціни на всіх маркетах")
        markets_title.setObjectName("SectionTitle")
        self.best_label = QLabel()
        self.best_label.setTextFormat(Qt.RichText)
        self.best_label.setWordWrap(True)
        self.best_label.setStyleSheet("font-size: 11pt;")
        self.markets = QTableWidget(0, 5)
        self.markets.setHorizontalHeaderLabels(["Маркет", "Вид", "Купити", "Продати\nодразу",
                                                "Пропоз."])
        tips = ["", "P2P — гравці продають гравцям; магазин — продає сам сайт; "
                    "обмінник — сайт для обміну (трейд-бот)",
                "Найдешевша пропозиція — стільки заплатите ви",
                "Найвищий ордер на купівлю — стільки отримаєте, якщо продати миттєво "
                "(є лише на BUFF163, CSFloat, C5Game і Market.CSGO)",
                "Скільки таких предметів зараз виставлено на продаж"]
        for col, tip in enumerate(tips):
            self.markets.horizontalHeaderItem(col).setToolTip(tip)
        self.markets.verticalHeader().setVisible(False)
        self.markets.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.markets.setSelectionMode(QAbstractItemView.NoSelection)
        self.markets.setFocusPolicy(Qt.NoFocus)
        self.markets.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.markets.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.markets.verticalHeader().setDefaultSectionSize(32)
        self.markets.setShowGrid(False)
        self.markets.setStyleSheet("QTableWidget { border: none; font-size: 10.5pt; }")
        markets_note = QLabel(
            "Комісії маркетів тут не віднято: при продажі через оголошення сайт забирає свій відсоток. "
            "Для обмінників (CS.MONEY, Loot.farm) показано, за скільки сайт віддає предмет; "
            "ваш предмет при обміні він зазвичай оцінює нижче. Ціни BUFF163, CSFloat, C5Game, "
            "YouPin, CSGOEmpire і CS.MONEY — з відкритих файлів розширення CSGO Trader, "
            "оновлюються щогодини через GitHub.")
        markets_note.setWordWrap(True)
        markets_note.setObjectName("Hint")
        right.addWidget(markets_title)
        right.addWidget(self.best_label)
        right.addWidget(self.markets, 1)
        right.addWidget(markets_note)
        right_box.setMinimumWidth(480)
        right_box.setMaximumWidth(620)

        body = QHBoxLayout()
        body.setSpacing(14)
        body.addWidget(left_card, 1)
        body.addWidget(right_box)

        left_card.setMinimumHeight(560)
        right_box.setMinimumHeight(560)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 26, 36, 28)
        layout.setSpacing(20)
        layout.addLayout(hero)
        if wears_row is not None:
            layout.addWidget(wears_row)
        layout.addLayout(self.build_insights())
        layout.addLayout(body, 1)

        self.fill_markets()
        self.period_group.button(1).setChecked(True)  # за замовчуванням 7 днів

        # Довга історія з CSFloat і DMarket — у фоні, щоб вікно не зависало
        self.worker = ExtHistoryWorker(name)
        self.worker.loaded.connect(self.on_ext_loaded)
        self.worker.failed.connect(self.on_ext_failed)
        self.worker.finished.connect(self.on_ext_finished)
        self.worker.start()

    # ------------------------------------------------------------ верх сторінки

    def build_hero(self):
        name, meta = self.name, self.meta
        rarity_color = meta.get("rarity_color")

        # ---- заголовок: назва + копіювати + посилання на маркети
        title = QLabel(name)
        title.setObjectName("PageTitle")
        title.setWordWrap(True)
        title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        copy_button = QPushButton("Копіювати назву")
        copy_button.setCursor(Qt.PointingHandCursor)
        copy_button.clicked.connect(lambda: (QApplication.clipboard().setText(name),
                                             copy_button.setText("Скопійовано ✓")))
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(title, 1)
        self.watch_button = QPushButton()
        self.watch_button.setCursor(Qt.PointingHandCursor)
        self.watch_button.clicked.connect(self.toggle_watch)
        self.update_watch_button()
        compare_button = QPushButton("⇄ Порівняти")
        compare_button.setCursor(Qt.PointingHandCursor)
        compare_button.setToolTip("Додати на сторінку «Порівняння» (до 3 скінів)")
        compare_button.clicked.connect(lambda: (db.compare_add(name), hub.compare_changed.emit(),
                                                compare_button.setText("⇄ Додано до порівняння ✓")))
        deal_button = QPushButton("+ Угода")
        deal_button.setCursor(Qt.PointingHandCursor)
        deal_button.setToolTip("Записати купівлю або продаж цього скіна")
        deal_button.clicked.connect(self.add_deal)
        head.addWidget(self.watch_button, 0, Qt.AlignVCenter)
        head.addWidget(compare_button, 0, Qt.AlignVCenter)
        head.addWidget(deal_button, 0, Qt.AlignVCenter)
        head.addWidget(copy_button, 0, Qt.AlignVCenter)
        for label, url in self.market_links():
            button = QPushButton(label + " ↗")
            button.setCursor(Qt.PointingHandCursor)
            button.setToolTip(url)
            button.clicked.connect(lambda _=False, u=url: QDesktopServices.openUrl(QUrl(u)))
            head.addWidget(button, 0, Qt.AlignVCenter)

        # ---- велике фото
        photo_card = QFrame()
        photo_card.setObjectName("Card")
        photo_card.setFixedWidth(500)
        photo_layout = QVBoxLayout(photo_card)
        photo_layout.setContentsMargins(14, 14, 14, 14)
        self.photo = QLabel()
        self.photo.setAlignment(Qt.AlignCenter)
        self.photo.setFixedSize(472, 330)
        photo_layout.addWidget(self.photo)
        badges = QHBoxLayout()
        for text, color in self.badges():
            badge = QLabel(text)
            badge.setStyleSheet(f"color: {color}; background: {SURFACE_2}; border: 1px solid {BORDER_STRONG};"
                                f" border-radius: 10px; padding: 3px 10px; font-weight: 600;")
            badges.addWidget(badge)
        badges.addStretch(1)
        photo_layout.addLayout(badges)
        self.set_photo()
        IconCache.instance().loaded.connect(self.on_icon)

        # ---- праворуч: варіанти, опис і ціна
        info_card = QFrame()
        info_card.setObjectName("Card")
        info = QVBoxLayout(info_card)
        info.setContentsMargins(20, 16, 20, 16)
        info.setSpacing(10)
        _wears, variants = db.get_wear_variants(name)
        self.wear_variants = _wears
        if variants:
            row = QHBoxLayout()
            row.setSpacing(6)
            own_price = next((v["price"] for v in variants if v["current"]), None)
            for v in variants:
                text = v["label"]
                if v["price"]:
                    text += f"  {money(v['price'])}"
                    if not v["current"] and own_price:
                        text += f" ({(v['price'] - own_price) * 100 / own_price:+.0f}%)"
                button = QPushButton(text)
                button.setObjectName("Segment")
                button.setCheckable(True)
                button.setChecked(v["current"])
                button.setCursor(Qt.PointingHandCursor)
                if not v["current"]:
                    button.clicked.connect(lambda _=False, n=v["name"]: self.open_item.emit(n))
                else:
                    button.clicked.connect(lambda _=False, b=button: b.setChecked(True))
                row.addWidget(button)
            row.addStretch(1)
            info.addLayout(row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(0)
        rows = []
        if meta.get("type_ua"):
            kind = meta["type_ua"]
            if meta.get("weapon") and meta["weapon"] not in name:
                kind += f" · {meta['weapon']}"
            rows.append(("Тип", kind, None))
        elif self.info.get("category"):
            rows.append(("Тип", self.info["category"], None))
        if meta.get("rarity_ua"):
            rows.append(("Рідкість", f"<span style='color:{rarity_color}'>●</span>&nbsp; {meta['rarity_ua']}"
                                     f" <span style='color:{MUTED}'>({meta['rarity']})</span>", None))
        if meta.get("wear"):
            rows.append(("Якість", f"{meta['wear_ua']} <span style='color:{MUTED}'>({meta['wear']})</span>", None))
        if meta.get("min_float") is not None and meta.get("wear"):
            rows.append(("Float", None, FloatBar(meta["min_float"], meta["max_float"], meta["wear"])))
        if meta.get("collection"):
            rows.append(("Колекція", meta["collection"], None))
        owned = self.owned_count()
        if owned:
            rows.append(("У вас", f"<b>{owned} шт.</b>", None))
        for i, (label, value, widget) in enumerate(rows):
            key = QLabel(label)
            key.setObjectName("Hint")
            key.setMinimumHeight(36)
            grid.addWidget(key, i, 0, Qt.AlignVCenter)
            if widget is None:
                widget = QLabel(value)
                widget.setTextFormat(Qt.RichText)
            grid.addWidget(widget, i, 1, Qt.AlignVCenter | (Qt.AlignRight if widget.__class__ is QLabel
                                                             else Qt.AlignmentFlag(0)))
            if i < len(rows) - 1:
                line = QFrame()
                line.setFixedHeight(1)
                line.setStyleSheet(f"background: {BORDER};")
                grid.addWidget(line, i, 0, 1, 2, Qt.AlignBottom)
        grid.setColumnStretch(1, 1)
        info.addLayout(grid)
        info.addStretch(1)

        # ---- блок ціни (як на маркеті)
        price_box = QFrame()
        price_box.setStyleSheet(f"QFrame#PriceBox {{ background: {SURFACE_2}; border: 1px solid {BORDER};"
                                f" border-radius: 12px; }}")
        price_box.setObjectName("PriceBox")
        price_layout = QHBoxLayout(price_box)
        price_layout.setContentsMargins(18, 12, 18, 12)
        price_layout.setSpacing(26)
        self.buy_value = QLabel()
        self.buy_value.setTextFormat(Qt.RichText)
        self.sell_value = QLabel()
        self.sell_value.setTextFormat(Qt.RichText)
        self.change_chips = QLabel()
        self.change_chips.setTextFormat(Qt.RichText)
        price_layout.addWidget(self.buy_value)
        price_layout.addWidget(self.sell_value)
        price_layout.addStretch(1)
        price_layout.addWidget(self.change_chips)
        info.addWidget(price_box)
        self.fill_price_box()

        top = QHBoxLayout()
        top.setSpacing(14)
        top.addWidget(photo_card)
        top.addWidget(info_card, 1)
        outer = QVBoxLayout()
        outer.setSpacing(12)
        outer.addLayout(head)
        outer.addLayout(top)
        return outer

    def update_watch_button(self):
        current = db.watch_get(self.name)
        if current:
            target = f" · ціль {money(current['target'])}" if current.get("target") else ""
            self.watch_button.setText(f"★ У бажаному{target}")
        else:
            self.watch_button.setText("☆ У бажане")

    def toggle_watch(self):
        from ui.common import TargetDialog
        current = db.watch_get(self.name)
        dialog = TargetDialog(self.name, db.best_price(self.name), current, self)
        if dialog.exec():
            target, direction = dialog.values()
            db.watch_add(self.name, target, direction)
            hub.watch_changed.emit()
            self.update_watch_button()

    def add_deal(self):
        from ui.common import DealDialog
        kind = "sell" if self.owned_count() else "buy"
        dialog = DealDialog(self.name, db.best_price(self.name), kind, self)
        if dialog.exec():
            v = dialog.values()
            if v["name"] and v["price"]:
                db.add_deal(v["name"], v["kind"], v["price"], v["quantity"], v["ts"], v["market"])
                hub.deals_changed.emit()

    def build_insights(self):
        """«Чи вигідно зараз?» і «Скільки отримаю на руки» — дві картки в ряд."""
        row = QHBoxLayout()
        row.setSpacing(14)

        verdict_card = QFrame()
        verdict_card.setObjectName("Card")
        v_layout = QVBoxLayout(verdict_card)
        v_layout.setContentsMargins(18, 14, 18, 14)
        v_layout.setSpacing(8)
        caption = QLabel("Чи вигідно зараз?")
        caption.setObjectName("SectionTitle")
        self.verdict_label = QLabel()
        self.verdict_label.setTextFormat(Qt.RichText)
        self.verdict_text = QLabel()
        self.verdict_text.setObjectName("CardNote")
        self.verdict_text.setWordWrap(True)
        self.range_bar = RangeBar()
        v_layout.addWidget(caption)
        v_layout.addWidget(self.verdict_label)
        v_layout.addWidget(self.verdict_text)
        v_layout.addWidget(self.range_bar)
        v_layout.addStretch(1)

        sell_card = QFrame()
        sell_card.setObjectName("Card")
        s_layout = QVBoxLayout(sell_card)
        s_layout.setContentsMargins(18, 14, 18, 14)
        s_layout.setSpacing(6)
        caption2 = QLabel("Скільки отримаю на руки")
        caption2.setObjectName("SectionTitle")
        s_layout.addWidget(caption2)
        options = calc.sell_options(db.get_item_prices(self.name), db.get_fees(), db.MARKETS)[:4]
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(4)
        for col, text in enumerate(("Маркет", "Виставити → на руки", "Одразу → на руки")):
            head = QLabel(text)
            head.setObjectName("Hint")
            grid.addWidget(head, 0, col, Qt.AlignLeft if col == 0 else Qt.AlignRight)
        for i, o in enumerate(options, start=1):
            name = QLabel(f"{o['title']} <span style='color:{MUTED}'>−{o['fee'] * 100:g}%</span>")
            name.setTextFormat(Qt.RichText)
            listed = QLabel(f"{money(o['list_price'])} → <b style='color:{GREEN if i == 1 else TEXT}'>"
                            f"{money(o['list_net'])}</b>" if o["list_price"] else "—")
            listed.setTextFormat(Qt.RichText)
            instant = QLabel(f"{money(o['instant'])} → <b>{money(o['instant_net'])}</b>" if o["instant"] else "—")
            instant.setTextFormat(Qt.RichText)
            grid.addWidget(name, i, 0)
            grid.addWidget(listed, i, 1, Qt.AlignRight)
            grid.addWidget(instant, i, 2, Qt.AlignRight)
        if not options:
            grid.addWidget(QLabel("Цін для розрахунку ще немає."), 1, 0, 1, 3)
        s_layout.addLayout(grid)
        note = QLabel("Комісії приблизні, змінюються на сторінці «Калькулятори».")
        note.setObjectName("Hint")
        s_layout.addStretch(1)
        s_layout.addWidget(note)

        row.addWidget(verdict_card, 1)
        row.addWidget(sell_card, 1)
        self.fill_verdict()
        return row

    def fill_verdict(self):
        verdict = db.item_verdict(self.name)
        tones = {"good": GREEN, "fair": TEXT_2, "bad": RED, None: MUTED}
        color = tones[verdict["tone"]]
        self.verdict_label.setText(f"<span style='font-size:15pt; font-weight:700; color:{color}'>"
                                   f"{verdict['label']}</span>")
        self.verdict_text.setText(f"{verdict['text']} Дані: {verdict['source']}.")
        self.range_bar.set_values(verdict.get("low_90"), verdict.get("high_90"), verdict.get("price"),
                                  verdict.get("avg_30"))

    def build_wears(self):
        if not self.wear_variants:
            return None
        box = QFrame()
        box.setStyleSheet(f"QFrame#WearRow {{ border: 1px solid {BORDER}; border-radius: 14px; background: {SURFACE}; }}")
        box.setObjectName("WearRow")
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        for v in self.wear_variants:
            tile = WearTile(v)
            if not v["current"] and v["price"] is not None:
                tile.clicked.connect(lambda _=False, n=v["name"]: self.open_item.emit(n))
            else:
                tile.clicked.connect(lambda _=False, t=tile: t.setChecked(True))
            row.addWidget(tile)
        return box

    def badges(self):
        meta = self.meta
        result = []
        if meta.get("rarity_ua"):
            result.append((meta["rarity_ua"], meta.get("rarity_color") or TEXT_2))
        if meta.get("stattrak"):
            result.append(("StatTrak™", "#cf6a32"))
        if meta.get("souvenir"):
            result.append(("Сувенірний", "#ffd700"))
        if meta.get("wear"):
            result.append((db.WEAR_SHORT[meta["wear"]], WEAR_COLORS[meta["wear"]]))
        return result

    def market_links(self):
        name = quote(self.name, safe="")
        links = []
        if self.info.get("item_page"):
            links.append(("Skinport", self.info["item_page"]))
        links.append(("Market.CSGO", f"https://market.csgo.com/en/?search={name}"))
        links.append(("CSFloat", f"https://csfloat.com/search?market_hash_name={name}"))
        return links

    def owned_count(self):
        with closing(db.connect()) as conn:
            row = conn.execute("SELECT SUM(quantity) FROM my_items WHERE market_hash_name = ?",
                               (self.name,)).fetchone()
        return row[0] or 0

    def set_photo(self):
        self.photo.setPixmap(IconCache.instance().scaled(
            self.icon_url, 472, 330, self.devicePixelRatioF() or 1.0, "l", 10,
            self.meta.get("rarity_color")))

    def on_icon(self, url):
        if url == self.icon_url:
            self.set_photo()

    def fill_price_box(self):
        rows = db.get_item_prices(self.name)
        buys = [(r["price"], r["title"]) for r in rows if r["price"]]
        orders = [(r["buy_order"], r["title"]) for r in rows if r["buy_order"]]
        if buys:
            price, where = min(buys)
            self.buy_value.setText(
                f"<div style='color:{MUTED}'>Купити від</div>"
                f"<div style='font-size:20pt; font-weight:700; color:{TEXT}'>{money(price)}</div>"
                f"<div style='color:{MUTED}'>{where}</div>")
        else:
            self.buy_value.setText(f"<span style='color:{MUTED}'>Пропозицій зараз немає</span>")
        if orders:
            price, where = max(orders)
            self.sell_value.setText(
                f"<div style='color:{MUTED}'>Продати одразу</div>"
                f"<div style='font-size:15pt; font-weight:600; color:{GREEN}'>{money(price)}</div>"
                f"<div style='color:{MUTED}'>{where}</div>")
        else:
            self.sell_value.setText("")
        self.fill_changes()

    def fill_changes(self):
        """Зміна ціни за 24 год / 7 / 30 днів — з наших знімків, а якщо їх мало — з продажів CSFloat."""
        chips = []
        now = time.time()
        for label, seconds in (("24 год", DAY), ("7 днів", 7 * DAY), ("30 днів", 30 * DAY)):
            pct = None
            for line in (self.market if self.market in OWN_LINES else "skinport", "csgomarket", "csfloat"):
                pts = [p for p in self.history.get(line, []) if p[1]]
                if len(pts) < 2 or pts[-1][0] - pts[0][0] < seconds * 0.8:
                    continue
                old = next((p for p in pts if p[0] >= now - seconds), None)
                if old is None or old is pts[-1]:
                    continue
                pct = db.percent_change(pts[-1][1], old[1])
                break
            if pct is None:
                chips.append(f"<span style='color:{MUTED}'>{label}: —</span>")
            else:
                color = GREEN if pct > 0 else RED if pct < 0 else MUTED
                chips.append(f"<span style='color:{MUTED}'>{label}</span> "
                             f"<b style='color:{color}'>{pct:+.1f}%</b>")
        self.change_chips.setText("&nbsp;&nbsp;&nbsp;".join(chips))

    # ------------------------------------------------------------ таблиця маркетів

    def fill_markets(self):
        rows = db.get_item_prices(self.name)
        rows.sort(key=lambda r: (r["price"] is None, r["price"] or 0))
        prices = [r["price"] for r in rows if r["price"]]
        orders = [r["buy_order"] for r in rows if r["buy_order"]]
        best_buy = min(prices) if prices else None
        best_sell = max(orders) if orders else None

        self.markets.setRowCount(len(rows))
        for row, r in enumerate(rows):
            when = (datetime.fromtimestamp(r["updated_at"]).strftime("%d.%m %H:%M")
                    if r["updated_at"] else "—")
            values = [r["title"], r["kind"], money(r["price"]), money(r["buy_order"]),
                      "—" if r["offers"] is None else str(r["offers"])]
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setTextAlignment(int((Qt.AlignLeft if col == 0 else Qt.AlignCenter)
                                          | Qt.AlignVCenter))
                item.setToolTip(f"Оновлено: {when}")
                if col == 2 and r["price"] is not None and r["price"] == best_buy:
                    item.setForeground(QColor(GREEN))
                    item.setFont(QFont(FONT_FAMILY, 11, QFont.Bold))
                if col == 3 and r["buy_order"] is not None and r["buy_order"] == best_sell:
                    item.setForeground(QColor(GREEN))
                    item.setFont(QFont(FONT_FAMILY, 11, QFont.Bold))
                self.markets.setItem(row, col, item)

        if not rows:
            self.best_label.setText(
                "Цін з інших маркетів ще немає. Вони підтягнуться з GitHub під час наступного "
                "оновлення (кнопка «Оновити зараз» унизу головного вікна).")
            return
        buy_row = next((r for r in rows if r["price"] == best_buy), None)
        sell_row = next((r for r in rows if r["buy_order"] == best_sell), None)
        parts = []
        if buy_row:
            parts.append(f"Найдешевше купити: <b style='color:{GREEN}'>{money(best_buy)}</b> "
                         f"на {buy_row['title']}")
        if sell_row:
            parts.append(f"Найдорожче продати одразу: <b style='color:{GREEN}'>{money(best_sell)}</b> "
                         f"на {sell_row['title']}")
        if buy_row and sell_row and best_buy:
            gap = best_buy - best_sell
            parts.append(f"Різниця купівлі й продажу: <b>{money(gap)}</b> "
                         f"({gap * 100 / best_buy:.1f}%)")
        self.best_label.setText("<br>".join(parts))

    # ------------------------------------------------------------ історія з CSFloat / DMarket

    def on_ext_loaded(self, source, points):
        self.history[source] = [(p[0], p[1]) for p in points]
        self.fill_changes()
        if source == "csfloat":
            self.fill_verdict()
        self.draw()

    def on_ext_failed(self, text):
        self.ext_errors.append(text)

    def on_ext_finished(self):
        self.ext_pending = False
        self.draw()

    # ------------------------------------------------------------ малювання

    def fill_stats(self, selected_key):
        i = self.info
        for row, (label, _, key) in enumerate(STAT_PERIODS):
            values = [label, money(i.get(f"min_{key}")), money(i.get(f"median_{key}")),
                      money(i.get(f"avg_{key}")), money(i.get(f"max_{key}")),
                      str(i.get(f"volume_{key}") or 0)]
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setTextAlignment(int(Qt.AlignCenter))
                if key == selected_key:
                    item.setBackground(QColor(SURFACE_2))
                self.stats.setItem(row, col, item)

    def draw(self):
        index = self.period_group.checkedId()
        if index < 0:
            return
        label, seconds, key = PERIODS[index]
        now = time.time()
        since = now - seconds if seconds else 0
        stats_on = self.show_stats.isChecked()
        self.hide_hover()

        # Лінії — лише точки вибраного періоду
        xs, ys, parts = [], [], []
        for line, curve in self.curves.items():
            title, color, _ = LINES[line]
            enabled = self.line_checks[line].isChecked()
            pts = [p for p in self.history[line] if p[0] >= since and p[1] is not None] if enabled else []
            self.visible[line] = pts
            curve.setData([p[0] for p in pts], [disp(p[1]) for p in pts])
            if not pts:
                self.end_dots[line].setData([], [])
                self.end_labels[line].setText("")
                continue
            xs += [p[0] for p in pts]
            ys += [disp(p[1]) for p in pts]
            last = pts[-1]
            self.end_dots[line].setData([last[0]], [disp(last[1])])
            self.end_labels[line].setText(money(last[1]))
            self.end_labels[line].setPos(last[0], disp(last[1]))
            if len(pts) >= 2:
                span = duration_text(pts[-1][0] - pts[0][0])
                parts.append(f"<span style='color:{color}'>●</span> {title}: "
                             f"{money(pts[0][1])} → <b>{money(last[1])}</b> "
                             f"{change_html(last[1], pts[0][1])}"
                             f" <span style='color:{MUTED}'>за {span}</span>")
            else:
                parts.append(f"<span style='color:{color}'>●</span> {title}: "
                             f"<b>{money(last[1])}</b> <span style='color:{MUTED}'>(1 точка)</span>")

        # Статистика Skinport (за бажанням)
        self.stats.setVisible(stats_on)
        low = high = median = None
        if stats_on and key:
            self.fill_stats(key)
            low, high = disp(self.info.get(f"min_{key}")), disp(self.info.get(f"max_{key}"))
            median = disp(self.info.get(f"median_{key}"))
        if xs:
            left, right = min(xs), max(max(xs), now)
        else:
            left, right = (since or now - DAY), now
        if low is not None and high is not None:
            self.band_low.setData([left, right], [low, low])
            self.band_high.setData([left, right], [high, high])
            ys += [low, high]
        else:
            self.band_low.setData([], [])
            self.band_high.setData([], [])
        if median is not None:
            self.period_median.setData([left, right], [median, median])
            ys.append(median)
        else:
            self.period_median.setData([], [])

        # Масштаб: по реальних даних, а не по всьому періоду
        width = max(right - left, 600)
        self.plot.setXRange(right - width - width * 0.02, right + width * 0.08, padding=0)
        if ys:
            bottom, top = min(ys), max(ys)
            margin = (top - bottom) * 0.15 or max(top * 0.01, 0.05)
            floor = max(0, bottom - margin)
            self.plot.setYRange(floor, top + margin, padding=0)
            for line in OWN_LINES:
                self.curves[line].setFillLevel(floor)

        # Підсумок і підказка
        self.summary.setText(f"<b>Зміна за {label}:</b><br>" + ("<br>".join(parts) if parts
                                                                 else "немає даних"))
        notes = []
        if self.ext_pending:
            notes.append("Завантажую історію продажів з CSFloat і DMarket…")
        notes += self.ext_errors
        own = [p[0] for line in OWN_LINES for p in self.visible[line]]
        have = (max(own) - min(own)) if len(own) >= 2 else 0
        if seconds and seconds <= 90 * DAY and have < seconds * 0.9:
            notes.append(f"Лінії Skinport і Market.CSGO: історії поки {duration_text(have)} — збирач "
                         "на GitHub додає точку щогодини 24/7. Лінії CSFloat і DMarket показують "
                         "середню ціну реальних продажів по днях (тижнях) за довгий час.")
        self.note.setText("\n".join(notes))

    def hide_hover(self):
        self.hover.setData([])
        self.date_label.hide()
        for label in self.hover_labels.values():
            label.hide()

    def on_mouse_moved(self, pos):
        view = self.plot.getPlotItem().vb
        if not view.sceneBoundingRect().contains(pos):
            self.hide_hover()
            return
        point = view.mapSceneToView(pos)
        x = point.x()
        self.vline.setPos(x)
        (x_left, x_right), (y_bottom, y_top) = view.viewRange()

        # Найближча точка кожної лінії до курсора (лише якщо вона недалеко по часу)
        found = []
        for line, pts in self.visible.items():
            if not pts:
                self.hover_labels[line].hide()
                continue
            p = min(pts, key=lambda q: abs(q[0] - x))
            if abs(p[0] - x) > (x_right - x_left) * 0.08 and len(pts) > 1:
                self.hover_labels[line].hide()
                continue
            found.append((line, p))
        if not found:
            self.hide_hover()
            return

        # Підписи: праворуч від точки (або ліворуч біля правого краю), без накладання один на одного
        on_left = x > x_left + (x_right - x_left) * 0.75
        gap = (y_top - y_bottom) * 0.06
        placed = []
        spots = []
        for line, p in sorted(found, key=lambda item: item[1][1], reverse=True):
            title, color, _ = LINES[line]
            y = disp(p[1])
            for other in placed:
                if abs(other - y) < gap:
                    y = other - gap
            placed.append(y)
            label = self.hover_labels[line]
            label.setText(f"{money(p[1])}  {title.split(' ')[0]}")
            label.setAnchor((1.08, 0.5) if on_left else (-0.08, 0.5))
            label.setPos(p[0], y)
            label.show()
            spots.append({"pos": (p[0], disp(p[1])), "brush": pg.mkBrush(color)})
        self.hover.setData(spots)

        when = datetime.fromtimestamp(x).strftime("%d.%m.%Y %H:%M") if x > 0 else ""
        self.date_label.setText(when)
        self.date_label.setPos(x, y_bottom + (y_top - y_bottom) * 0.01)
        self.date_label.show()

    def leaveEvent(self, event):
        self.hide_hover()
        super().leaveEvent(event)

    # ------------------------------------------------------------ дії

    def open_skinport(self):
        url = self.info.get("item_page")
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def busy(self):
        return self.worker.isRunning()

    def stop(self, wait=False):
        """Сторінку закрили або замінили: від'єднати фоновий потік (він сам завершиться)."""
        for signal in (self.worker.loaded, self.worker.failed, self.worker.finished):
            try:
                signal.disconnect()
            except (RuntimeError, TypeError):
                pass
        if wait and self.worker.isRunning():
            self.worker.wait(3000)
