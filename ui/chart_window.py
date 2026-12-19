"""Вікно з графіком ціни одного предмета і порівнянням цін на всіх маркетах.

Відкривається на весь екран.
Ліворуч — графік. Кнопки 24 год / 7 днів / 30 днів / 90 днів / 1 рік / 5 років / Усе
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
import os
import time
from datetime import datetime

import pyqtgraph as pg
from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QFont, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QFrame, QHBoxLayout,
                               QHeaderView, QLabel, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

import currency
import db
from api import ext_history
from ui.app_icon import make_app_icon
from ui.theme import (AMBER, BG, BORDER_STRONG, GREEN, MARKET_COLORS, MUTED, RED, SURFACE, TEXT,
                      TEXT_2, fill_brush, style_plot)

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
    """Відкрити (або підняти наверх) вікно графіка для предмета — на весь екран."""
    window = _open_windows.get(name)
    if window is None:
        window = ChartWindow(name)
        _open_windows[name] = window
    window.showMaximized()
    window.raise_()
    window.activateWindow()
    return window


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


class ChartWindow(QWidget):
    def __init__(self, name):
        super().__init__(None, Qt.Window)
        self.name = name
        self.info = db.get_item_info(name) or {"market_hash_name": name}
        self.history = {m: [(p[0], p[1]) for p in db.get_price_history(name, m)] for m in OWN_LINES}
        self.history.update({m: [] for m in EXT_LINES})
        self.visible = {m: [] for m in LINES}
        self.ext_errors = []
        self.ext_pending = True

        self.setWindowTitle(f"Графік ціни — {name}")
        self.resize(1400, 850)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowIcon(make_app_icon())
        self.setStyleSheet(f"ChartWindow {{ background: {BG}; }}")

        # ---- шапка
        icon = QLabel()
        icon.setFixedSize(64, 64)
        icon_url = self.info.get("icon_url")
        if icon_url:
            from ui.my_items_tab import icon_path  # картинки, вже завантажені для "Моїх скінів"
            path = icon_path(icon_url)
            if os.path.exists(path):
                icon.setPixmap(QPixmap(path).scaled(64, 64, Qt.KeepAspectRatio,
                                                    Qt.SmoothTransformation))
        title = QLabel(name)
        title.setObjectName("PageTitle")
        title.setWordWrap(True)

        skinport_button = QPushButton("Відкрити на Skinport")
        skinport_button.setEnabled(bool(self.info.get("item_page")))
        skinport_button.clicked.connect(self.open_skinport)

        header = QHBoxLayout()
        header.addWidget(icon)
        header.addWidget(title, 1)
        header.addWidget(skinport_button, 0, Qt.AlignTop)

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
            end_label.setFont(QFont("Segoe UI", 11, QFont.DemiBold))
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
            label = pg.TextItem(color="#141414", fill=pg.mkBrush(color), border=pg.mkPen(color))
            label.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
            label.setZValue(50)
            label.hide()
            self.plot.addItem(label, ignoreBounds=True)
            self.hover_labels[key] = label
        self.date_label = pg.TextItem(color=TEXT, fill=pg.mkBrush(35, 35, 35, 240),
                                      border=pg.mkPen(BORDER_STRONG), anchor=(0.5, 1))
        self.date_label.setFont(QFont("Segoe UI", 10))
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

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 16, 22, 18)
        layout.setSpacing(14)
        layout.addLayout(header)
        layout.addLayout(body, 1)

        self.fill_markets()
        self.period_group.button(1).setChecked(True)  # за замовчуванням 7 днів

        # Довга історія з CSFloat і DMarket — у фоні, щоб вікно не зависало
        self.worker = ExtHistoryWorker(name)
        self.worker.loaded.connect(self.on_ext_loaded)
        self.worker.failed.connect(self.on_ext_failed)
        self.worker.finished.connect(self.on_ext_finished)
        self.worker.start()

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
                    item.setFont(QFont("Segoe UI", 11, QFont.Bold))
                if col == 3 and r["buy_order"] is not None and r["buy_order"] == best_sell:
                    item.setForeground(QColor(GREEN))
                    item.setFont(QFont("Segoe UI", 11, QFont.Bold))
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
                    item.setBackground(QColor("#2e2e2c"))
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

    def closeEvent(self, event):
        _open_windows.pop(self.name, None)
        if self.worker.isRunning():
            self.worker.wait(3000)
        super().closeEvent(event)
