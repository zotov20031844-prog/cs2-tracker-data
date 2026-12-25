"""Вкладка "Мої скіни": інвентар Steam + ручні предмети, вартість, прибуток, графік портфеля."""
import hashlib
import os
import time
from datetime import datetime

import pyqtgraph as pg
from PySide6.QtCore import QDate, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QDateEdit, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QFrame, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QSpinBox, QSplitter, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

import currency
import db
from api import site_sync, steam, steam_session
from ui.chart_window import show_chart
from api import ext_history, steam_history
from ui.theme import GREEN, JUNK, MUTED, PORTFOLIO_LINE, RED, fill_brush, style_plot
from ui.widgets import (PHOTO_ROLE, SPARK_ROLE, IconCache, PhotoDelegate, SellPanel,
                        SparklineDelegate)

ICON_DIR = os.path.join(db.DATA_DIR, "icons")
ICON_SIZE = 46
KEY_STEAM_ID = "steam_id"

COL_ICON, COL_NAME, COL_SOURCE, COL_QTY, COL_PRICE, COL_TREND, COL_24H, COL_7D, COL_30D, \
    COL_HELD, COL_SINCE, COL_SELL, COL_VALUE, COL_BUY, COL_PROFIT, COL_PROFIT_PCT = range(16)
HEADERS = ["", "Скін", "Джерело", "К-сть", "Ціна", "Тренд 30 днів", "24 год", "7 днів", "30 днів",
           "В інвентарі ✎", "Від отримання", "Продати одразу", "Вартість", "Ціна купівлі ✎",
           "Прибуток", "Прибуток %"]
HELD_SOURCES = {
    "seen": "програма побачила предмет у вашому інвентарі в цей день",
    "seen_late": "програма побачила предмет у цей день, але інвентар перед тим довго не завантажувався — "
                 "отримали, можливо, раніше",
    "steam_lock": "за датою закінчення захисту обміну Steam (мінус 7 днів)",
    "history": "з «Історії інвентаря» Steam",
    "manual": "вписано вручну",
    "unknown": "точна дата невідома: предмет уже був в інвентарі, коли програма почала стежити. "
               "Увійдіть через Steam — дата підтягнеться з «Історії інвентаря», або впишіть її вручну",
    "mixed": "кілька однакових предметів з різними датами — показано найранішу",
}
HELD_RECHECK = 6 * 3600            # як часто пробувати дотягнути дати / ціни у фоні
KEY_HELD_CHECK = "held_last_check"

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


class AutoHideLabel(QLabel):
    """Рядок стану, який ховається, коли порожній (щоб не лишати дірку в інтерфейсі)."""

    def setText(self, text):
        super().setText(text)
        self.setVisible(bool(text))


# ---------------------------------------------------------------- фонові потоки

class InventoryWorker(QThread):
    progress = Signal(str)
    succeeded = Signal(int, str)
    failed = Signal(str)
    site = Signal(str)          # що вийшло з передачею списку на сайт

    def __init__(self, text):
        super().__init__()
        self.text = text

    def run(self):
        try:
            self.progress.emit("Визначаю SteamID…")
            steamid = steam.resolve_steam_id(self.text)
            info = {}
            inventory = steam.fetch_inventory(steamid, log=self.progress.emit, info=info)
            count = db.replace_steam_items(inventory)
            for market in db.MARKETS:
                db.save_portfolio_snapshot(market=market)
        except steam.SteamError as error:
            self.failed.emit(str(error))
        except Exception as error:
            self.failed.emit(f"Неочікувана помилка під час завантаження інвентаря: {error}")
        else:
            self.succeeded.emit(count, steamid)
            self.send_to_site(steamid, inventory, info)

    def send_to_site(self, steamid, inventory, info):
        """Передати список на сайт — лише свій інвентар, побачений з входом у Steam."""
        if not site_sync.linked_steamid() or steam_session.current_steamid() != str(steamid):
            return
        if not info.get("complete"):
            self.site.emit("Steam віддав не весь інвентар, тому на сайт поки не передаю.")
            return
        try:
            sent = site_sync.push(steamid, inventory)
        except site_sync.SiteSyncError as error:
            self.site.emit(str(error))
        except Exception as error:
            self.site.emit(f"Не вдалося передати список на сайт: {error}")
        else:
            self.site.emit("Список передано на сайт." if sent else "")


class LinkWorker(QThread):
    """Підключення до сайту: чекає, поки ви підтвердите його в браузері, або відключає."""

    done = Signal(bool, str)     # чи вдалося, текст

    def __init__(self, unlink=False):
        super().__init__()
        self.unlink = unlink

    def run(self):
        try:
            if self.unlink:
                site_sync.unlink()
                self.done.emit(True, "Сайт відключено, список на ньому стерто.")
                return
            problem = ""
            for _ in range(60):                   # до 10 хвилин, кожні 10 секунд
                for _ in range(20):
                    if self.isInterruptionRequested():
                        return
                    self.msleep(500)
                try:
                    if site_sync.check_link():
                        self.done.emit(True, "Сайт підключено. Завантажую інвентар і передаю його…")
                        return
                except site_sync.SiteSyncError as error:
                    problem = str(error)
            self.done.emit(False, problem or "Підключення не підтверджено на сайті. Натисніть кнопку ще раз.")
        except Exception as error:
            self.done.emit(False, str(error))


class HeldWorker(QThread):
    """Фон: дати отримання з «Історії інвентаря» Steam + історія цін CSFloat для моїх скінів.

    Потрібне для колонок «В інвентарі», «Від отримання» і міні-графіків, коли власної історії ще мало.
    """

    progress = Signal(str)
    done = Signal(int)

    def __init__(self, market, with_history):
        super().__init__()
        self.market = market
        self.with_history = with_history

    def run(self):
        changed = 0
        if self.with_history and steam_session.is_logged_in():
            wanted = db.get_undated_assets()
            if wanted:
                try:
                    events = steam_history.fetch_events(wanted, log=self.progress.emit)
                    changed += db.apply_history_events(events)
                except steam_history.HistoryError as error:
                    self.progress.emit(str(error))
                except Exception as error:   # сторінку Steam змінили / щось несподіване — не падаємо
                    self.progress.emit(f"Історію інвентаря Steam прочитати не вдалося: {error}")
        names = []
        for item in db.get_my_items(self.market):
            if item.get("junk"):
                continue
            if not db.get_ext_history("csfloat", item["market_hash_name"], 24 * 3600):
                names.append(item["market_hash_name"])
        for number, name in enumerate(names[:80], start=1):
            if self.isInterruptionRequested():
                break
            self.progress.emit(f"Історія цін CSFloat для ваших скінів: {number} з {min(len(names), 80)}…")
            try:
                ext_history.get_history("csfloat", name)
                changed += 1
            except Exception:
                pass
            self.msleep(800)
        self.done.emit(changed)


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
        self.held_worker = None
        self.link_worker = None
        self.quiet_load = False       # фонове оновлення: без вікон з помилками
        self.filling = False
        self.sparks = {}
        IconCache.instance().loaded.connect(lambda _url: self.table.viewport().update())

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
        self.site_button = QPushButton()
        self.site_button.clicked.connect(self.toggle_site)
        delete_button = QPushButton("Видалити вибране")
        delete_button.clicked.connect(self.delete_selected)

        top = QHBoxLayout()
        top.addWidget(QLabel("Steam:"))
        top.addWidget(self.steam_input, 1)
        top.addWidget(self.load_button)
        top.addWidget(self.login_button)
        top.addWidget(self.site_button)
        top.addSpacing(20)
        top.addWidget(add_button)
        top.addWidget(delete_button)

        self.status = AutoHideLabel()
        self.status.setObjectName("Hint")
        self.status.setText("")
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
        self.table.verticalHeader().setDefaultSectionSize(ICON_SIZE + 12)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(COL_NAME, QHeaderView.Interactive)
        header.setStretchLastSection(True)
        header.setSectionResizeMode(COL_ICON, QHeaderView.Fixed)
        self.table.setColumnWidth(COL_ICON, 80)
        self.table.setItemDelegateForColumn(COL_ICON, PhotoDelegate(self.table))
        self.table.setItemDelegateForColumn(COL_TREND, SparklineDelegate(self.table))
        for col in range(COL_SOURCE, len(HEADERS)):
            self.table.setColumnWidth(col, 100)
        self.table.setColumnWidth(COL_SOURCE, 72)
        self.table.setColumnWidth(COL_QTY, 52)
        self.table.setColumnWidth(COL_PRICE, 120)
        self.table.setColumnWidth(COL_BUY, 110)
        self.table.setColumnWidth(COL_SELL, 125)
        for col in (COL_24H, COL_7D, COL_30D, COL_SINCE):   # два рядки: «+5.0%» і «$20.00 → $21.00»
            self.table.setColumnWidth(col, 135)
        self.table.setColumnWidth(COL_NAME, 250)
        self.table.setWordWrap(True)
        self.table.setColumnWidth(COL_TREND, 140)
        self.table.setColumnWidth(COL_HELD, 105)
        self.table.setColumnHidden(COL_SOURCE, True)       # джерело — у підказці до назви
        self.table.horizontalHeaderItem(COL_HELD).setToolTip(
            "Скільки предмет у вашому інвентарі. Двічі клацніть, щоб вписати дату отримання вручну.")
        self.table.horizontalHeaderItem(COL_SINCE).setToolTip(
            "Ціна в день, коли ви отримали предмет → ціна зараз (або ваша ціна купівлі, якщо вписана)")
        self.table.horizontalHeaderItem(COL_TREND).setToolTip(
            "Як змінювалась ціна за 30 днів (зелений — подорожчав, червоний — подешевшав)")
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

        self.sell_panel = SellPanel()
        self.sell_panel.setFixedWidth(370)
        top_row = QWidget()
        top_row_layout = QHBoxLayout(top_row)
        top_row_layout.setContentsMargins(0, 0, 0, 0)
        top_row_layout.setSpacing(12)
        top_row_layout.addWidget(chart_card, 1)
        top_row_layout.addWidget(self.sell_panel)
        self.table.itemSelectionChanged.connect(self.on_selection_changed)

        splitter = QSplitter(Qt.Vertical)
        splitter.setHandleWidth(12)
        splitter.addWidget(top_row)
        splitter.addWidget(self.table)
        splitter.setSizes([270, 520])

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

        # Сайт підключено — самі оновлюємо інвентар раз на пів години (перевірка щохвилини)
        self.site_timer = QTimer(self)
        self.site_timer.setInterval(60_000)
        self.site_timer.timeout.connect(self.site_tick)
        self.site_timer.start()

    # ------------------------------------------------------------ відображення

    def reload(self):
        """Перечитати мої предмети з бази (і після оновлення цін теж)."""
        market = db.current_market()
        items = db.get_my_items(market)
        self.sparks = db.get_sparklines([it["market_hash_name"] for it in items], market)
        self.table.horizontalHeaderItem(COL_PRICE).setText(f"Ціна ({db.MARKETS[market]})")
        self.fill_table(items)
        self.on_selection_changed()
        self.start_held_worker()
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

    def held_items(self, it):
        """Клітинки «В інвентарі» і «Від отримання»."""
        since_ts = it.get("held_since")
        if not since_ts:
            held = make_item("—", None, color_for(None))
            held.setToolTip("Дата з'явиться після завантаження інвентаря. Двічі клацніть, щоб вписати вручну.")
            since = make_item("—", None, color_for(None))
            return held, since
        days = max(int((time.time() - since_ts) // 86400), 0)
        exact = it.get("held_exact")
        if exact:
            text = "сьогодні" if days == 0 else f"{days} дн."
        else:
            text = f"з {datetime.fromtimestamp(since_ts).strftime('%d.%m')}"
        count = it.get("held_count") or 0
        held = make_item(text + ("" if count <= 1 else f"\n{count} шт."), days)
        date_text = datetime.fromtimestamp(since_ts).strftime("%d.%m.%Y")
        source = HELD_SOURCES.get(it.get("held_source"), "")
        held.setToolTip(f"{'Отримано' if exact else 'В інвентарі щонайменше з'} {date_text}\n"
                        f"Звідки дата: {source}.\nДвічі клацніть, щоб змінити дату.")
        if not exact:
            held.setForeground(QColor(MUTED))
        before, after, change = it.get("since_before"), it.get("since_after"), it.get("since_change")
        if before is None or after is None or change is None:
            since = make_item("—", None, color_for(None))
            since.setToolTip("Ціну на дату отримання ще шукаємо (історія CSFloat підтягується у фоні).")
            return held, since
        since = make_item(f"{percent(change)}\n{money(before)} → {money(after)}", change, color_for(change))
        qty = it["quantity"]
        since.setToolTip(
            f"З {date_text}: {money(before)} → {money(after)} за 1 шт.\n"
            f"Разом: {money((after - before) * qty, sign=True)} ({percent(change)})\n"
            f"Ціна на дату отримання: {it.get('since_source') or '—'}.")
        return held, since

    def fill_table(self, items):
        self.filling = True
        market = db.current_market()
        sort_col = self.table.horizontalHeader().sortIndicatorSection()
        sort_order = self.table.horizontalHeader().sortIndicatorOrder()
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(items))
        for r, it in enumerate(items):
            icon_item = make_item("", None, align_right=False)
            icon_item.setData(PHOTO_ROLE, it.get("icon_url"))
            self.table.setItem(r, COL_ICON, icon_item)

            name = make_item(it["market_hash_name"], it["market_hash_name"].lower(), align_right=False)
            name.setData(ID_ROLE, it["id"])
            name.setData(Qt.UserRole, it.get("item_page"))
            name.setToolTip(f"{it['market_hash_name']}\nДжерело: "
                            f"{'інвентар Steam' if it['source'] == 'steam' else 'додано вручну'}")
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
            values = self.sparks.get(it["market_hash_name"])
            trend = make_item("" if values else "—", (values[-1] / values[0] - 1) if values and values[0] else None,
                              color_for(None))
            trend.setData(SPARK_ROLE, values)
            if values:
                trend.setToolTip(f"Ціна за ~30 днів: {money(values[0])} → {money(values[-1])}")
            else:
                trend.setToolTip("Історії ціни поки мало — графік з'явиться, щойно вона збереться.")
            self.table.setItem(r, COL_TREND, trend)
            held, since = self.held_items(it)
            self.table.setItem(r, COL_HELD, held)
            self.table.setItem(r, COL_SINCE, since)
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

    # ------------------------------------------------------------ передача на сайт

    def update_site_button(self):
        waiting = bool(self.link_worker and self.link_worker.isRunning())
        self.site_button.setEnabled(not waiting)
        if waiting:
            self.site_button.setText("Чекаю на сайт…")
        elif site_sync.linked_steamid():
            self.site_button.setText("Сайт підключено ✓")
            when = site_sync.last_push()
            sent = datetime.fromtimestamp(when).strftime("%d.%m %H:%M") if when else "ще не передано"
            self.site_button.setToolTip(f"Список іде на cs2tracker.pages.dev, поки програма працює. "
                                        f"Востаннє: {sent}. Натисніть, щоб відключити.")
        else:
            self.site_button.setText("Передавати на сайт")
            self.site_button.setToolTip("Програма бачить і ті скіни, які Steam ховає від сайтів, "
                                        "і передаватиме їх на cs2tracker.pages.dev.\n"
                                        "Надсилаються лише назви, кількість і наліпки. Вхід у Steam лишається на цьому ПК.")

    def toggle_site(self):
        if self.link_worker and self.link_worker.isRunning():
            return
        if site_sync.linked_steamid():
            answer = QMessageBox.question(self, "Сайт", "Відключити сайт? Програма більше не передаватиме "
                                                        "список, а надісланий раніше буде стерто з сайту.")
            if answer == QMessageBox.Yes:
                self.start_link_worker(unlink=True)
            return
        if not steam_session.is_logged_in():
            answer = QMessageBox.question(
                self, "Передавати на сайт",
                "Щоб бачити скіни, які Steam ховає від сайтів, програмі потрібен ваш вхід у Steam.\n\nУвійти зараз?")
            if answer != QMessageBox.Yes:
                return
            self.toggle_steam_login()
            if not steam_session.is_logged_in():
                return
        address, code = site_sync.new_link()
        self.start_link_worker()
        QDesktopServices.openUrl(QUrl(address))
        self.status.setText(f"Відкрив сайт у браузері. Перевірте, що код там {code}, і натисніть «Підключити».")

    def start_link_worker(self, unlink=False):
        self.link_worker = LinkWorker(unlink)
        self.link_worker.done.connect(self.on_link_done)
        self.link_worker.finished.connect(self.update_site_button)
        self.link_worker.start()
        self.update_site_button()

    def on_link_done(self, ok, text):
        self.status.setText(text)
        self.update_site_button()
        if ok and site_sync.linked_steamid():
            self.load_for_site()

    def site_tick(self):
        if site_sync.due() and steam_session.is_logged_in():
            self.load_for_site()

    def load_for_site(self):
        """Тихо оновити свій інвентар; після завантаження він сам піде на сайт."""
        steamid = steam_session.current_steamid()
        if not steamid or (self.inventory_worker and self.inventory_worker.isRunning()):
            return
        site_sync.mark_try()
        self.start_inventory_worker(steamid, quiet=True)

    def on_site_result(self, text):
        if text:
            self.status.setText(text)
        self.update_site_button()

    def shutdown(self):
        """Акуратно зупинити фонові потоки перед закриттям програми."""
        IconCache.instance().shutdown()
        if self.held_worker and self.held_worker.isRunning():
            self.held_worker.requestInterruption()
            self.held_worker.wait(3000)
        self.site_timer.stop()
        if self.link_worker and self.link_worker.isRunning():
            self.link_worker.requestInterruption()
            self.link_worker.wait(3000)
        if self.inventory_worker and self.inventory_worker.isRunning():
            self.inventory_worker.terminate()
            self.inventory_worker.wait(3000)

    # ------------------------------------------------------------ фон: дати отримання і ціни

    def start_held_worker(self, force=False):
        if self.held_worker and self.held_worker.isRunning():
            return
        last = float(db.get_setting(KEY_HELD_CHECK) or 0)
        if not force and time.time() - last < HELD_RECHECK:
            return
        if not db.get_my_item_names():
            return
        db.set_setting(KEY_HELD_CHECK, time.time())
        self.held_worker = HeldWorker(db.current_market(), with_history=True)
        self.held_worker.progress.connect(self.status.setText)
        self.held_worker.done.connect(self.on_held_done)
        self.held_worker.start()

    def on_held_done(self, changed):
        if changed:
            self.status.setText("Дати отримання й історію цін оновлено.")
            QTimer.singleShot(0, self.reload)
        else:
            self.status.setText("")

    def on_selection_changed(self):
        row = self.table.currentRow()
        item = self.table.item(row, COL_NAME) if row >= 0 else None
        if item is None and self.table.rowCount():
            item = self.table.item(0, COL_NAME)
            row = 0
        if item is None:
            self.sell_panel.show_item(None)
            return
        photo = self.table.item(row, COL_ICON)
        self.sell_panel.show_item(item.text(), photo.data(PHOTO_ROLE) if photo else None)

    def edit_held_date(self, row):
        name_item = self.table.item(row, COL_NAME)
        if name_item is None:
            return
        item_id = name_item.data(ID_ROLE)
        dialog = QDialog(self)
        dialog.setWindowTitle("Дата отримання")
        edit = QDateEdit(QDate.currentDate())
        edit.setCalendarPopup(True)
        edit.setDisplayFormat("dd.MM.yyyy")
        edit.setMaximumDate(QDate.currentDate())
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Зберегти")
        buttons.button(QDialogButtonBox.Cancel).setText("Скасувати")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"Коли ви отримали «{name_item.text()}»?"))
        layout.addWidget(edit)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.Accepted:
            day = edit.date()
            ts = datetime(day.year(), day.month(), day.day(), 12).timestamp()
            db.set_acquired_date(item_id, ts)
            self.reload()
            self.start_held_worker(force=True)   # дотягнути ціну на цю дату

    def update_login_button(self):
        self.update_site_button()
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
        self.start_inventory_worker(text)

    def start_inventory_worker(self, text, quiet=False):
        self.quiet_load = quiet
        self.load_button.setEnabled(False)
        self.load_button.setText("Завантаження…")
        self.inventory_worker = InventoryWorker(text)
        self.inventory_worker.progress.connect(self.status.setText)
        self.inventory_worker.succeeded.connect(self.on_inventory_loaded)
        self.inventory_worker.failed.connect(self.on_inventory_failed)
        self.inventory_worker.site.connect(self.on_site_result)
        self.inventory_worker.finished.connect(self.on_inventory_finished)
        self.inventory_worker.start()

    def on_inventory_loaded(self, count, steamid):
        when = datetime.now().strftime("%H:%M")
        self.status.setText(f"Інвентар завантажено о {when}: {count} різних предметів "
                            f"(SteamID64: {steamid}).")
        db.set_setting(KEY_HELD_CHECK, 0)
        self.reload()

    def on_inventory_failed(self, message):
        self.status.setText("Не вдалося завантажити інвентар: " + message.splitlines()[0])
        self.update_login_button()              # вхід міг застаріти
        if not self.quiet_load:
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
        if column in (COL_ICON, COL_NAME, COL_TREND):
            show_chart(self.table.item(row, COL_NAME).text())
        elif column == COL_HELD:
            self.edit_held_date(row)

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
