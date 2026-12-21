"""Сторінка «Угоди»: що купив, що продав і скільки заробив.

Прибуток рахується методом FIFO (першим продається те, що першим куплене) — core.calc.fifo_pnl.
Відкриті позиції (куплене, але ще не продане) оцінюються за поточною найнижчою ціною на маркетах.
"""
from datetime import datetime

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout,
                               QWidget)

import db
from core import calc
from ui.chart_window import show_chart
from ui.common import DealDialog, cell, date_text, make_table, money, pct_color, photo_cell
from ui.hub import hub
from ui.theme import GREEN, MUTED, RED, TEXT_2, style_plot

HEADERS = ["Дата", "", "", "Скін", "К-сть", "Ціна", "Сума", "Де", "Прибуток", ""]
COL_DATE, COL_KIND, COL_PHOTO, COL_NAME, COL_QTY, COL_PRICE, COL_SUM, COL_MARKET, COL_PROFIT, COL_DEL = range(10)
MONTHS_UA = ["січ", "лют", "бер", "кві", "тра", "чер", "лип", "сер", "вер", "жов", "лис", "гру"]


def kpi(caption):
    card = QFrame()
    card.setObjectName("Card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(16, 12, 16, 12)
    layout.setSpacing(2)
    title = QLabel(caption.upper())
    title.setObjectName("CardCaption")
    value = QLabel("—")
    value.setObjectName("CardValue")
    note = QLabel("")
    note.setObjectName("CardNote")
    layout.addWidget(title)
    layout.addWidget(value)
    layout.addWidget(note)
    return card, value, note


class DealsTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        buy = QPushButton("+ Купівля")
        buy.setObjectName("Primary")
        buy.clicked.connect(lambda: self.add("buy"))
        sell = QPushButton("+ Продаж")
        sell.clicked.connect(lambda: self.add("sell"))
        top = QHBoxLayout()
        hint = QLabel("Записуйте покупки й продажі — програма порахує прибуток за кожен місяць.")
        hint.setObjectName("Hint")
        top.addWidget(hint, 1)
        top.addWidget(buy)
        top.addWidget(sell)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        c1, self.month_value, self.month_note = kpi("Прибуток за цей місяць")
        c2, self.total_value, self.total_note = kpi("Прибуток за весь час")
        c3, self.open_value, self.open_note = kpi("Не продане зараз коштує")
        c4, self.turn_value, self.turn_note = kpi("Оборот цього місяця")
        for c in (c1, c2, c3, c4):
            cards.addWidget(c, 1)

        self.table = make_table(HEADERS, photo_col=COL_PHOTO, name_col=COL_NAME)
        self.table.cellDoubleClicked.connect(self.on_double)
        self.table.cellClicked.connect(lambda row, col: col == COL_DEL and self.delete(
            self.table.item(row, COL_DEL).data(Qt.UserRole)))

        side = QFrame()
        side.setObjectName("Card")
        side.setFixedWidth(400)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(16, 12, 16, 12)
        title = QLabel("Прибуток по місяцях")
        title.setObjectName("SectionTitle")
        self.plot = pg.PlotWidget()
        style_plot(self.plot)
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        self.plot.setFixedHeight(220)
        self.months = make_table(["Місяць", "Витрачено", "Отримано", "Прибуток"], photo_col=None, name_col=None,
                                 row_height=32)
        side_layout.addWidget(title)
        side_layout.addWidget(self.plot)
        side_layout.addWidget(self.months, 1)

        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self.table, 1)
        body.addWidget(side)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addLayout(top)
        layout.addLayout(cards)
        layout.addLayout(body, 1)
        hub.deals_changed.connect(self.reload)
        self.reload()

    def add(self, kind, name=None, price=None):
        dialog = DealDialog(name, price, kind, self)
        if dialog.exec():
            v = dialog.values()
            if not v["name"] or not v["price"]:
                QMessageBox.warning(self, "Угоди", "Вкажіть скін і ціну.")
                return
            db.add_deal(v["name"], v["kind"], v["price"], v["quantity"], v["ts"], v["market"])
            hub.deals_changed.emit()

    def reload(self):
        deals = db.get_deals()
        result = calc.fifo_pnl(deals)
        titles = dict(db.MARKETS, steam="Steam / обмін")
        self.table.setRowCount(len(deals))
        for i, d in enumerate(deals):
            name = d["name"]
            is_buy = d["kind"] == "buy"
            self.table.setItem(i, COL_DATE, cell(date_text(d["ts"])))
            self.table.setItem(i, COL_KIND, cell("Купівля" if is_buy else "Продаж",
                                                 color=TEXT_2 if is_buy else GREEN, data=d["id"]))
            self.table.setItem(i, COL_PHOTO, photo_cell(name, d.get("icon_url")))
            self.table.setItem(i, COL_NAME, cell(name, Qt.AlignLeft, data=name))
            self.table.setItem(i, COL_QTY, cell(str(d["quantity"])))
            self.table.setItem(i, COL_PRICE, cell(money(d["price"])))
            total = d["price"] * d["quantity"]
            self.table.setItem(i, COL_SUM, cell(("−" if is_buy else "+") + money(total), bold=True))
            self.table.setItem(i, COL_MARKET, cell(titles.get(d["market"], "—"), color=MUTED))
            profit = None if is_buy else result["sells"].get(d["id"])
            self.table.setItem(i, COL_PROFIT, cell("" if profit is None else money(profit, sign=True),
                                                   color=pct_color(profit), bold=True))
            self.table.setItem(i, COL_DEL, cell("✕", color=MUTED, data=d["id"], tip="Видалити угоду"))

        month_key = datetime.now().strftime("%Y-%m")
        this = next((m for m in result["months"] if m[0] == month_key), (month_key, 0, 0, 0))
        self.month_value.setText(money(this[3], sign=True))
        self.month_value.setStyleSheet(f"color: {pct_color(this[3])};")
        self.month_note.setText(f"{MONTHS_UA[datetime.now().month - 1]} {datetime.now().year}")
        self.total_value.setText(money(result["realized"], sign=True))
        self.total_value.setStyleSheet(f"color: {pct_color(result['realized'])};")
        self.total_note.setText(f"угод: {len(deals)}")
        self.turn_value.setText(money(this[1] + this[2]))
        self.turn_note.setText(f"куплено на {money(this[1])} · продано на {money(this[2])}")
        value = cost = 0.0
        for name, (count, avg_cost) in result["open"].items():
            price = db.best_price(name)
            if price:
                value += price * count
                cost += avg_cost * count
        self.open_value.setText(money(value))
        diff = value - cost
        self.open_note.setText(f"якщо продати: {money(diff, sign=True)} до покупки" if cost else "немає")
        self.open_note.setStyleSheet(f"color: {pct_color(diff) if cost else MUTED};")

        months = result["months"]
        self.months.setRowCount(len(months))
        for i, (month, spent, got, profit) in enumerate(months):
            year, mon = month.split("-")
            self.months.setItem(i, 0, cell(f"{MONTHS_UA[int(mon) - 1]} {year}", Qt.AlignLeft))
            self.months.setItem(i, 1, cell(money(spent)))
            self.months.setItem(i, 2, cell(money(got)))
            self.months.setItem(i, 3, cell(money(profit, sign=True), color=pct_color(profit), bold=True))
        self.plot.clear()
        last = list(reversed(months[:12]))
        if last:
            xs = list(range(len(last)))
            heights = [m[3] for m in last]
            brushes = [pg.mkBrush(GREEN if h >= 0 else RED) for h in heights]
            self.plot.addItem(pg.BarGraphItem(x=xs, height=heights, width=0.6, brushes=brushes, pen=None))
            axis = self.plot.getAxis("bottom")
            axis.setTicks([[(x, MONTHS_UA[int(m[0].split("-")[1]) - 1]) for x, m in zip(xs, last)]])

    def delete(self, deal_id):
        if QMessageBox.question(self, "Угоди", "Видалити цю угоду?") == QMessageBox.Yes:
            db.delete_deal(deal_id)
            hub.deals_changed.emit()

    def on_double(self, row, _col):
        item = self.table.item(row, COL_NAME)
        if item:
            show_chart(item.data(Qt.UserRole))
