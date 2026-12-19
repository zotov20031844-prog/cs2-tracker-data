"""Вікно входу в Steam — офіційна сторінка Steam усередині програми.

Захисти:
  * Окремий «приватний» профіль браузера: нічого не пишеться на диск, після закриття вікна
    усі cookie зникають. Ваш звичайний браузер не задіяний.
  * Можна переходити лише на сторінки Steam (steamcommunity.com, steampowered.com).
    Будь-яке посилання на інший сайт блокується — підробну сторінку входу відкрити неможливо.
  * Угорі завжди видно справжню адресу сторінки — перевірте, що там steamcommunity.com.
  * Пароль і Steam Guard ви вводите прямо в Steam; програма бере лише cookie сесії
    і одразу передає його в api/steam_session.py (шифрування DPAPI).
"""
from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import QCheckBox, QDialog, QLabel, QVBoxLayout

from api import steam_session
from ui.theme import GREEN, MUTED, RED

START_URL = "https://steamcommunity.com/login/home/?goto=my%2Finventory%2F%23730"
ALLOWED_HOSTS = ("steamcommunity.com", "steampowered.com")


def host_allowed(url):
    host = url.host().lower()
    return url.scheme() == "https" and any(host == h or host.endswith("." + h)
                                           for h in ALLOWED_HOSTS)


def webengine_available():
    try:
        import PySide6.QtWebEngineWidgets  # noqa: F401
        return True
    except ImportError:
        return False


class SteamLoginDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
        from PySide6.QtWebEngineWidgets import QWebEngineView

        class SteamOnlyPage(QWebEnginePage):
            """Сторінка, яка не відкриває нічого, крім Steam."""

            def __init__(self, profile, dialog):
                super().__init__(profile, dialog)
                self.dialog = dialog

            def acceptNavigationRequest(self, url, nav_type, is_main_frame):
                if is_main_frame and not host_allowed(url):
                    self.dialog.show_blocked(url)
                    return False
                return True

            def createWindow(self, _type):
                return None    # жодних спливаючих вікон

        self.steamid = None
        self.setWindowTitle("Вхід у Steam — лише для читання інвентаря")
        self.resize(900, 820)

        info = QLabel(
            "Увійдіть у Steam на його офіційній сторінці нижче. Пароль і код Steam Guard "
            "отримує лише Steam — програма їх не бачить і не зберігає.<br>"
            "Програма використовуватиме вхід <b>тільки для читання вашого інвентаря</b>: "
            "жодних обмінів, продажів чи змін в акаунті.")
        info.setWordWrap(True)
        info.setTextFormat(Qt.RichText)

        self.address = QLabel()
        self.address.setTextFormat(Qt.RichText)
        self.address.setStyleSheet("font-size: 10.5pt; padding: 6px;")

        self.remember = QCheckBox("Запам'ятати вхід на цьому ПК (зашифровано, працює лише у вашому "
                                  "обліковому записі Windows)")
        self.remember.setChecked(True)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color: {MUTED};")

        # Приватний профіль: без збереження на диск
        self.profile = QWebEngineProfile(self)
        self.profile.setHttpCacheType(QWebEngineProfile.MemoryHttpCache)
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.NoPersistentCookies)
        self.profile.cookieStore().cookieAdded.connect(self.on_cookie)

        self.view = QWebEngineView(self)
        self.view.setContextMenuPolicy(Qt.NoContextMenu)
        self.page = SteamOnlyPage(self.profile, self)
        self.view.setPage(self.page)
        self.view.urlChanged.connect(self.on_url_changed)

        layout = QVBoxLayout(self)
        layout.addWidget(info)
        layout.addWidget(self.address)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.remember)
        layout.addWidget(self.status)

        self.view.setUrl(QUrl(START_URL))

    def on_url_changed(self, url):
        safe = host_allowed(url)
        color = GREEN if safe else RED
        mark = "🔒 Офіційний сайт Steam" if safe else "⚠ НЕ Steam"
        self.address.setText(f"<b style='color:{color}'>{mark}</b> &nbsp; {url.host()}{url.path()}")

    def show_blocked(self, url):
        self.status.setText(f"Заблоковано перехід на {url.host()}: у цьому вікні можна "
                            "відкривати лише сторінки Steam.")
        self.status.setStyleSheet(f"color: {RED};")

    def on_cookie(self, cookie):
        name = bytes(cookie.name()).decode("utf-8", "ignore")
        if name != "steamLoginSecure":
            return
        domain = cookie.domain().lstrip(".").lower()
        if domain != "steamcommunity.com":
            return
        value = bytes(cookie.value()).decode("utf-8", "ignore")
        try:
            self.steamid = steam_session.save(value, remember=self.remember.isChecked())
        except steam_session.SessionError as error:
            self.status.setText(str(error))
            return
        self.finish()

    def finish(self):
        # Прибрати все з браузерного профілю, щоб cookie не лишився навіть у пам'яті вікна
        try:
            self.profile.cookieStore().cookieAdded.disconnect(self.on_cookie)
        except (RuntimeError, TypeError):
            pass
        self.profile.cookieStore().deleteAllCookies()
        self.view.stop()
        self.accept()

    def closeEvent(self, event):
        self.profile.cookieStore().deleteAllCookies()
        super().closeEvent(event)
