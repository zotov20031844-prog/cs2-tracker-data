"""Вкладка "Топ рухів": що найбільше виросло та впало за 24 год і за 7 днів."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDoubleSpinBox, QFrame, QGridLayout,
                               QGroupBox, QHBoxLayout, QHeaderView, QLabel, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import currency
import db
from ui.chart_window import show_chart
from ui.theme import GREEN, MUTED, RED

# Ключі в таблиці settings, щоб фільтри запам'ятовувались між запусками
KEY_MIN_PRICE = "movers_min_price"
KEY_MIN_VOLUME = "movers_min_volume"
KEY_LIMIT = "movers_limit"

HEADERS = ["Назва", "Ціна зараз", "Була", "Зміна", "Продажі"]

# (заголовок блоку, період, зростання?)
LISTS = [
    ("Найбільше виросли за 24 год", "24h", True),
    ("Найбільше впали за 24 год", "24h", False),
    ("Найбільше виросли за 7 днів", "7d", True),
    ("Найбільше впали за 7 днів", "7d", False),
]


def number_item(text, value=None, color=None):
    item = QTableWidgetItem(text)
    item.setTextAlignment(int(Qt.AlignRight | Qt.AlignVCenter))
    if color:
        item.setForeground(QColor(color))
    return item


class MoverTable(QTableWidget):
    """Одна таблиця зі списком рухів."""

    def __init__(self, parent=None):
        super().__init__(0, len(HEADERS), parent)
        self.setHorizontalHeaderLabels(HEADERS)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setAlternatingRowColors(True)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(30)
        self.setShowGrid(False)
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for col in range(1, len(HEADERS)):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.names = []
        self.cellDoubleClicked.connect(self.open_item)

    def fill(self, rows):
        self.setRowCount(len(rows))
        self.names = []
        for r, row in enumerate(rows):
            change = row["change_pct"]
            color = GREEN if change > 0 else RED
            name = QTableWidgetItem(row["market_hash_name"])
            name.setToolTip(f"{row['market_hash_name']}\nТип: {row['category']}")
            self.setItem(r, 0, name)
            self.setItem(r, 1, number_item(currency.money(row["price_now"])))
            self.setItem(r, 2, number_item(currency.money(row["price_before"]), color=MUTED))
            self.setItem(r, 3, number_item(f"{change:+.1f}%", color=color))
            self.setItem(r, 4, number_item(str(row["volume"])))
            self.names.append(row["market_hash_name"])

    def open_item(self, row, _column):
        if 0 <= row < len(self.names):
            show_chart(self.names[row])


class MoversTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

        # ---- фільтри (зберігаються в базі)
        self.min_price = QDoubleSpinBox()
        self.min_price.setRange(0, 100_000)
        self.min_price.setDecimals(2)
        self.min_price.setPrefix(currency.symbol())
        # у базі — долари, у полі — вибрана валюта
        self.min_price.setValue(currency.to_display(float(db.get_setting(KEY_MIN_PRICE, 1.0))))

        self.min_volume = QSpinBox()
        self.min_volume.setRange(0, 100_000)
        self.min_volume.setValue(int(db.get_setting(KEY_MIN_VOLUME, 5)))

        self.limit = QComboBox()
        for n in (10, 20, 50, 100):
            self.limit.addItem(str(n), n)
        index = self.limit.findData(int(db.get_setting(KEY_LIMIT, 20)))
        self.limit.setCurrentIndex(index if index >= 0 else 1)

        top = QHBoxLayout()
        top.addWidget(QLabel("Мінімальна ціна:"))
        top.addWidget(self.min_price)
        top.addSpacing(16)
        self.min_volume_label = QLabel("Мінімум продажів за період:")
        top.addWidget(self.min_volume_label)
        top.addWidget(self.min_volume)
        top.addSpacing(16)
        top.addWidget(QLabel("Показувати по:"))
        top.addWidget(self.limit)
        top.addStretch()

        # ---- чотири списки 2×2
        grid = QGridLayout()
        self.tables = []
        for i, (title, period, rising) in enumerate(LISTS):
            box = QFrame()
            box.setObjectName("Card")
            color = GREEN if rising else RED
            caption = QLabel(("▲  " if rising else "▼  ") + title)
            caption.setObjectName("SectionTitle")
            caption.setStyleSheet(f"color: {color};")
            table = MoverTable()
            table.setStyleSheet("QTableWidget { border: none; }")
            box_layout = QVBoxLayout(box)
            box_layout.setContentsMargins(14, 12, 14, 8)
            box_layout.addWidget(caption)
            box_layout.addWidget(table)
            grid.addWidget(box, i // 2, i % 2)
            self.tables.append((table, period, rising))

        self.hint = hint = QLabel()
        hint.setObjectName("Hint")
        hint.setWordWrap(True)

        grid.setSpacing(12)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(top)
        layout.addLayout(grid, 1)
        layout.addWidget(hint)

        # Невелика затримка, щоб не перераховувати на кожне натискання стрілочок
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self.on_filters_changed)
        self.min_price.valueChanged.connect(self.timer.start)
        self.min_volume.valueChanged.connect(self.timer.start)
        self.limit.currentIndexChanged.connect(self.timer.start)

        self.reload()

    def on_filters_changed(self):
        db.set_setting(KEY_MIN_PRICE, currency.from_display(self.min_price.value()))
        db.set_setting(KEY_MIN_VOLUME, self.min_volume.value())
        db.set_setting(KEY_LIMIT, self.limit.currentData())
        self.reload()

    def reload(self):
        """Перерахувати всі чотири списки (викликається і після оновлення цін)."""
        market = db.current_market()
        self.min_price.blockSignals(True)          # валюта могла змінитись у налаштуваннях
        self.min_price.setPrefix(currency.symbol())
        self.min_price.setValue(currency.to_display(float(db.get_setting(KEY_MIN_PRICE, 1.0))))
        self.min_volume.blockSignals(True)
        self.min_volume.setValue(int(db.get_setting(KEY_MIN_VOLUME, 5)))
        self.min_volume.blockSignals(False)
        self.limit.blockSignals(True)
        index = self.limit.findData(int(db.get_setting(KEY_LIMIT, 20)))
        self.limit.setCurrentIndex(index if index >= 0 else 1)
        self.limit.blockSignals(False)
        self.min_price.blockSignals(False)
        if market != "skinport":
            title = db.MARKETS[market]
            self.min_volume_label.setText("Мінімум пропозицій:")
            days = db.history_span(market) / 86400
            text = (f"{title}: ціна зараз проти ціни 24 год / 7 днів тому (з історії GitHub-збирача). "
                    "Подвійний клік — графік ціни предмета.")
            if days < 1:
                text = (f"{title} не дає історії продажів, тому зміни рахуються з накопичених знімків. "
                        f"Історії зараз: {days * 24:.0f} год — списки за 24 год з'являться через добу "
                        "роботи програми, за 7 днів — через тиждень. " + text)
            elif days < 7:
                text = "Списки за 7 днів з'являться, коли історії буде тиждень. " + text
            self.hint.setText(text)
        else:
            self.min_volume_label.setText("Мінімум продажів за період:")
            self.hint.setText(
                "Skinport: 24 год — медіана продажів за добу проти медіани за 7 днів;  "
                "7 днів — медіана за тиждень проти медіани за 30 днів.  "
                "Подвійний клік — графік ціни предмета.")
        for table, period, rising in self.tables:
            rows = db.get_top_movers(
                period=period,
                min_price=float(db.get_setting(KEY_MIN_PRICE, 1.0)),
                min_volume=self.min_volume.value(),
                limit=self.limit.currentData(),
                rising=rising,
                market=market,
            )
            table.fill(rows)
