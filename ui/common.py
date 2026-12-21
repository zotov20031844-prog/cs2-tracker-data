"""Невеликі спільні елементи сторінок: пошук скіна з підказками, таблиця з фото, діалоги."""
import time
from datetime import datetime

from PySide6.QtCore import QDate, QSize, Qt, QStringListModel, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QCompleter, QDateEdit, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHeaderView, QLabel,
                               QLineEdit, QSpinBox, QTableWidget, QTableWidgetItem)

import currency
import db
from ui.theme import GREEN, MUTED, RED, TEXT
from ui.widgets import (PHOTO_ROLE, RARITY_ROLE, SPARK_ROLE, IconCache, NameDelegate, PhotoDelegate,
                        SparklineDelegate, schedule_once)

_ALL_NAMES = None


def all_names():
    """Усі назви предметів з бази (кешується — для підказок у полях пошуку)."""
    global _ALL_NAMES
    if _ALL_NAMES is None:
        from contextlib import closing
        with closing(db.connect()) as conn:
            _ALL_NAMES = [r[0] for r in conn.execute("SELECT market_hash_name FROM items ORDER BY market_hash_name")]
    return _ALL_NAMES


class ItemSearch(QLineEdit):
    """Поле «знайти скін»: підказки з усіх назв за частиною слова; Enter / вибір → сигнал picked."""

    picked = Signal(str)

    def __init__(self, placeholder="Знайти скін, наприклад: ak redline", parent=None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.model = QStringListModel(self)
        completer = QCompleter(self.model, self)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        completer.setMaxVisibleItems(12)
        completer.activated.connect(self._choose)
        self.setCompleter(completer)
        self.returnPressed.connect(lambda: self._choose(self.text()))
        QTimer.singleShot(0, lambda: self.model.setStringList(all_names()))

    def _choose(self, text):
        text = text.strip()
        if not text:
            return
        if text not in set(all_names()):
            found = db.search_item_names(text, limit=1)
            if not found:
                return
            text = found[0]["market_hash_name"]
        self.picked.emit(text)
        QTimer.singleShot(0, self.clear)


def make_table(headers, photo_col=0, name_col=1, spark_col=None, row_height=52):
    """Таблиця в стилі програми: фото, назва у два рядки, (міні-графік)."""
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(row_height)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setShowGrid(False)
    table.setAlternatingRowColors(True)
    table.setFocusPolicy(Qt.NoFocus)
    header = table.horizontalHeader()
    header.setHighlightSections(False)
    for col in range(len(headers)):
        header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
    if photo_col is not None:
        table.setItemDelegateForColumn(photo_col, PhotoDelegate(table, QSize(56, 40)))
        header.setSectionResizeMode(photo_col, QHeaderView.Fixed)
        table.setColumnWidth(photo_col, 70)
    if name_col is not None:
        table.setItemDelegateForColumn(name_col, NameDelegate(table))
        header.setSectionResizeMode(name_col, QHeaderView.Stretch)
    if spark_col is not None:
        table.setItemDelegateForColumn(spark_col, SparklineDelegate(table))
        header.setSectionResizeMode(spark_col, QHeaderView.Fixed)
        table.setColumnWidth(spark_col, 130)
    IconCache.instance().loaded.connect(
        lambda _u: schedule_once(table, "_icon_timer", 80, table.viewport().update))
    return table


def cell(text, align=Qt.AlignCenter, color=None, data=None, bold=False, tip=None):
    item = QTableWidgetItem(text)
    item.setTextAlignment(int(align | Qt.AlignVCenter))
    if color:
        item.setForeground(QColor(color))
    if data is not None:
        item.setData(Qt.UserRole, data)
    if bold:
        font = item.font()
        font.setBold(True)
        item.setFont(font)
    if tip:
        item.setToolTip(tip)
    return item


def photo_cell(name, icon_url):
    item = QTableWidgetItem()
    item.setData(PHOTO_ROLE, icon_url)
    item.setData(RARITY_ROLE, db.rarity_color(name))
    item.setData(Qt.UserRole, name)
    return item


def spark_cell(values):
    item = QTableWidgetItem()
    item.setData(SPARK_ROLE, values)
    return item


def pct_text(value):
    return "—" if value is None else f"{value:+.1f}%"


def pct_color(value, inverse=False):
    if value is None or abs(value) < 0.05:
        return MUTED
    good = value > 0 if not inverse else value < 0
    return GREEN if good else RED


def money(value, sign=False):
    return currency.money(value, sign=sign)


def date_text(ts):
    return datetime.fromtimestamp(ts).strftime("%d.%m.%Y") if ts else "—"


class TargetDialog(QDialog):
    """Додати в бажане: цільова ціна і напрямок."""

    def __init__(self, name, price=None, current=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Додати в бажане")
        form = QFormLayout(self)
        title = QLabel(f"<b>{name}</b>")
        title.setWordWrap(True)
        form.addRow(title)
        if price:
            form.addRow("Зараз:", QLabel(f"від {money(price)}"))
        self.direction = QComboBox()
        self.direction.addItem("стане дешевшою за", "below")
        self.direction.addItem("стане дорожчою за", "above")
        self.target = QDoubleSpinBox()
        self.target.setRange(0, 1_000_000)
        self.target.setDecimals(2)
        self.target.setPrefix(currency.symbol())
        self.target.setSpecialValueText("без цілі — просто стежити")
        start = (current or {}).get("target") or (round(price * 0.9, 2) if price else 0)
        self.target.setValue(currency.to_display(start) or 0)
        if current and current.get("direction"):
            self.direction.setCurrentIndex(self.direction.findData(current["direction"]))
        form.addRow("Сповістити, коли ціна", self.direction)
        form.addRow("", self.target)
        hint = QLabel("Сповіщення прийде біля годинника, коли ціна на будь-якому маркеті досягне цілі.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        form.addRow(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Зберегти")
        buttons.button(QDialogButtonBox.Cancel).setText("Скасувати")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self):
        value = self.target.value()
        return (currency.from_display(value) if value else None), self.direction.currentData()


class DealDialog(QDialog):
    """Записати угоду: купівля або продаж."""

    def __init__(self, name=None, price=None, kind="buy", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Нова угода")
        self.setMinimumWidth(460)
        form = QFormLayout(self)
        self.kind = QComboBox()
        self.kind.addItem("Купівля", "buy")
        self.kind.addItem("Продаж", "sell")
        self.kind.setCurrentIndex(self.kind.findData(kind))
        self.search = ItemSearch()
        if name:
            self.search.setText(name)
        self.search.picked.connect(lambda n: QTimer.singleShot(10, lambda: self.search.setText(n)))
        self.price = QDoubleSpinBox()
        self.price.setRange(0, 1_000_000)
        self.price.setDecimals(2)
        self.price.setPrefix(currency.symbol())
        if price:
            self.price.setValue(currency.to_display(price))
        self.quantity = QSpinBox()
        self.quantity.setRange(1, 10_000)
        self.date = QDateEdit(QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd.MM.yyyy")
        self.market = QComboBox()
        self.market.addItem("—", None)
        for key, title in db.MARKETS.items():
            self.market.addItem(title, key)
        self.market.addItem("Steam / обмін", "steam")
        form.addRow("Що:", self.kind)
        form.addRow("Скін:", self.search)
        form.addRow("Ціна за 1 шт.:", self.price)
        form.addRow("Кількість:", self.quantity)
        form.addRow("Дата:", self.date)
        form.addRow("Де:", self.market)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Зберегти")
        buttons.button(QDialogButtonBox.Cancel).setText("Скасувати")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self):
        day = self.date.date()
        ts = int(time.mktime((day.year(), day.month(), day.day(), 12, 0, 0, 0, 0, -1)))
        return {"name": self.search.text().strip(), "kind": self.kind.currentData(),
                "price": currency.from_display(self.price.value()), "quantity": self.quantity.value(),
                "ts": ts, "market": self.market.currentData()}


__all__ = ["ItemSearch", "make_table", "cell", "photo_cell", "spark_cell", "pct_text", "pct_color",
           "money", "date_text", "TargetDialog", "DealDialog", "TEXT"]
