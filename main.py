"""CS2 Skin Tracker — точка входу: головне вікно (меню ліворуч, сторінки праворуч).

Запуск:  .venv\\Scripts\\python main.py

Значок біля годинника (трей): програма може працювати у фоні, оновлювати ціни
і показувати сповіщення Windows, коли ціна вашого скіна змінилась на X%.
"""
import sys
from datetime import datetime

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton,
                               QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

try:  # вбудований браузер для входу в Steam — має імпортуватися до створення QApplication
    from PySide6 import QtWebEngineWidgets  # noqa: F401
except ImportError:
    QtWebEngineWidgets = None

import currency
import db
from api import csgomarket, history_sync, nbu, skinport
from ui.market_tab import MarketTab
from ui.movers_tab import MoversTab
from ui.my_items_tab import MyItemsTab
from ui.watch_tab import WatchTab
from ui.cases_tab import CasesTab
from ui.compare_tab import CompareTab
from ui.deals_tab import DealsTab
from ui.tools_tab import ToolsTab
from ui.hub import hub
from ui.background import Backdrop
from ui.settings_tab import (DEFAULT_NOTIFY_PCT, KEY_NOTIFY, KEY_NOTIFY_PCT, KEY_TRAY, SettingsTab,
                             setting_on)
from ui.app_icon import draw_icon, make_app_icon
from ui.theme import GREEN, MUTED, RED, apply_dark_theme

APP_TITLE = "CS2 Skin Tracker"
APP_VERSION = "1.2.0"
SELFTEST = "--selftest" in sys.argv      # перевірка зібраного .exe: відкритись і закритись
START_MINIMIZED = "--minimized" in sys.argv   # автозапуск з Windows: одразу біля годинника
PAGE_KEY = "last_page"   # яку сторінку показати при наступному запуску

# Маркет -> модуль, який його оновлює
UPDATERS = {"skinport": skinport, "csgomarket": csgomarket}
ERRORS = (skinport.SkinportError, csgomarket.CsgoMarketError)


def seconds_until_any_update(minimum=False):
    """Скільки чекати, поки хоч один маркет можна оновити (0 — можна зараз).

    minimum=True — лише ліміт 10 хв (кнопка «Оновити зараз»), інакше — інтервал з налаштувань.
    """
    return min(module.seconds_until_next_update(minimum) for module in UPDATERS.values())


class UpdateWorker(QThread):
    """Фоновий потік: оновлює ціни всіх маркетів, щоб вікно не зависало."""

    progress = Signal(str)
    finished_all = Signal(int, list)   # скільки маркетів оновлено, список помилок
    alerts = Signal(list)              # сповіщення про зміну цін моїх скінів
    watch_alerts = Signal(list)        # скіни з «Бажаного», що досягли цільової ціни

    def __init__(self, manual=False):
        super().__init__()
        self.manual = manual

    def run(self):
        updated = 0
        errors = []
        for market, module in UPDATERS.items():
            try:
                result = module.update_prices(force=False, log=self.progress.emit,
                                              manual=self.manual)
                if result.get("updated"):
                    updated += 1
            except ERRORS as error:
                errors.append(f"{db.MARKETS[market]}: {error}")
            except Exception as error:  # будь-яка інша несподівана помилка — не падаємо
                errors.append(f"{db.MARKETS[market]}: неочікувана помилка: {error}")
        # Історія, яку щогодини збирає GitHub (якщо репозиторій вказано)
        try:
            if history_sync.sync(log=self.progress.emit):
                updated += 1
        except history_sync.HistorySyncError as error:
            errors.append(f"Історія з GitHub: {error}")
        except Exception as error:
            errors.append(f"Історія з GitHub: неочікувана помилка: {error}")
        # Курс долара НБУ (раз на 6 год) — лише якщо вибрано гривні
        if currency.code() == "UAH":
            try:
                currency.refresh_rate(log=self.progress.emit)
            except nbu.NbuError as error:
                errors.append(f"Курс НБУ: {error}")
            except Exception as error:
                errors.append(f"Курс НБУ: неочікувана помилка: {error}")
        db.prune_snapshots()
        # Сповіщення: чи змінились ціни моїх скінів на X%
        if updated and setting_on(KEY_NOTIFY):
            try:
                threshold = float(db.get_setting(KEY_NOTIFY_PCT, DEFAULT_NOTIFY_PCT))
                found = db.check_price_alerts(db.current_market(), threshold)
                if found:
                    self.alerts.emit(found)
            except Exception as error:
                errors.append(f"Сповіщення: неочікувана помилка: {error}")
        if updated:
            try:
                found = db.check_watch_alerts()
                if found:
                    self.watch_alerts.emit(found)
            except Exception as error:
                errors.append(f"Бажане: неочікувана помилка: {error}")
        self.finished_all.emit(updated, errors)


class MainWindow(QMainWindow):
    PAGES = [("market", "Ринок", "Усі скіни та їхні ціни"),
             ("movers", "Топ рухів", "Що найбільше подорожчало й подешевшало"),
             ("my", "Мої скіни", "Ваш інвентар, вартість і прибуток"),
             ("watch", "Бажане", "Скіни, за якими стежите, і цільові ціни"),
             ("cases", "Кейси й наліпки", "Ціни кейсів, що в них може випасти, наліпки й брелоки"),
             ("compare", "Порівняння", "2–3 скіни поруч"),
             ("deals", "Угоди", "Що купили, що продали і скільки заробили"),
             ("tools", "Калькулятори", "Скільки отримаю після комісії · трейд-ап"),
             ("settings", "Налаштування", "Оновлення, валюта, Steam, сповіщення")]
    PAGES_VERSION = "2"          # у 1.1 сторінок було 4 — збережений номер сторінки там інший

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_TITLE} {APP_VERSION}")
        self.resize(1440, 900)
        self.worker = None
        self.manual_update = False
        self.really_quit = False
        self.tray_hint_shown = False
        self.setWindowIcon(make_app_icon())

        # ---- сторінки
        self.market_tab = MarketTab()
        self.movers_tab = MoversTab()
        self.my_items_tab = MyItemsTab()
        self.watch_tab = WatchTab()
        self.cases_tab = CasesTab()
        self.compare_tab = CompareTab()
        self.deals_tab = DealsTab()
        self.tools_tab = ToolsTab()
        self.settings_tab = SettingsTab()
        self.settings_tab.changed.connect(self.reload_tabs)
        self.settings_tab.test_notification.connect(self.show_test_notification)
        self.stack = QStackedWidget()
        for page in (self.market_tab, self.movers_tab, self.my_items_tab, self.watch_tab, self.cases_tab,
                     self.compare_tab, self.deals_tab, self.tools_tab, self.settings_tab):
            self.stack.addWidget(page)

        # ---- ліва панель з меню
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14, 18, 14, 14)
        side.setSpacing(4)

        brand = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(draw_icon(34))
        brand.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        app_name = QLabel("Skin Tracker")
        app_name.setObjectName("AppName")
        app_sub = QLabel(f"CS2 · {len(db.MARKETS)} маркетів")
        app_sub.setObjectName("AppSub")
        names.addWidget(app_name)
        names.addWidget(app_sub)
        brand.addLayout(names, 1)
        side.addLayout(brand)
        side.addSpacing(22)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        for index, (_, title, _) in enumerate(self.PAGES):
            button = QPushButton(title)
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setMinimumHeight(38)
            self.nav_group.addButton(button, index)
            side.addWidget(button)
        self.nav_group.idClicked.connect(self.show_page)
        side.addStretch(1)

        status_box = QFrame()
        status_box.setObjectName("StatusBox")
        status_layout = QVBoxLayout(status_box)
        status_layout.setContentsMargins(12, 10, 12, 10)
        status_layout.setSpacing(6)
        self.status_label = QLabel()
        self.status_label.setObjectName("StatusText")
        self.status_label.setWordWrap(True)
        self.last_update_label = QLabel()
        self.last_update_label.setObjectName("StatusText")
        self.last_update_label.setWordWrap(True)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)            # "біжуча" смужка без відсотків
        self.busy.setTextVisible(False)
        self.busy.setFixedHeight(4)
        self.busy.hide()
        status_layout.addWidget(self.status_label)
        status_layout.addWidget(self.busy)
        status_layout.addWidget(self.last_update_label)
        side.addWidget(status_box)

        # ---- верхня смуга: назва сторінки, маркет, кнопка оновлення
        self.page_title = QLabel()
        self.page_title.setObjectName("PageTitle")
        self.page_sub = QLabel()
        self.page_sub.setObjectName("PageSub")
        self.market_combo = QComboBox()
        for key, title in db.MARKETS.items():
            self.market_combo.addItem(title, key)
        self.market_combo.setCurrentIndex(self.market_combo.findData(db.current_market()))
        self.market_combo.setMinimumWidth(170)
        self.market_combo.setMinimumHeight(34)
        self.market_combo.setToolTip("З якого маркету брати ціни в усіх вкладках")
        self.market_combo.currentIndexChanged.connect(self.on_market_changed)
        self.refresh_button = QPushButton("Оновити ціни")
        self.refresh_button.setObjectName("Primary")
        self.refresh_button.setMinimumHeight(34)
        self.refresh_button.setCursor(Qt.PointingHandCursor)
        self.refresh_button.clicked.connect(lambda: self.start_update(manual=True))

        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(self.page_title)
        top.addWidget(self.page_sub, 0, Qt.AlignBottom)
        top.addStretch(1)
        market_label = QLabel("Маркет")
        market_label.setObjectName("PageSub")
        top.addWidget(market_label)
        top.addWidget(self.market_combo)
        top.addWidget(self.refresh_button)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(36, 26, 36, 24)
        content_layout.setSpacing(20)
        content_layout.addLayout(top)
        content_layout.addWidget(self.stack, 1)

        root = Backdrop()                  # задній фон (стиль — у «Налаштуваннях»)
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(sidebar)
        root_layout.addWidget(content, 1)
        self.setCentralWidget(root)
        from ui.snow import attach_snow
        self.snow = attach_snow(root)      # сніг і снігові шапки (вимикається в «Налаштуваннях»)

        saved = db.get_setting(PAGE_KEY, "2") or "2"
        start_page = int(saved.split(":")[1]) if saved.startswith(self.PAGES_VERSION + ":") else (
            8 if saved == "3" else int(saved) if saved.isdigit() and int(saved) < 3 else 2)
        hub.open_page.connect(lambda key: self.show_page(
            next(i for i, p in enumerate(self.PAGES) if p[0] == key)))
        self.show_page(start_page if 0 <= start_page < len(self.PAGES) else 2)

        # Кожні 15 секунд оновлюємо підпис і перевіряємо, чи не час автооновлення
        self.tick_timer = QTimer(self)
        self.tick_timer.setInterval(15_000)
        self.tick_timer.timeout.connect(self.on_tick)
        self.tick_timer.start()

        # ---- значок біля годинника (трей)
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(make_app_icon(), self)
            self.tray.setToolTip(APP_TITLE)
            menu = QMenu()
            open_action = QAction("Відкрити", self)
            open_action.triggered.connect(self.show_from_tray)
            refresh_action = QAction("Оновити зараз", self)
            refresh_action.triggered.connect(lambda: self.start_update(manual=True))
            quit_action = QAction("Вийти", self)
            quit_action.triggered.connect(self.quit_app)
            menu.addAction(open_action)
            menu.addAction(refresh_action)
            menu.addSeparator()
            menu.addAction(quit_action)
            self.tray_menu = menu
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(self.on_tray_activated)
            self.tray.messageClicked.connect(self.show_from_tray)
            self.tray.show()

        self.update_last_label()
        self.set_status("Готово.", MUTED)
        # Перше оновлення одразу після відкриття вікна (якщо з минулого пройшло 10+ хв)
        if not SELFTEST:
            QTimer.singleShot(500, lambda: self.start_update(manual=False))

    def show_page(self, index):
        self.stack.setCurrentIndex(index)
        self.nav_group.button(index).setChecked(True)
        _, title, sub = self.PAGES[index]
        self.page_title.setText(title)
        self.page_sub.setText(sub)
        db.set_setting(PAGE_KEY, f"{self.PAGES_VERSION}:{index}")

    # ------------------------------------------------------------ маркет

    def on_market_changed(self):
        db.set_setting(db.MARKET_KEY, self.market_combo.currentData())
        self.reload_tabs()
        self.update_last_label()

    def reload_tabs(self):
        self.market_tab.reload()
        self.movers_tab.reload()
        self.my_items_tab.reload()
        self.my_items_tab.update_login_button()
        self.watch_tab.reload()
        self.cases_tab.reload()
        self.compare_tab.reload()
        self.deals_tab.reload()
        self.tools_tab.reload()
        self.settings_tab.reload()

    # ------------------------------------------------------------ рядок стану

    def set_status(self, text, color=None):
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"color: {color};" if color else "")
        self.status_label.setToolTip(text)

    def update_last_label(self):
        market = db.current_market()
        module = UPDATERS.get(market)
        if module is None:   # маркет, ціни якого приходять з GitHub-збирача
            ts = db.get_market_prices_time(market)
            if not ts:
                self.last_update_label.setText(
                    f"{db.MARKETS[market]}: цін ще немає — підтягнуться з GitHub при оновленні")
            else:
                when = datetime.fromtimestamp(ts).strftime("%d.%m.%Y %H:%M")
                self.last_update_label.setText(f"{db.MARKETS[market]}: ціни з GitHub на {when}")
            return
        last = db.get_setting(module.LAST_UPDATE_KEY)
        if not last:
            self.last_update_label.setText(f"{db.MARKETS[market]}: ще не оновлювалось")
            return
        when = datetime.fromtimestamp(float(last)).strftime("%d.%m.%Y %H:%M")
        wait = module.seconds_until_next_update()
        text = f"{db.MARKETS[market]}: оновлено {when}"
        if wait > 0:
            text += f"\nнаступне через {(wait + 59) // 60} хв"
        self.last_update_label.setText(text)

    def on_tick(self):
        self.update_last_label()
        if seconds_until_any_update() == 0:
            self.start_update(manual=False)

    # ------------------------------------------------------------ оновлення

    def is_updating(self):
        return self.worker is not None and self.worker.isRunning()

    def start_update(self, manual):
        if self.is_updating():
            return
        wait = seconds_until_any_update(minimum=manual)
        if wait > 0:
            if manual:
                QMessageBox.information(
                    self, APP_TITLE,
                    "Дані оновлювались менше 10 хвилин тому.\n"
                    f"Наступне оновлення можливе через {wait // 60} хв {wait % 60} с.\n\n"
                    "Маркети дозволяють лише кілька запитів за 5 хвилин, тому частіше не варто.")
            return

        self.manual_update = manual
        self.busy.show()
        self.refresh_button.setEnabled(False)
        self.set_status("Оновлення цін…")

        self.worker = UpdateWorker(manual=manual)
        self.worker.alerts.connect(self.show_alerts)
        self.worker.watch_alerts.connect(self.show_watch_alerts)
        self.worker.progress.connect(lambda text: self.set_status(text.strip()))
        self.worker.finished_all.connect(self.on_update_done)
        self.worker.start()

    def on_update_done(self, updated, errors):
        self.busy.hide()
        self.refresh_button.setEnabled(True)
        self.update_last_label()
        if updated:
            self.reload_tabs()
        if errors:
            self.set_status("Помилка оновлення — " + errors[0].splitlines()[0], RED)
            if self.manual_update:
                QMessageBox.warning(self, APP_TITLE, "\n\n".join(errors))
        elif updated:
            self.set_status(f"Ціни оновлено ({datetime.now().strftime('%H:%M')}).", GREEN)

    # ------------------------------------------------------------ сповіщення і трей

    def notify(self, title, text):
        if self.tray is not None and QSystemTrayIcon.supportsMessages():
            self.tray.showMessage(title, text, QSystemTrayIcon.Information, 15_000)
        else:
            QMessageBox.information(self, title, text)

    def show_alerts(self, alerts):
        lines = []
        for name, old, new, pct in alerts[:5]:
            arrow = "▲" if pct > 0 else "▼"
            lines.append(f"{arrow} {name}: {currency.money(old)} → {currency.money(new)} ({pct:+.1f}%)")
        if len(alerts) > 5:
            lines.append(f"…і ще {len(alerts) - 5}")
        market = db.MARKETS[db.current_market()]
        self.notify(f"Ціни ваших скінів змінились ({market})", "\n".join(lines))

    def show_watch_alerts(self, rows):
        lines = []
        for r in rows[:5]:
            sign = "≤" if r["direction"] == "below" else "≥"
            lines.append(f"★ {r['market_hash_name']}: {currency.money(r['price'])} ({sign} {currency.money(r['target'])})")
        if len(rows) > 5:
            lines.append(f"…і ще {len(rows) - 5}")
        self.notify("Бажане: ціль досягнута", "\n".join(lines))
        self.watch_tab.reload()

    def show_test_notification(self):
        threshold = float(db.get_setting(KEY_NOTIFY_PCT, DEFAULT_NOTIFY_PCT))
        self.notify("CS2 Skin Tracker — пробне сповіщення",
                    f"Так виглядатиме сповіщення, коли ціна вашого скіна зміниться на {threshold:g}% "
                    "і більше.\n▲ AK-47 | Redline (Field-Tested): $24.00 → $25.50 (+6.3%)")

    def on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.DoubleClick, QSystemTrayIcon.Trigger):
            self.show_from_tray()

    def show_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_app(self):
        self.really_quit = True
        self.close()

    def closeEvent(self, event):
        # Працювати у фоні: ховаємося біля годинника замість закриття
        if not self.really_quit and self.tray is not None and setting_on(KEY_TRAY):
            event.ignore()
            self.hide()
            if not self.tray_hint_shown:
                self.tray_hint_shown = True
                self.notify(APP_TITLE, "Програма працює у фоні й далі стежить за цінами. "
                                       "Відкрити — подвійний клік по значку, вийти — правий клік → «Вийти». "
                                       "Вимкнути це можна в «Налаштуваннях».")
            return
        if self.is_updating():
            answer = QMessageBox.question(
                self, APP_TITLE, "Зараз триває оновлення цін. Закрити програму все одно?")
            if answer != QMessageBox.Yes:
                self.really_quit = False
                event.ignore()
                return
            self.worker.terminate()
            self.worker.wait(3000)
        self.my_items_tab.shutdown()
        if self.tray is not None:
            self.tray.hide()
        event.accept()
        QApplication.instance().quit()


def main():
    # Ctrl+C у терміналі закриває програму (навіть коли вона схована біля годинника)
    import signal
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    if sys.platform == "win32":
        # Щоб на панелі задач був наш значок, а не значок Python
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("dezo.CS2SkinTracker")
        except Exception:
            pass
    db.import_legacy_data()   # перший запуск .exe: забрати історію зі старої папки
    db.init_db()
    db.load_meta()       # опис скінів (рідкість, колекції) — один раз при запуску
    app = QApplication(sys.argv)
    app.setWindowIcon(make_app_icon())
    app.setApplicationName(APP_TITLE)
    app.setQuitOnLastWindowClosed(False)   # щоб програма жила у фоні біля годинника
    apply_dark_theme(app)
    window = MainWindow()
    if START_MINIMIZED and window.tray is not None and setting_on(KEY_TRAY):
        pass                 # автозапуск: тихо працюємо біля годинника, вікно не відкриваємо
    else:
        window.showMaximized()   # на весь екран — таблицям потрібне місце
    if SELFTEST:
        QTimer.singleShot(4000, window.quit_app)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
