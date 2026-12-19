"""Вкладка "Мої скіни": інвентар Steam + ручні предмети, вартість, прибуток, графік портфеля."""
import hashlib
import os
from datetime import datetime

import pyqtgraph as pg
from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QSpinBox, QSplitter, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

import currency
import db
from api import steam, steam_session
from ui.chart_window import show_chart
from ui.theme import GREEN, JUNK, MUTED, PORTFOLIO_LINE, RED, fill_brush, style_plot

ICON_DIR = os.path.join(db.DATA_DIR, "icons")
ICON_SIZE = 40
KEY_STEAM_ID = "steam_id"

COL_ICON, COL_NAME, COL_SOURCE, COL_QTY, COL_PRICE, COL_SELL, COL_VALUE, COL_24H, COL_7D, \
    COL_30D, COL_BUY, COL_PROFIT, COL_PROFIT_PCT = range(13)
HEADERS = ["", "Скін", "Джерело", "К-сть", "Ціна", "Продати одразу", "Вартість", "24 год", "7 днів",
           "30 днів", "Ціна купівлі ✎", "Прибуток", "Прибуток %"]

SORT_ROLE = Qt.UserRole + 1
ID_ROLE = Qt.UserRole + 2
JUNK_ROLE = Qt.UserRole + 3     # дешевий скін: завжди внизу таблиці, сірий
JUNK_COLOR = JUNK
DAY = 24 * 3600
# Кнопки періоду над графіком портфеля: (назва, секунди або None — усе)
CHART_PERIODS = [("7 днів", 7 * DAY), ("30 днів", 30 * DAY), ("90 днів", 90 * DAY), ("Усе", None)]
KEY_CHART_PERIOD = "portfolio_period"


def icon_path(icon_url):
    name = hashlib.sha1(icon_url.encode("utf-8")).hexdigest() + ".png"
    return os.path.join(ICON_DIR, name)


def money(value, sign=False):
    """Ціна (у доларах з бази) у вибраній валюті."""
    return currency.money(value, sign=sign)


def percent(value):
    return "—" if value is None else f"{value:+.1f}%"


def color_for(value):
    if value is None:
        return QColor(MUTED)
    if value > 0:
        return QColor(GREEN)
    if value < 0:
        return QColor(RED)
    return None


class SortItem(QTableWidgetItem):
    """Комірка, яка сортується за числом, а не за текстом.

    Дешеві скіни («сміття») і порожні значення («—») завжди опиняються внизу,
    хоч сортуй за зростанням, хоч за спаданням.
    """

    def __lt__(self, other):
        table = self.tableWidget()
        descending = (table is not None and
                      table.horizontalHeader().sortIndicatorOrder() == Qt.DescendingOrder)
        # Що має опинитись унизу: спершу «сміття», потім порожні значення
        rank_a = (1 if self.data(JUNK_ROLE) else 0, 1 if self.data(SORT_ROLE) is None else 0)
        rank_b = (1 if other.data(JUNK_ROLE) else 0, 1 if other.data(SORT_ROLE) is None else 0)
        if rank_a != rank_b:
            bottom_a = rank_a > rank_b
            # При спаданні Qt ставить «більші» зверху, тож нижній елемент має бути «меншим»
            return bottom_a if descending else not bottom_a
        a, b = self.data(SORT_ROLE), other.data(SORT_ROLE)
        if a is None or b is None:
            return False
        return a < b


def make_item(text, sort_value=None, color=None, align_right=True, editable=False):
    item = SortItem(text)
    item.setData(SORT_ROLE, sort_value)
    if align_right:
        item.setTextAlignment(int(Qt.AlignRight | Qt.AlignVCenter))
    if color is not None:
        item.setForeground(color)
    flags = Qt.ItemIsSelectable | Qt.ItemIsEnabled
    if editable:
        flags |= Qt.ItemIsEditable
    item.setFlags(flags)
    return item


# ---------------------------------------------------------------- фонові потоки

class InventoryWorker(QThread):
    progress = Signal(str)
    succeeded = Signal(int, str)
    failed = Signal(str)

    def __init__(self, text):
        super().__init__()
        self.text = text

    def run(self):
        try:
            self.progress.emit("Визначаю SteamID…")
            steamid = steam.resolve_steam_id(self.text)
            inventory = steam.fetch_inventory(steamid, log=self.progress.emit)
            count = db.replace_steam_items(inventory)
            for market in db.MARKETS:
                db.save_portfolio_snapshot(market=market)
        except steam.SteamError as error:
            self.failed.emit(str(error))
        except Exception as error:
            self.failed.emit(f"Неочікувана помилка під час завантаження інвентаря: {error}")
        else:
            self.succeeded.emit(count, steamid)


class IconLoader(QThread):
    """Завантажує картинки предметів зі Steam і зберігає в data/icons (щоб не качати щоразу)."""

    loaded = Signal(str)

    def __init__(self, icon_urls):
        super().__init__()
        self.icon_urls = icon_urls

    def run(self):
        os.makedirs(ICON_DIR, exist_ok=True)
        for url in self.icon_urls:
            if self.isInterruptionRequested():
                return
            content = steam.download_image(url)
            if content:
                with open(icon_path(url), "wb") as f:
                    f.write(content)
                self.loaded.emit(url)


# ---------------------------------------------------------------- вікно ручного додавання

class AddItemDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Додати скін вручну")
        self.resize(560, 480)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Почніть вводити назву, наприклад: ak redline field")
        self.results = QListWidget()
        self.quantity = QSpinBox()
        self.quantity.setRange(1, 100_000)
        self.buy_price = QDoubleSpinBox()
        self.buy_price.setRange(0, 1_000_000)
        self.buy_price.setDecimals(2)
        self.buy_price.setPrefix(currency.symbol())
        self.buy_price.setSpecialValueText("не вказано")

        form = QFormLayout()
        form.addRow("Кількість:", self.quantity)
        form.addRow("Ціна купівлі за 1 шт.:", self.buy_price)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Додати")
        buttons.button(QDialogButtonBox.Cancel).setText("Скасувати")
        buttons.accepted.connect(self.accept_if_selected)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Пошук предмета:"))
        layout.addWidget(self.search)
        layout.addWidget(self.results, 1)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.do_search)
        self.search.textChanged.connect(self.timer.start)
        self.results.itemDoubleClicked.connect(lambda _: self.accept_if_selected())

    def do_search(self):
        self.results.clear()
        for row in db.search_item_names(self.search.text()):
            item = QListWidgetItem(f"{row['market_hash_name']}    (Skinport {money(row['price'])}"
                                   f"  ·  Market.CSGO {money(row['csgo_price'])})")
            item.setData(Qt.UserRole, row["market_hash_name"])
            self.results.addItem(item)
        if self.results.count():
            self.results.setCurrentRow(0)

    def accept_if_selected(self):
        if not self.results.currentItem():
            QMessageBox.information(self, "Додати скін", "Спочатку знайдіть і виберіть предмет у списку.")
            return
        self.accept()

    def values(self):
        name = self.results.currentItem().data(Qt.UserRole)
        price = currency.from_display(self.buy_price.value()) or None   # у базу — долари
        return name, self.quantity.value(), price


# ---------------------------------------------------------------- сама вкладка

class MyItemsTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.inventory_worker = None
        self.icon_loader = None
        self.filling = False
        self.icon_rows = {}  # icon_url -> [рядки таблиці]

        # ---- SteamID
        self.steam_input = QLineEdit(db.get_setting(KEY_STEAM_ID, ""))
        self.steam_input.setPlaceholderText(
            "Трейд-посилання, посилання на профіль або SteamID64")
        self.load_button = QPushButton("Завантажити інвентар")
        self.load_button.clicked.connect(self.load_inventory)
        self.steam_input.returnPressed.connect(self.load_inventory)
        add_button = QPushButton("Додати вручну…")
        add_button.clicked.connect(self.add_manual)
        self.login_button = QPushButton()
        self.login_button.clicked.connect(self.toggle_steam_login)
        delete_button = QPushButton("Видалити вибране")
        delete_button.clicked.connect(self.delete_selected)

        top = QHBoxLayout()
        top.addWidget(QLabel("Steam:"))
        top.addWidget(self.steam_input, 1)
        top.addWidget(self.load_button)
        top.addWidget(self.login_button)
        top.addSpacing(20)
        top.addWidget(add_button)
        top.addWidget(delete_button)

        self.status = QLabel()
        self.status.setObjectName("Hint")
        self.status.setWordWrap(True)

        # ---- підсумок: чотири картки
        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.summary_labels = {}
        self.summary_notes = {}
        for key, title in (("value", "ВАРТІСТЬ"), ("day", "ЗА ДЕНЬ"),
                           ("sell_now", "ПРОДАТИ ВСЕ ОДРАЗУ"), ("profit", "ПРИБУТОК ВІД ПОКУПКИ")):
            card = QFrame()
            card.setObjectName("Card")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(16, 12, 16, 12)
            card_layout.setSpacing(4)
            caption = QLabel(title)
            caption.setObjectName("CardCaption")
            value = QLabel("—")
            value.setObjectName("CardValue")
            note = QLabel("")
            note.setObjectName("CardNote")
            card_layout.addWidget(caption)
            card_layout.addWidget(value)
            card_layout.addWidget(note)
            cards.addWidget(card, 1)
            self.summary_labels[key] = value
            self.summary_notes[key] = note

        # ---- таблиця
        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.horizontalHeaderItem(COL_BUY).setToolTip(
            "Двічі клацніть клітинку, щоб вписати ціну купівлі за 1 шт. (0 — прибрати)")
        self.table.horizontalHeaderItem(COL_SELL).setToolTip(
            "Скільки дадуть за 1 шт., якщо продати миттєво: найвищий ордер на купівлю серед "
            "BUFF163, CSFloat, C5Game і Market.CSGO (комісію маркету не віднято)")
        self.table.horizontalHeaderItem(COL_QTY).setToolTip(
            "Кількість можна змінити лише для предметів, доданих вручну")
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(ICON_SIZE + 10)
        self.table.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(COL_NAME, QHeaderView.Stretch)
        header.setSectionResizeMode(COL_ICON, QHeaderView.Fixed)
        self.table.setColumnWidth(COL_ICON, ICON_SIZE + 12)
        for col in range(COL_SOURCE, len(HEADERS)):
            self.table.setColumnWidth(col, 100)
        self.table.setColumnWidth(COL_SOURCE, 72)
        self.table.setColumnWidth(COL_QTY, 52)
        self.table.setColumnWidth(COL_PRICE, 120)
        self.table.setColumnWidth(COL_BUY, 110)
        self.table.setColumnWidth(COL_SELL, 125)
        for col in (COL_24H, COL_7D, COL_30D):     # два рядки: «+5.0%» і «$20.00 → $21.00»
            self.table.setColumnWidth(col, 140)
        # Відсоток прибутку показуємо другим рядком у колонці «Прибуток» — так таблиця вужча
        self.table.setColumnHidden(COL_PROFIT_PCT, True)
        header.setMinimumSectionSize(40)
        header.setSortIndicator(COL_VALUE, Qt.DescendingOrder)  # спочатку найдорожчі
        self.table.itemChanged.connect(self.on_item_changed)
        self.table.cellDoubleClicked.connect(self.on_double_click)

        # ---- графік вартості портфеля (у власній картці, з кнопками періоду)
        chart_card = QFrame()
        chart_card.setObjectName("Card")
        chart_layout = QVBoxLayout(chart_card)
        chart_layout.setContentsMargins(16, 12, 16, 10)
        chart_head = QHBoxLayout()
        self.chart_title = QLabel("Вартість портфеля")
        self.chart_title.setObjectName("SectionTitle")
        self.chart_sub = QLabel("")
        self.chart_sub.setObjectName("CardNote")
        chart_head.addWidget(self.chart_title)
        chart_head.addSpacing(8)
        chart_head.addWidget(self.chart_sub, 0, Qt.AlignVCenter)
        chart_head.addStretch(1)
        self.period_group = QButtonGroup(self)
        saved_period = int(db.get_setting(KEY_CHART_PERIOD, "1") or 1)
        for index, (title, _) in enumerate(CHART_PERIODS):
            button = QPushButton(title)
            button.setObjectName("Segment")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setChecked(index == saved_period)
            self.period_group.addButton(button, index)
            chart_head.addWidget(button)
        self.period_group.idClicked.connect(self.on_period_changed)

        self.plot = pg.PlotWidget(axisItems={"bottom": pg.DateAxisItem()})
        style_plot(self.plot)
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        self.curve = self.plot.plot([], [], pen=pg.mkPen(PORTFOLIO_LINE, width=2))
        self.base_curve = self.plot.plot([], [], pen=None)
        self.fill = pg.FillBetweenItem(self.curve, self.base_curve, brush=fill_brush(PORTFOLIO_LINE, 22))
        self.plot.addItem(self.fill)
        self.end_dot = pg.ScatterPlotItem(size=9, brush=pg.mkBrush(PORTFOLIO_LINE),
                                          pen=pg.mkPen("#1b1b1b", width=2))
        self.plot.addItem(self.end_dot)
        chart_layout.addLayout(chart_head)
        chart_layout.addWidget(self.plot, 1)

        splitter = QSplitter(Qt.Vertical)
        splitter.setHandleWidth(12)
        splitter.addWidget(chart_card)
        splitter.addWidget(self.table)
        splitter.setSizes([260, 520])

        hint = QLabel("Ціна купівлі ✎ — двічі клацніть, щоб вписати. Подвійний клік по назві — "
                      "графік ціни. Графік портфеля поповнюється при кожному оновленні цін.")
        hint.setObjectName("Hint")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(top)
        layout.addWidget(self.status)
        layout.addLayout(cards)
        layout.addWidget(splitter, 1)
        layout.addWidget(hint)

        self.update_login_button()
        self.reload()

    # ------------------------------------------------------------ відображення

    def reload(self):
        """Перечитати мої предмети з бази (і після оновлення цін теж)."""
        market = db.current_market()
        items = db.get_my_items(market)
        self.table.horizontalHeaderItem(COL_PRICE).setText(f"Ціна ({db.MARKETS[market]})")
        self.fill_table(items)
        self.fill_summary(db.get_portfolio_summary(items))
        self.fill_chart()
        if not items and not self.status.text():
            self.status.setText("Тут поки порожньо. Вставте трейд-посилання або посилання на профіль Steam і натисніть "
                                "«Завантажити інвентар» або додайте скін вручну.")

    def change_item(self, it, key, label, market):
        """Комірка зміни ціни: «+5.0%  $20.00 → $21.00» з поясненням у підказці."""
        change = it.get(f"change_{key}")
        before, after = it.get(f"before_{key}"), it.get(f"after_{key}")
        if change is None or before is None or after is None:
            item = make_item("—", None, color_for(None))
            item.setToolTip(f"{db.MARKETS[market]}: для цього скіна ще немає ціни {label} тому.")
            return item
        item = make_item(f"{percent(change)}\n{money(before)} → {money(after)}", change,
                         color_for(change))
        span = it.get(f"span_{key}")
        if market == "skinport":
            tip = {"24h": "медіана продажів за 7 днів → медіана за останні 24 год",
                   "7d": "медіана продажів за 30 днів → медіана за останні 7 днів",
                   "30d": "медіана продажів за 90 днів → медіана за останні 30 днів"}[key]
            tip = f"Skinport: {tip}"
        else:
            from ui.chart_window import duration_text
            real = duration_text(span) if span else label
            tip = f"{db.MARKETS[market]}: ціна {real} тому → ціна зараз"
            if span and span < {"24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400}[key] * 0.9:
                tip += f"\nІсторії поки лише {real}, тож зміна порахована за цей час."
        item.setToolTip(f"{tip}\nБуло: {money(before)}   Зараз: {money(after)}   "
                        f"Зміна: {money(after - before, sign=True)} ({percent(change)})")
        return item

    def fill_table(self, items):
        self.filling = True
        market = db.current_market()
        sort_col = self.table.horizontalHeader().sortIndicatorSection()
        sort_order = self.table.horizontalHeader().sortIndicatorOrder()
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(items))
        self.icon_rows = {}
        missing_icons = []

        for r, it in enumerate(items):
            icon_item = make_item("", None, align_right=False)
            url = it.get("icon_url")
            if url:
                path = icon_path(url)
                if os.path.exists(path):
                    icon_item.setIcon(QIcon(QPixmap(path)))
                elif url not in self.icon_rows:
                    missing_icons.append(url)
                self.icon_rows.setdefault(url, []).append(icon_item)
            self.table.setItem(r, COL_ICON, icon_item)

            name = make_item(it["market_hash_name"], it["market_hash_name"].lower(), align_right=False)
            name.setData(ID_ROLE, it["id"])
            name.setData(Qt.UserRole, it.get("item_page"))
            name.setToolTip(it["market_hash_name"])
            self.table.setItem(r, COL_NAME, name)

            source = "Steam" if it["source"] == "steam" else "Вручну"
            self.table.setItem(r, COL_SOURCE, make_item(source, source, align_right=False))
            self.table.setItem(r, COL_QTY, make_item(str(it["quantity"]), it["quantity"],
                                                     editable=it["source"] == "manual"))
            self.table.setItem(r, COL_PRICE, make_item(money(it["price"]), it["price"]))
            sell = it.get("sell_now")
            sell_text = f"{money(sell)}\n{db.MARKETS.get(it['sell_now_market'], '')}" if sell else "—"
            self.table.setItem(r, COL_SELL, make_item(sell_text, sell))
            self.table.setItem(r, COL_VALUE, make_item(money(it["value"]), it["value"]))
            for col, key, label in ((COL_24H, "24h", "24 год"), (COL_7D, "7d", "7 днів"),
                                    (COL_30D, "30d", "30 днів")):
                self.table.setItem(r, col, self.change_item(it, key, label, market))
            buy = it["buy_price"]
            self.table.setItem(r, COL_BUY, make_item(money(buy) if buy else "", buy, editable=True))
            profit_text = money(it["profit"], sign=True)
            if it["profit_pct"] is not None:
                profit_text += f"\n{percent(it['profit_pct'])}"
            self.table.setItem(r, COL_PROFIT, make_item(profit_text, it["profit"],
                                                        color_for(it["profit"])))
            self.table.setItem(r, COL_PROFIT_PCT, make_item(percent(it["profit_pct"]), it["profit_pct"],
                                                            color_for(it["profit_pct"])))

            if it.get("junk"):   # дешевий скін без статистики — сірий
                tip = (f"Дешевше за {money(db.track_min_price())} або без ціни — не враховується "
                       "у змінах, прибутку і сповіщеннях. Поріг можна змінити в «Налаштуваннях».")
                for col in range(1, len(HEADERS)):
                    cell = self.table.item(r, col)
                    if cell is not None:
                        cell.setForeground(QColor(JUNK_COLOR))
                        cell.setData(JUNK_ROLE, True)
                        if col != COL_NAME:
                            cell.setToolTip(tip)
                icon_item.setData(JUNK_ROLE, True)

        self.table.setSortingEnabled(True)
        if sort_col > 0:
            self.table.sortItems(sort_col, sort_order)
        self.filling = False
        self.start_icon_loader(missing_icons)

    def fill_summary(self, s):
        labels, notes = self.summary_labels, self.summary_notes

        def paint(label, value):
            color = color_for(value)
            label.setStyleSheet(f"color: {color.name()};" if color is not None and value is not None else "")

        labels["value"].setText(money(s["value"]))
        month = s.get("month_diff")
        note = "—" if month is None else f"30 днів: {money(month, sign=True)} ({percent(s['month_pct'])})"
        if s["no_price"]:
            note += f"  ·  без ціни: {s['no_price']} шт."
        notes["value"].setText(note)

        day, week = s.get("day_diff"), s.get("week_diff")
        labels["day"].setText("—" if day is None else money(day, sign=True))
        paint(labels["day"], day)
        parts = []
        if day is not None:
            parts.append(percent(s["day_pct"]))
        if week is not None:
            parts.append(f"7 днів: {money(week, sign=True)} ({percent(s['week_pct'])})")
        notes["day"].setText("  ·  ".join(parts) if parts else "історія ще збирається")

        labels["sell_now"].setText(money(s["sell_now"]) if s["sell_now"] else "—")
        notes["sell_now"].setText("найвищі ордери на купівлю, без комісій")
        tip = ("Сума найвищих ордерів на купівлю по всіх ваших скінах "
               "(найкращий маркет для кожного скіна, без комісій)")
        labels["sell_now"].setToolTip(tip)
        notes["sell_now"].setToolTip(tip)

        if s["invested"]:
            labels["profit"].setText(money(s["profit"], sign=True))
            paint(labels["profit"], s["profit"])
            notes["profit"].setText(f"{percent(s['profit_pct'])} від вкладених {money(s['invested'])}")
        else:
            labels["profit"].setText("—")
            labels["profit"].setStyleSheet("")
            notes["profit"].setText("впишіть ціни купівлі в таблиці (✎)")

    def on_period_changed(self, index):
        db.set_setting(KEY_CHART_PERIOD, str(index))
        self.fill_chart()

    def fill_chart(self):
        market = db.current_market()
        points = db.get_portfolio_snapshots(market)
        _, seconds = CHART_PERIODS[max(self.period_group.checkedId(), 0)]
        if seconds and points:
            since = points[-1][0] - seconds
            points = [p for p in points if p[0] >= since]
        xs = [p[0] for p in points]
        ys = [currency.to_display(p[1]) for p in points]
        self.curve.setData(xs, ys)
        if ys:
            low, high = min(ys), max(ys)
            pad = (high - low) * 0.15 or max(high * 0.02, 1)
            self.base_curve.setData(xs, [low - pad] * len(xs))
            self.plot.setYRange(low - pad, high + pad, padding=0)
            if len(xs) > 1:
                self.plot.setXRange(xs[0], xs[-1], padding=0.01)
            self.end_dot.setData([xs[-1]], [ys[-1]])
        else:
            self.base_curve.setData([], [])
            self.end_dot.setData([], [])
        if len(points) < 2:
            self.chart_sub.setText("точки з'являтимуться при кожному оновленні цін")
        else:
            self.chart_sub.setText(f"ціни {db.MARKETS[market]}")

    def shutdown(self):
        """Акуратно зупинити фонові потоки перед закриттям програми."""
        if self.icon_loader and self.icon_loader.isRunning():
            self.icon_loader.requestInterruption()
            self.icon_loader.wait(3000)
        if self.inventory_worker and self.inventory_worker.isRunning():
            self.inventory_worker.terminate()
            self.inventory_worker.wait(3000)

    # ------------------------------------------------------------ картинки

    def start_icon_loader(self, urls):
        if not urls or (self.icon_loader and self.icon_loader.isRunning()):
            return
        self.icon_loader = IconLoader(urls)
        self.icon_loader.loaded.connect(self.on_icon_loaded)
        self.icon_loader.start()

    def on_icon_loaded(self, url):
        path = icon_path(url)
        icon = QIcon(QPixmap(path))
        for item in self.icon_rows.get(url, []):
            try:
                item.setIcon(icon)
            except RuntimeError:  # рядок уже видалено з таблиці
                pass

    # ------------------------------------------------------------ дії

    def update_login_button(self):
        steamid = steam_session.current_steamid()
        if steamid:
            self.login_button.setText("Вийти зі Steam")
            self.login_button.setToolTip(
                f"Ви увійшли в Steam (SteamID64: {steamid}). Вхід використовується лише для читання "
                "вашого інвентаря, разом із предметами під захистом обміну.")
        else:
            self.login_button.setText("Увійти через Steam")
            self.login_button.setToolTip(
                "Необов'язково. Без входу Steam не показує предмети із захистом обміну (жовтий щит). "
                "Вхід лише для читання інвентаря, ключ зберігається зашифрованим на цьому ПК.")

    def toggle_steam_login(self):
        if steam_session.is_logged_in():
            answer = QMessageBox.question(
                self, "Вийти зі Steam",
                "Видалити збережений вхід у Steam з цього ПК?\n\n"
                "Порада: якщо підозрюєте, що комп'ютер заражений, у Steam відкрийте "
                "«Налаштування → Безпека → Вийти на всіх пристроях» — тоді старий вхід "
                "перестане діяти скрізь.")
            if answer == QMessageBox.Yes:
                steam_session.logout()
                self.status.setText("Вхід у Steam видалено з цього ПК.")
            self.update_login_button()
            return
        from ui.steam_login import SteamLoginDialog, webengine_available
        if not webengine_available():
            QMessageBox.warning(self, "Вхід у Steam",
                                "У цій версії PySide6 немає вбудованого браузера (QtWebEngine). "
                                "Виконайте в терміналі: .venv\\Scripts\\pip install --upgrade PySide6")
            return
        dialog = SteamLoginDialog(self)
        if dialog.exec() and dialog.steamid:
            self.steam_input.setText(dialog.steamid)
            self.update_login_button()
            self.status.setText("Ви увійшли в Steam. Завантажую інвентар разом із захищеними предметами…")
            self.load_inventory()
        else:
            self.update_login_button()

    def load_inventory(self):
        if self.inventory_worker and self.inventory_worker.isRunning():
            return
        text = self.steam_input.text().strip()
        if not text:
            QMessageBox.information(self, "Мої скіни",
                                    "Вставте своє трейд-посилання, посилання на профіль Steam або SteamID64.")
            return
        db.set_setting(KEY_STEAM_ID, text)
        self.load_button.setEnabled(False)
        self.load_button.setText("Завантаження…")
        self.inventory_worker = InventoryWorker(text)
        self.inventory_worker.progress.connect(self.status.setText)
        self.inventory_worker.succeeded.connect(self.on_inventory_loaded)
        self.inventory_worker.failed.connect(self.on_inventory_failed)
        self.inventory_worker.finished.connect(self.on_inventory_finished)
        self.inventory_worker.start()

    def on_inventory_loaded(self, count, steamid):
        when = datetime.now().strftime("%H:%M")
        self.status.setText(f"Інвентар завантажено о {when}: {count} різних предметів "
                            f"(SteamID64: {steamid}).")
        self.reload()

    def on_inventory_failed(self, message):
        self.status.setText("Не вдалося завантажити інвентар: " + message.splitlines()[0])
        QMessageBox.warning(self, "Інвентар Steam", message)

    def on_inventory_finished(self):
        self.load_button.setEnabled(True)
        self.load_button.setText("Завантажити інвентар")

    def add_manual(self):
        if db.count_rows("items") == 0:
            QMessageBox.information(self, "Додати скін",
                                    "Спочатку дочекайтеся завантаження цін (перше оновлення після запуску).")
            return
        dialog = AddItemDialog(self)
        if dialog.exec() == QDialog.Accepted:
            name, qty, price = dialog.values()
            db.add_manual_item(name, qty, price)
            self.status.setText(f"Додано: {name} × {qty}")
            self.reload()

    def selected_id_and_name(self):
        row = self.table.currentRow()
        if row < 0:
            return None, None
        item = self.table.item(row, COL_NAME)
        return item.data(ID_ROLE), item.text()

    def delete_selected(self):
        item_id, name = self.selected_id_and_name()
        if item_id is None:
            QMessageBox.information(self, "Видалити", "Спочатку виберіть рядок у таблиці.")
            return
        answer = QMessageBox.question(
            self, "Видалити", f"Видалити «{name}» зі списку моїх скінів?\n\n"
            "Предмети зі Steam повернуться після наступного «Завантажити інвентар».")
        if answer == QMessageBox.Yes:
            db.delete_my_item(item_id)
            self.reload()

    def on_double_click(self, row, column):
        if column in (COL_ICON, COL_NAME):
            show_chart(self.table.item(row, COL_NAME).text())

    def on_item_changed(self, item):
        if self.filling:
            return
        column = item.column()
        if column not in (COL_BUY, COL_QTY):
            return
        item_id = self.table.item(item.row(), COL_NAME).data(ID_ROLE)
        text = (item.text().replace("$", "").replace("₴", "").replace(" ", "")
                .replace("\u00a0", "").strip())
        text = text.replace(",", "") if ("," in text and "." in text) else text.replace(",", ".")

        if column == COL_BUY:
            if text in ("", "0", "0.0", "0.00"):
                db.update_my_item(item_id, clear_buy_price=True)
            else:
                try:
                    price = float(text)
                    if price < 0:
                        raise ValueError
                except ValueError:
                    QMessageBox.warning(self, "Ціна купівлі",
                                        f"Введіть число, наприклад 12.50 (ціна за 1 шт. у {currency.symbol()}).")
                    QTimer.singleShot(0, self.reload)
                    return
                db.update_my_item(item_id, buy_price=currency.from_display(price))
        else:
            try:
                qty = int(text)
                if qty < 1:
                    raise ValueError
            except ValueError:
                QMessageBox.warning(self, "Кількість", "Введіть ціле число від 1.")
                QTimer.singleShot(0, self.reload)
                return
            db.update_my_item(item_id, quantity=qty)

        # Перемальовуємо таблицю вже після завершення редагування
        QTimer.singleShot(0, self.reload)
