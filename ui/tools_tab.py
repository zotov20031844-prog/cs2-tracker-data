"""Сторінка «Калькулятори»: скільки отримаю після комісії і трейд-ап (контракт обміну).

Самі розрахунки — у core/calc.py (без інтерфейсу), тут лише поля і таблиці.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QDoubleSpinBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                               QStackedWidget, QTableWidget, QVBoxLayout, QWidget)

import currency
import db
from core import calc
from ui.chart_window import show_chart
from ui.common import ItemSearch, cell, make_table, money, pct_color, photo_cell
from ui.theme import AMBER, GREEN, MUTED, RED, TEXT

DAY = 24 * 3600


# ================================================================ калькулятор продажу

class SellCalc(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.name = None
        self.search = ItemSearch("Який скін продаєте? Почніть вводити назву…")
        self.search.picked.connect(self.set_item)
        self.title = QLabel("Виберіть скін — порахую, скільки ви отримаєте на кожному маркеті.")
        self.title.setObjectName("SectionTitle")
        self.best = QLabel()
        self.best.setTextFormat(Qt.RichText)
        self.table = make_table(["Маркет", "Комісія", "Виставити за", "На руки", "Продати одразу (ордер)",
                                 "На руки одразу"], photo_col=None, name_col=None, row_height=40)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        note = QLabel("«Виставити за» — на 1 цент дешевше за найдешевшу пропозицію (продасться першим, але "
                      "доведеться чекати покупця). «Продати одразу» — у найвищий ордер на купівлю, без очікування. "
                      "Комісії приблизні — змініть їх у колонці «Комісія», вони запам'ятаються. Обмінники "
                      "(CS.MONEY, Loot.farm) не показано: там не можна виставити предмет на продаж.")
        note.setObjectName("Hint")
        note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.search)
        layout.addWidget(self.title)
        layout.addWidget(self.best)
        layout.addWidget(self.table, 1)
        layout.addWidget(note)

    def set_item(self, name):
        self.name = name
        self.fill()

    def fill(self):
        if not self.name:
            return
        fees = db.get_fees()
        options = calc.sell_options(db.get_item_prices(self.name), fees, db.MARKETS)
        self.title.setText(self.name)
        self.table.setRowCount(len(options))
        for i, o in enumerate(options):
            self.table.setItem(i, 0, cell(o["title"], Qt.AlignLeft, bold=i == 0))
            spin = QDoubleSpinBox()
            spin.setRange(0, 30)
            spin.setDecimals(1)
            spin.setSuffix(" %")
            spin.setValue(o["fee"] * 100)
            spin.valueChanged.connect(lambda v, m=o["market"]: self.set_fee(m, v))
            self.table.setCellWidget(i, 1, spin)
            self.table.setItem(i, 2, cell(money(o["list_price"])))
            self.table.setItem(i, 3, cell(money(o["list_net"]), color=GREEN if i == 0 else TEXT, bold=True))
            self.table.setItem(i, 4, cell(money(o["instant"])))
            self.table.setItem(i, 5, cell(money(o["instant_net"]), bold=True))
        if options:
            o = options[0]
            how = "виставивши" if (o["list_net"] or 0) >= (o["instant_net"] or 0) else "продавши в ордер"
            self.best.setText(f"Найбільше на руки: <b style='color:{GREEN}; font-size:14pt'>{money(o['best'])}</b>"
                              f" на {o['title']}, {how}.")
        else:
            self.best.setText(f"<span style='color:{MUTED}'>Цін для цього скіна ще немає.</span>")

    def set_fee(self, market, value):
        fees = db.get_fees()
        fees[market] = round(value / 100, 4)
        db.set_fees(fees)
        # перераховуємо лише суми в рядку, без перебудови таблиці (щоб не збивати фокус)
        for row in range(self.table.rowCount()):
            if self.table.item(row, 0) and self.table.item(row, 0).text() == db.MARKETS.get(market):
                options = {o["market"]: o for o in calc.sell_options(db.get_item_prices(self.name), fees)}
                o = options.get(market)
                if o:
                    self.table.item(row, 3).setText(money(o["list_net"]))
                    self.table.item(row, 5).setText(money(o["instant_net"]))


# ================================================================ трейд-ап

class TradeUp(QWidget):
    SLOTS = 10

    def __init__(self, parent=None):
        super().__init__(parent)
        self.prices = None
        self.inputs = [None] * self.SLOTS      # {name, base, catalog, float, price}
        intro = QLabel("Трейд-ап: 10 скінів однієї рідкості → 1 скін рідкістю вище з тих самих колекцій. "
                       "Виберіть скіни (можна один і натиснути «×10») і вкажіть їхній float.")
        intro.setObjectName("Hint")
        intro.setWordWrap(True)

        self.slots = QTableWidget(self.SLOTS, 5)
        self.slots.setHorizontalHeaderLabels(["Скін", "Float", "Ціна", "", ""])
        self.slots.verticalHeader().setDefaultSectionSize(40)
        self.slots.horizontalHeader().setStretchLastSection(False)
        self.slots.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for col, width in ((1, 104), (2, 84), (3, 64), (4, 48)):
            self.slots.setColumnWidth(col, width)
        self.slots.setShowGrid(False)
        self.slots.setFocusPolicy(Qt.NoFocus)
        self.searches = []
        self.floats = []
        for row in range(self.SLOTS):
            search = ItemSearch("скін…")
            search.picked.connect(lambda name, r=row: self.set_slot(r, name))
            spin = QDoubleSpinBox()
            spin.setRange(0, 1)
            spin.setDecimals(4)
            spin.setSingleStep(0.01)
            spin.valueChanged.connect(lambda v, r=row: self.set_float(r, v))
            fill = QPushButton("×10")
            fill.setToolTip("Поставити цей скін в усі 10 слотів")
            fill.clicked.connect(lambda _=False, r=row: self.fill_all(r))
            clear = QPushButton("✕")
            clear.setToolTip("Очистити слот")
            clear.clicked.connect(lambda _=False, r=row: self.set_slot(r, None))
            self.slots.setCellWidget(row, 0, search)
            self.slots.setCellWidget(row, 1, spin)
            self.slots.setItem(row, 2, cell("—"))
            self.slots.setCellWidget(row, 3, fill)
            self.slots.setCellWidget(row, 4, clear)
            self.searches.append(search)
            self.floats.append(spin)

        left = QFrame()
        left.setObjectName("Card")
        left.setFixedWidth(660)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(16, 12, 16, 12)
        title = QLabel("Що кладете в контракт")
        title.setObjectName("SectionTitle")
        left_layout.addWidget(title)
        left_layout.addWidget(intro)
        left_layout.addWidget(self.slots, 1)

        self.summary = QLabel()
        self.summary.setTextFormat(Qt.RichText)
        self.summary.setWordWrap(True)
        self.errors = QLabel()
        self.errors.setStyleSheet(f"color: {AMBER};")
        self.errors.setWordWrap(True)
        self.results = make_table(["", "Що може випасти", "Шанс", "Float", "Ціна", "Різниця"], row_height=50)
        self.results.cellDoubleClicked.connect(
            lambda row, _c: show_chart(self.results.item(row, 1).data(Qt.UserRole)))
        right = QFrame()
        right.setObjectName("Card")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(16, 12, 16, 12)
        rtitle = QLabel("Результат")
        rtitle.setObjectName("SectionTitle")
        rnote = QLabel("Шанс = частка скінів з колекції серед 10 / кількість можливих скінів у ній. "
                       "Float результату — за правилом з жовтня 2023 (від діапазону кожного скіна). "
                       "Ціни — найнижчі на маркетах, без комісій.")
        rnote.setObjectName("Hint")
        rnote.setWordWrap(True)
        right_layout.addWidget(rtitle)
        right_layout.addWidget(self.summary)
        right_layout.addWidget(self.errors)
        right_layout.addWidget(self.results, 1)
        right_layout.addWidget(rnote)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(left)
        layout.addWidget(right, 1)
        self.calculate()

    def price_of(self, name):
        if self.prices is None:
            self.prices = db.all_best_prices()
        found = self.prices.get(name)
        return found[0] if found else None

    def set_slot(self, row, name):
        search = self.searches[row]
        if not name:
            self.inputs[row] = None
            search.blockSignals(True)
            search.setText("")
            search.blockSignals(False)
            self.slots.item(row, 2).setText("—")
            self.calculate()
            return
        star, prefix, base, wear = db.split_name(name)
        skin = db.skin_catalog().get(star + base)
        lo, hi = db.WEAR_FLOATS.get(wear, (0.0, 1.0))
        if skin and skin.get("min_float") is not None:
            lo, hi = max(lo, skin["min_float"]), min(hi, skin["max_float"])
        start = round((lo + hi) / 2, 4) if hi > lo else lo
        self.inputs[row] = {"name": name, "base": star + base, "skin": skin, "stattrak": prefix == "StatTrak™ ",
                            "price": self.price_of(name), "float": start}
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: search.setText(name))
        self.floats[row].blockSignals(True)
        self.floats[row].setValue(start)
        self.floats[row].blockSignals(False)
        self.slots.item(row, 2).setText(money(self.inputs[row]["price"]))
        self.calculate()

    def set_float(self, row, value):
        if self.inputs[row]:
            self.inputs[row]["float"] = value
            self.calculate()

    def fill_all(self, row):
        if not self.inputs[row]:
            return
        name, value = self.inputs[row]["name"], self.inputs[row]["float"]
        for r in range(self.SLOTS):
            self.set_slot(r, name)
            self.floats[r].setValue(value)

    def calculate(self):
        used = [i for i in self.inputs if i]
        inputs, unknown = [], []
        for i in used:
            skin = i["skin"]
            if not skin or not skin.get("collection") or not skin.get("rarity"):
                unknown.append(i["name"])
                continue
            inputs.append({"base": i["base"], "collection": skin["collection"], "rarity": skin["rarity"],
                           "float": i["float"], "min_float": skin["min_float"], "max_float": skin["max_float"],
                           "price": i["price"], "stattrak": i["stattrak"]})
        pool = db.tradeup_pool()
        target = calc.next_rarity(inputs[0]["rarity"]) if inputs else None
        outcomes = {c: pool.get((c, target), []) for c in {i["collection"] for i in inputs}} if target else {}
        result = calc.tradeup(inputs, outcomes, self.price_of)
        errors = list(result["errors"])
        if unknown:
            errors.append("Немає даних про колекцію: " + ", ".join(unknown[:3]))
        self.errors.setText("\n".join(errors) if used else "")
        cost = result["cost"]
        if used:
            color = GREEN if result["profit"] > 0 else RED
            self.summary.setText(
                f"Вартість контракту: <b>{money(cost)}</b> &nbsp;·&nbsp; Середній результат: <b>{money(result['expected'])}</b>"
                f" &nbsp;·&nbsp; Вигода в середньому: <b style='color:{color}'>{money(result['profit'], sign=True)}</b>"
                f" &nbsp;·&nbsp; Шанс окупитись: <b>{result['chance_profit'] * 100:.0f}%</b>")
        else:
            self.summary.setText(f"<span style='color:{MUTED}'>Додайте скіни ліворуч.</span>")
        icons = db.get_icon_urls() if result["outcomes"] else {}
        self.results.setRowCount(len(result["outcomes"]))
        for row, o in enumerate(result["outcomes"]):
            self.results.setItem(row, 0, photo_cell(o["name"], icons.get(o["name"])))
            self.results.setItem(row, 1, cell(o["name"], Qt.AlignLeft, data=o["name"]))
            self.results.setItem(row, 2, cell(f"{o['chance'] * 100:.1f}%", bold=True))
            self.results.setItem(row, 3, cell(f"{o['float']:.4f}"))
            self.results.setItem(row, 4, cell(money(o["price"])))
            diff = (o["price"] - cost) if o["price"] is not None and cost else None
            self.results.setItem(row, 5, cell(money(diff, sign=True) if diff is not None else "—",
                                              color=pct_color(diff)))


class ToolsTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.sell = SellCalc()
        self.tradeup = TradeUp()
        self.group = QButtonGroup(self)
        top = QHBoxLayout()
        for i, label in enumerate(("Скільки отримаю після комісії", "Трейд-ап")):
            button = QPushButton(label)
            button.setObjectName("Segment")
            button.setCheckable(True)
            self.group.addButton(button, i)
            top.addWidget(button)
        top.addStretch(1)
        self.group.button(0).setChecked(True)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.sell)
        self.pages.addWidget(self.tradeup)
        self.group.idClicked.connect(self.pages.setCurrentIndex)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addLayout(top)
        layout.addWidget(self.pages, 1)

    def reload(self):
        self.tradeup.prices = None
        self.sell.fill()


__all__ = ["ToolsTab", "currency", "DAY"]
