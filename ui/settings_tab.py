"""Вкладка "Налаштування": оновлення, валюта, Steam, фільтри, сповіщення, історія, фон.

Кожна зміна зберігається в базу одразу (кнопки «Зберегти» немає).
Коли змінюється щось, що впливає на таблиці (валюта, фільтри), вкладка подає сигнал changed —
головне вікно перечитує всі вкладки.
"""
import os

from PySide6.QtCore import QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QScrollArea, QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

import currency
import db
from api import history_sync, nbu, steam_session
from ui.movers_tab import KEY_LIMIT, KEY_MIN_PRICE, KEY_MIN_VOLUME
from ui.my_items_tab import KEY_STEAM_ID
from ui.theme import GREEN, MUTED, RED

# Ключі налаштувань, які читає головне вікно
KEY_NOTIFY = "notify_enabled"          # "1" / "0"
KEY_NOTIFY_PCT = "notify_percent"      # поріг зміни ціни, %
KEY_TRAY = "tray_enabled"              # "1" — при закритті ховатися біля годинника і працювати далі
DEFAULT_NOTIFY_PCT = 5.0


def setting_on(key, default="1"):
    return db.get_setting(key, default) == "1"


class RateWorker(QThread):
    """Фоновий запит курсу НБУ, щоб вікно не зависало."""

    done = Signal(str, bool)   # текст, успіх

    def run(self):
        try:
            value = currency.refresh_rate(force=True, log=lambda *_: None)
            self.done.emit(f"{value:.4f} грн за $1", True)
        except nbu.NbuError as error:
            self.done.emit(str(error), False)
        except Exception as error:
            self.done.emit(f"Неочікувана помилка: {error}", False)


def group(title):
    box = QGroupBox(title)
    form = QFormLayout(box)
    form.setLabelAlignment(form.labelAlignment())
    return box, form


def hint(text):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setObjectName("Hint")
    label.setStyleSheet("font-weight: normal;")
    label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.MinimumExpanding)
    return label


class SettingsTab(QWidget):
    changed = Signal()             # треба перечитати таблиці (валюта, фільтри)
    test_notification = Signal()   # показати пробне сповіщення

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rate_worker = None

        # ---- 1. Оновлення
        box_update, f = group("Оновлення цін")
        self.interval = QComboBox()
        for minutes in (10, 30, 60):
            self.interval.addItem(f"кожні {minutes} хв", minutes)
        index = self.interval.findData(db.update_interval_seconds() // 60)
        self.interval.setCurrentIndex(index if index >= 0 else 0)
        self.interval.currentIndexChanged.connect(self.save_interval)
        f.addRow("Автооновлення:", self.interval)
        self.tray = QCheckBox("Працювати у фоні: при закритті вікна ховатися біля годинника")
        self.tray.setChecked(setting_on(KEY_TRAY))
        self.tray.toggled.connect(lambda on: db.set_setting(KEY_TRAY, "1" if on else "0"))
        f.addRow(self.tray)
        f.addRow(hint("У фоні програма далі оновлює ціни і надсилає сповіщення. Відкрити її — "
                      "подвійний клік по значку біля годинника, повністю закрити — правий клік → "
                      "«Вийти». Кнопка «Оновити зараз» працює не частіше ніж раз на 10 хв "
                      "(ліміт маркетів)."))

        # ---- 2. Валюта
        box_money, f = group("Валюта")
        self.currency = QComboBox()
        self.currency.addItem("Долари (USD, $)", "USD")
        self.currency.addItem("Гривні (UAH, ₴) за курсом НБУ", "UAH")
        self.currency.setCurrentIndex(self.currency.findData(currency.code()))
        self.currency.currentIndexChanged.connect(self.save_currency)
        f.addRow("Показувати ціни в:", self.currency)
        self.rate_label = QLabel()
        rate_button = QPushButton("Оновити курс")
        rate_button.clicked.connect(self.refresh_rate)
        row = QHBoxLayout()
        row.addWidget(self.rate_label, 1)
        row.addWidget(rate_button)
        f.addRow("Курс НБУ:", row)
        f.addRow(hint("Маркети рахують у доларах, тому в базі ціни зберігаються в доларах, "
                      "а в гривні переводяться лише для показу. Ціну купівлі можна вписувати "
                      "у вибраній валюті — програма сама переведе."))

        # ---- 3. Steam
        box_steam, f = group("Steam")
        self.steam_id = QLineEdit(db.get_setting(KEY_STEAM_ID, ""))
        self.steam_id.setPlaceholderText("Трейд-посилання, посилання на профіль або SteamID64")
        self.steam_id.editingFinished.connect(
            lambda: db.set_setting(KEY_STEAM_ID, self.steam_id.text().strip()))
        f.addRow("Мій Steam:", self.steam_id)
        self.login_state = QLabel()
        self.logout_button = QPushButton("Вийти зі Steam")
        self.logout_button.clicked.connect(self.steam_logout)
        row = QHBoxLayout()
        row.addWidget(self.login_state, 1)
        row.addWidget(self.logout_button)
        f.addRow("Вхід у Steam:", row)
        f.addRow(hint("Увійти можна на вкладці «Мої скіни». Вхід лише для читання інвентаря, "
                      "зберігається зашифрованим тільки на цьому ПК."))
        self.track_min = QDoubleSpinBox()
        self.track_min.setRange(0, 1000)
        self.track_min.setDecimals(2)
        self.track_min.editingFinished.connect(self.save_track_min)
        f.addRow("Дешеві скіни (сірі внизу) — до:", self.track_min)
        f.addRow(hint("Скіни, дешевші за цю суму або без ціни (наліпки, графіті за копійки), "
                      "показуються сірими в самому низу «Моїх скінів» і не впливають на зміни, "
                      "прибуток і сповіщення."))

        # ---- 4. Фільтри «Топ рухів»
        box_filters, f = group("Фільтри «Топ рухів»")
        self.min_price = QDoubleSpinBox()
        self.min_price.setRange(0, 1_000_000)
        self.min_price.setDecimals(2)
        self.min_volume = QSpinBox()
        self.min_volume.setRange(0, 100_000)
        self.limit = QComboBox()
        for n in (10, 20, 50, 100):
            self.limit.addItem(str(n), n)
        f.addRow("Мінімальна ціна:", self.min_price)
        f.addRow("Мінімум продажів / пропозицій:", self.min_volume)
        f.addRow("Скільки показувати в кожному списку:", self.limit)
        f.addRow(hint("Щоб рідкісні дешеві предмети не давали фейкових стрибків на +300%."))
        self.min_price.editingFinished.connect(self.save_filters)
        self.min_volume.editingFinished.connect(self.save_filters)
        self.limit.currentIndexChanged.connect(self.save_filters)

        # ---- 5. Сповіщення
        box_notify, f = group("Сповіщення Windows")
        self.notify = QCheckBox("Сповіщати, коли ціна мого скіна змінилась")
        self.notify.setChecked(setting_on(KEY_NOTIFY))
        self.notify.toggled.connect(lambda on: db.set_setting(KEY_NOTIFY, "1" if on else "0"))
        f.addRow(self.notify)
        self.notify_pct = QDoubleSpinBox()
        self.notify_pct.setRange(1, 100)
        self.notify_pct.setDecimals(1)
        self.notify_pct.setSuffix(" %")
        self.notify_pct.setValue(float(db.get_setting(KEY_NOTIFY_PCT, DEFAULT_NOTIFY_PCT)))
        self.notify_pct.editingFinished.connect(self.save_notify_pct)
        f.addRow("На скільки має змінитись ціна:", self.notify_pct)
        test_button = QPushButton("Показати пробне сповіщення")
        test_button.clicked.connect(self.test_notification.emit)
        row = QHBoxLayout()
        row.addWidget(test_button)
        row.addStretch()
        f.addRow(row)
        f.addRow(hint("Перевіряються ціни маркету, вибраного вгорі праворуч. Порівняння йде з ціною "
                      "на момент попереднього сповіщення (або першої перевірки), тож про ту саму "
                      "зміну програма не нагадує двічі."))

        # ---- 6. Історія GitHub
        box_history, f = group("Історія цін 24/7 (GitHub)")
        self.repo = QLineEdit(history_sync.get_repo())
        self.repo.setPlaceholderText(history_sync.DEFAULT_REPO)
        self.repo.editingFinished.connect(self.save_repo)
        f.addRow("Репозиторій:", self.repo)
        f.addRow(hint(f"Звідси програма підтягує ціни 11 маркетів, які збираються щогодини. "
                      f"За замовчуванням: {history_sync.DEFAULT_REPO}. Порожнє поле — вимкнути."))

        # ---- 7. Дані
        box_data, f = group("Дані програми")
        self.data_label = QLabel()
        open_button = QPushButton("Відкрити папку з даними")
        open_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(db.DATA_DIR)))
        row = QHBoxLayout()
        row.addWidget(self.data_label, 1)
        row.addWidget(open_button)
        f.addRow("База:", row)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSizeConstraint(QVBoxLayout.SetMinimumSize)   # не стискати текст підказок
        box_theme, f = group("Вигляд")
        from ui import theme
        self.palette_combo = QComboBox()
        for key, pal in theme.PALETTES.items():
            self.palette_combo.addItem(pal["title"], key)
        self.palette_combo.setCurrentIndex(max(self.palette_combo.findData(theme.PALETTE_NAME), 0))
        self.palette_combo.currentIndexChanged.connect(
            lambda: db.set_setting(theme.PALETTE_KEY, self.palette_combo.currentData()))
        f.addRow("Кольорова тема:", self.palette_combo)
        from ui import background
        self.background_combo = QComboBox()
        for key, title in background.BACKGROUNDS.items():
            self.background_combo.addItem(title, key)
        self.background_combo.setCurrentIndex(max(self.background_combo.findData(background.chosen_background()), 0))
        self.background_combo.currentIndexChanged.connect(
            lambda: db.set_setting(background.BACKGROUND_KEY, self.background_combo.currentData()))
        f.addRow("Задній фон:", self.background_combo)
        from ui import snow
        self.snow_combo = QComboBox()
        for key, title in snow.SNOW_MODES.items():
            self.snow_combo.addItem(title, key)
        self.snow_combo.setCurrentIndex(max(self.snow_combo.findData(snow.snow_mode()), 0))
        self.snow_combo.currentIndexChanged.connect(
            lambda: db.set_setting(snow.SNOW_KEY, self.snow_combo.currentData()))
        f.addRow("Сніг:", self.snow_combo)
        f.addRow(hint("Тема, фон і сніг застосуються після перезапуску програми."))

        for box in (box_theme, box_update, box_money, box_steam, box_filters, box_notify, box_history, box_data):
            box.setMaximumWidth(900)
            layout.addWidget(box)
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self.reload()

    # ------------------------------------------------------------ показ

    def reload(self):
        """Перечитати значення, які могли змінитись деінде (фільтри, вхід, курс)."""
        rate_ts = currency.rate_time()
        if currency.has_real_rate() and rate_ts:
            from datetime import datetime
            when = datetime.fromtimestamp(rate_ts).strftime("%d.%m.%Y %H:%M")
            self.rate_label.setText(f"{currency.rate():.4f} грн за $1  (отримано {when})")
        else:
            self.rate_label.setText("ще не отримано — натисніть «Оновити курс»")

        self.track_min.blockSignals(True)
        self.track_min.setPrefix(currency.symbol())
        self.track_min.setValue(currency.to_display(db.track_min_price()))
        self.track_min.blockSignals(False)
        for widget in (self.min_price, self.min_volume, self.limit):
            widget.blockSignals(True)
        self.min_price.setPrefix(currency.symbol())
        self.min_price.setValue(currency.to_display(float(db.get_setting(KEY_MIN_PRICE, 1.0))))
        self.min_volume.setValue(int(db.get_setting(KEY_MIN_VOLUME, 5)))
        index = self.limit.findData(int(db.get_setting(KEY_LIMIT, 20)))
        self.limit.setCurrentIndex(index if index >= 0 else 1)
        for widget in (self.min_price, self.min_volume, self.limit):
            widget.blockSignals(False)

        steamid = steam_session.current_steamid()
        if steamid:
            self.login_state.setText(f"<span style='color:{GREEN}'>увійшли</span> (SteamID64: {steamid})")
        else:
            self.login_state.setText("не ввійшли — видно лише публічні предмети")
        self.logout_button.setEnabled(bool(steamid))
        self.steam_id.setText(db.get_setting(KEY_STEAM_ID, ""))

        size = os.path.getsize(db.DB_PATH) / 1024 / 1024 if os.path.exists(db.DB_PATH) else 0
        self.data_label.setText(f"{db.DB_PATH}  ({size:.1f} МБ)")

    def showEvent(self, event):
        self.reload()
        super().showEvent(event)

    # ------------------------------------------------------------ збереження

    def save_interval(self):
        db.set_setting(db.UPDATE_INTERVAL_KEY, self.interval.currentData())

    def save_currency(self):
        db.set_setting(currency.CURRENCY_KEY, self.currency.currentData())
        currency.reset_cache()
        if self.currency.currentData() == "UAH" and not currency.has_real_rate():
            self.refresh_rate()
        self.reload()
        self.changed.emit()

    def refresh_rate(self):
        if self.rate_worker and self.rate_worker.isRunning():
            return
        self.rate_label.setText("отримую курс з НБУ…")
        self.rate_worker = RateWorker()
        self.rate_worker.done.connect(self.on_rate)
        self.rate_worker.start()

    def on_rate(self, text, ok):
        if ok:
            self.reload()
            if currency.code() == "UAH":
                self.changed.emit()
        else:
            self.rate_label.setText(f"<span style='color:{RED}'>{text}</span>")

    def save_filters(self):
        db.set_setting(KEY_MIN_PRICE, currency.from_display(self.min_price.value()))
        db.set_setting(KEY_MIN_VOLUME, self.min_volume.value())
        db.set_setting(KEY_LIMIT, self.limit.currentData())
        self.changed.emit()

    def save_track_min(self):
        db.set_setting(db.TRACK_MIN_PRICE_KEY, currency.from_display(self.track_min.value()))
        self.changed.emit()

    def save_notify_pct(self):
        old = float(db.get_setting(KEY_NOTIFY_PCT, DEFAULT_NOTIFY_PCT))
        if abs(old - self.notify_pct.value()) > 1e-9:
            db.set_setting(KEY_NOTIFY_PCT, self.notify_pct.value())
            db.reset_price_alerts()   # новий поріг — рахуємо від поточних цін

    def save_repo(self):
        text = self.repo.text().strip().strip("/")
        if text.startswith("https://github.com/"):
            text = text[len("https://github.com/"):]
        if text and text.count("/") != 1:
            QMessageBox.warning(self, "Репозиторій", "Вкажіть у вигляді імʼя/репозиторій, наприклад "
                                                     f"{history_sync.DEFAULT_REPO}")
            self.repo.setText(history_sync.get_repo())
            return
        db.set_setting(history_sync.REPO_KEY, text or " ")
        self.repo.setText(text)

    def steam_logout(self):
        answer = QMessageBox.question(self, "Вийти зі Steam", "Видалити збережений вхід у Steam з цього ПК?")
        if answer == QMessageBox.Yes:
            steam_session.logout()
            self.reload()
            self.changed.emit()
