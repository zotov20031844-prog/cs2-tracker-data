"""Вкладка "Ринок": таблиця всіх скінів із пошуком, фільтрами та сортуванням."""
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDoubleSpinBox, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QPushButton, QSpinBox,
                               QTableView, QVBoxLayout, QWidget)

import currency
import db
from ui.chart_window import show_chart
from ui.theme import GREEN, MUTED, RED

# (заголовок колонки, ключ у словнику рядка, тип значення)
COLUMNS = [
    ("Назва", "market_hash_name", "text"),
    ("Тип", "category", "text"),
    ("Ціна", "price", "money"),
    ("Зміна 24 год", "change_24h", "percent"),
    ("Зміна 7 днів", "change_7d", "percent"),
    ("Зміна 30 днів", "change_30d", "percent"),
    ("Продажі 24 год", "volume_24h", "int"),
    ("Пропозицій", "quantity", "int"),
    ("Продати одразу", "buy_order", "money"),
]
COL_VOLUME, COL_OFFERS, COL_SELL = 6, 7, 8

# Підказки для інших маркетів (там немає історії продажів — зміни рахуються з власних знімків)
CSGO_TIPS = {
    "price": "Найдешевша пропозиція на маркеті — стільки заплатите ви",
    "change_24h": "Ціна зараз проти ціни 24 год тому (з'явиться, коли накопичиться доба історії)",
    "change_7d": "Ціна зараз проти ціни 7 днів тому",
    "change_30d": "Ціна зараз проти ціни 30 днів тому",
    "quantity": "Скільки зараз пропозицій продажу на маркеті",
    "buy_order": "Найвищий ордер на купівлю — стільки отримаєте, якщо продати миттєво",
}

HEADER_TIPS = {
    "price": "Найдешевша пропозиція на Skinport (або рекомендована ціна, якщо пропозицій немає)",
    "change_24h": "Медіана продажів за 24 год порівняно з медіаною за 7 днів",
    "change_7d": "Медіана продажів за 7 днів порівняно з медіаною за 30 днів",
    "change_30d": "Медіана продажів за 30 днів порівняно з медіаною за 90 днів",
    "volume_24h": "Скільки разів предмет продали на Skinport за останні 24 год",
    "quantity": "Скільки зараз пропозицій продажу на Skinport",
}

COLOR_GREEN = QColor(GREEN)
COLOR_RED = QColor(RED)
COLOR_MUTED = QColor(MUTED)


def format_value(value, kind):
    if value is None:
        return "—"
    if kind == "money":
        return currency.money(value)
    if kind == "percent":
        return f"{value:+.1f}%"
    if kind == "int":
        return f"{int(value):,}".replace(",", " ")
    return str(value)


class MarketModel(QAbstractTableModel):
    """Модель даних таблиці. Сортування робиться тут, у Python, — так швидше для 20 000+ рядків."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self.market = "skinport"

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation != Qt.Horizontal:
            return None
        title, key, _ = COLUMNS[section]
        if role == Qt.DisplayRole:
            return title
        if role == Qt.ToolTipRole:
            tips = CSGO_TIPS if self.market != "skinport" else HEADER_TIPS
            return tips.get(key)
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        _, key, kind = COLUMNS[index.column()]
        value = row.get(key)

        if role == Qt.DisplayRole:
            return format_value(value, kind)
        if role == Qt.ForegroundRole:
            if kind == "percent":
                if value is None:
                    return COLOR_MUTED
                if value > 0:
                    return COLOR_GREEN
                if value < 0:
                    return COLOR_RED
            return None
        if role == Qt.TextAlignmentRole:
            if kind == "text":
                return int(Qt.AlignLeft | Qt.AlignVCenter)
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.ToolTipRole and key == "market_hash_name":
            return value
        return None

    def sort(self, column, order=Qt.AscendingOrder):
        _, key, kind = COLUMNS[column]
        descending = order == Qt.DescendingOrder

        if kind == "text":
            def sort_key(r):
                return (r.get(key) or "").lower()
            self.beginResetModel()
            self.rows.sort(key=sort_key, reverse=descending)
            self.endResetModel()
            return

        # Числа: порожні значення ("—") завжди внизу таблиці
        with_value = [r for r in self.rows if r.get(key) is not None]
        without_value = [r for r in self.rows if r.get(key) is None]
        with_value.sort(key=lambda r: r[key], reverse=descending)
        self.beginResetModel()
        self.rows = with_value + without_value
        self.endResetModel()


class MarketFilter(QSortFilterProxyModel):
    """Фільтр рядків: пошук за назвою, тип, діапазон цін, мінімум продажів."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.words = []
        self.category = None
        self.min_price = 0.0
        self.max_price = 0.0     # 0 — без обмеження
        self.min_volume = 0
        self.volume_key = "volume_24h"   # для Market.CSGO фільтруємо за кількістю пропозицій

    def set_filters(self, text, category, min_price, max_price, min_volume):
        def apply():
            self.words = text.lower().split()
            self.category = category
            self.min_price = min_price
            self.max_price = max_price
            self.min_volume = min_volume

        if hasattr(self, "beginFilterChange"):   # нові версії Qt (6.10+)
            self.beginFilterChange()
            apply()
            self.endFilterChange()
        else:
            apply()
            self.invalidateFilter()

    def filterAcceptsRow(self, source_row, source_parent):
        row = self.sourceModel().rows[source_row]
        name = row["market_hash_name"].lower()
        for word in self.words:
            if word not in name:
                return False
        if self.category and row["category"] != self.category:
            return False
        price = row["price"]
        if self.min_price > 0 and (price is None or price < self.min_price):
            return False
        if self.max_price > 0 and (price is None or price > self.max_price):
            return False
        if self.min_volume > 0 and (row[self.volume_key] or 0) < self.min_volume:
            return False
        return True

    def sort(self, column, order=Qt.AscendingOrder):
        # Передаємо сортування моделі: вона сортує сама, а фільтр зберігає її порядок.
        self.sourceModel().sort(column, order)


class MarketTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

        # ---- рядок фільтрів
        self.search = QLineEdit()
        self.search.setPlaceholderText("Пошук за назвою, наприклад: ak redline")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(260)

        self.category = QComboBox()
        self.category.setMinimumWidth(150)

        self.min_price = QDoubleSpinBox()
        self.max_price = QDoubleSpinBox()
        for spin in (self.min_price, self.max_price):
            spin.setRange(0, 1_000_000)
            spin.setDecimals(2)
            spin.setPrefix(currency.symbol())
            spin.setSpecialValueText("—")   # 0 показується як "—" і означає "без обмеження"
            spin.setMinimumWidth(100)

        self.min_volume = QSpinBox()
        self.min_volume.setRange(0, 100_000)
        self.min_volume.setSpecialValueText("—")
        self.min_volume.setMinimumWidth(70)

        reset_button = QPushButton("Скинути фільтри")
        reset_button.clicked.connect(self.reset_filters)

        filters = QHBoxLayout()
        filters.addWidget(self.search, 2)
        filters.addWidget(QLabel("Тип:"))
        filters.addWidget(self.category)
        filters.addWidget(QLabel("Ціна від:"))
        filters.addWidget(self.min_price)
        filters.addWidget(QLabel("до:"))
        filters.addWidget(self.max_price)
        self.min_volume_label = QLabel("Мін. продажів за 24 год:")
        filters.addWidget(self.min_volume_label)
        filters.addWidget(self.min_volume)
        filters.addWidget(reset_button)

        # ---- таблиця
        self.model = MarketModel(self)
        self.proxy = MarketFilter(self)
        self.proxy.setSourceModel(self.model)

        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setShowGrid(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for col in range(1, len(COLUMNS)):
            header.setSectionResizeMode(col, QHeaderView.Interactive)
            self.table.setColumnWidth(col, 120)
        self.table.setColumnWidth(1, 130)
        self.table.doubleClicked.connect(self.open_item)

        # ---- нижній рядок
        self.count_label = QLabel()
        hint = QLabel("Подвійний клік — графік ціни предмета. "
                      "Наведіть мишку на заголовок колонки, щоб побачити, як рахується значення.")
        hint.setObjectName("Hint")
        bottom = QHBoxLayout()
        bottom.addWidget(self.count_label)
        bottom.addStretch()
        bottom.addWidget(hint)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(filters)
        layout.addWidget(self.table)
        layout.addLayout(bottom)

        # Фільтр застосовується з невеликою затримкою, щоб не гальмувати під час набору тексту
        self.filter_timer = QTimer(self)
        self.filter_timer.setSingleShot(True)
        self.filter_timer.setInterval(250)
        self.filter_timer.timeout.connect(self.apply_filters)

        self.search.textChanged.connect(self.filter_timer.start)
        self.category.currentIndexChanged.connect(self.filter_timer.start)
        self.min_price.valueChanged.connect(self.filter_timer.start)
        self.max_price.valueChanged.connect(self.filter_timer.start)
        self.min_volume.valueChanged.connect(self.filter_timer.start)

        self.reload()
        # За замовчуванням: найбільше продажів за добу — зверху
        self.table.sortByColumn(COL_VOLUME if db.current_market() == "skinport" else COL_OFFERS,
                                Qt.DescendingOrder)

    # ------------------------------------------------------------ дії

    def reload(self):
        """Перечитати дані з бази (викликається після кожного оновлення цін)."""
        current = self.category.currentData()
        self.category.blockSignals(True)
        self.category.clear()
        self.category.addItem("Усі типи", None)
        for name in db.get_categories():
            self.category.addItem(name, name)
        index = self.category.findData(current)
        self.category.setCurrentIndex(index if index >= 0 else 0)
        self.category.blockSignals(False)

        market = db.current_market()
        self.model.market = market
        for spin in (self.min_price, self.max_price):
            spin.setPrefix(currency.symbol())
        csgo = market != "skinport"   # історія продажів є лише на Skinport
        self.proxy.volume_key = "quantity" if csgo else "volume_24h"
        self.min_volume_label.setText("Мін. пропозицій:" if csgo else "Мін. продажів за 24 год:")
        self.table.setColumnHidden(COL_VOLUME, csgo)
        self.table.setColumnHidden(COL_SELL, market not in db.ORDER_MARKETS)
        self.model.set_rows(db.get_market_rows(market))
        header = self.table.horizontalHeader()
        if csgo and header.sortIndicatorSection() == COL_VOLUME:
            header.setSortIndicator(COL_OFFERS, Qt.DescendingOrder)
        if market not in db.ORDER_MARKETS and header.sortIndicatorSection() == COL_SELL:
            header.setSortIndicator(COL_OFFERS, Qt.DescendingOrder)
        if header.sortIndicatorSection() >= 0 and self.model.rows:
            self.model.sort(header.sortIndicatorSection(), header.sortIndicatorOrder())
        self.apply_filters()

    def apply_filters(self):
        self.proxy.set_filters(
            self.search.text(),
            self.category.currentData(),
            currency.from_display(self.min_price.value()),   # фільтри — у вибраній валюті
            currency.from_display(self.max_price.value()),
            self.min_volume.value(),
        )
        total = self.model.rowCount()
        shown = self.proxy.rowCount()
        if total == 0:
            self.count_label.setText("Даних ще немає — зачекайте, поки завершиться перше завантаження.")
        else:
            self.count_label.setText(f"Показано {shown:,} з {total:,} предметів".replace(",", " "))

    def reset_filters(self):
        for widget in (self.search, self.category, self.min_price, self.max_price, self.min_volume):
            widget.blockSignals(True)
        self.search.clear()
        self.category.setCurrentIndex(0)
        self.min_price.setValue(0)
        self.max_price.setValue(0)
        self.min_volume.setValue(0)
        for widget in (self.search, self.category, self.min_price, self.max_price, self.min_volume):
            widget.blockSignals(False)
        self.apply_filters()

    def open_item(self, proxy_index):
        source_index = self.proxy.mapToSource(proxy_index)
        row = self.model.rows[source_index.row()]
        show_chart(row["market_hash_name"])
