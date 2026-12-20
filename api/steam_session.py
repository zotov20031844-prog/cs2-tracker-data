"""Безпечне зберігання входу в Steam (лише для читання власного інвентаря).

Навіщо: Steam показує стороннім не всі предмети — ті, що мають «захист обміну»
(жовтий щит), бачить лише власник після входу. З входом програма бачить інвентар як ви.

Захисти:
  * Пароль і код Steam Guard програма не бачить і не зберігає: ви вводите їх
    на офіційній сторінці Steam (вікно ui/steam_login.py), а програма отримує лише cookie сесії.
  * Cookie зберігається ЗАШИФРОВАНИМ:
      - Windows: через DPAPI — розшифрувати файл можна лише у вашому обліковому записі Windows
        на цьому ПК. Скопійований на інший ПК — марний. Файл лежить окремо від бази
        (data/steam_session.bin), тож база без нього нічого не видає;
      - macOS: у «Зв'язці ключів» (Keychain) — вбудованому сховищі паролів системи.
  * Якщо ні те, ні інше недоступне — сесія живе лише в пам'яті до закриття програми.
  * Сесія використовується ЛИШЕ для GET-запитів до двох ваших сторінок на steamcommunity.com:
    інвентар і «Історія інвентаря» (щоб дізнатись, коли ви отримали предмет).
    Жодних обмінів, продажів, POST-запитів — функція authorized_get() інших адрес не пропускає.
  * Cookie ніколи не пишеться в лог, повідомлення про помилки чи базу.
  * «Вийти зі Steam» видаляє файл і очищає пам'ять. Додатково можна в Steam натиснути
    «Вийти на всіх пристроях» — тоді cookie перестане діяти навіть у разі крадіжки.
"""
import base64
import ctypes
import os
import re
import secrets
import subprocess
import sys
import time

import requests

import db

SESSION_FILE = os.path.join(db.DATA_DIR, "steam_session.bin")
ENTROPY = b"CS2-Skin-Tracker/steam-session/v1"   # додатковий «сіль» для DPAPI
INVENTORY_URL = re.compile(r"^https://steamcommunity\.com/inventory/(\d{17})/730/(2|16)$")
HISTORY_URL = re.compile(r"^https://steamcommunity\.com/profiles/(\d{17})/inventoryhistory/$")
# Steam переадресовує /profiles/<id>/ на /id/<ваш нік>/, якщо в профілі задано власну адресу
HISTORY_REDIRECT = re.compile(r"^https://steamcommunity\.com/id/[A-Za-z0-9_-]{2,64}/inventoryhistory/(\?.*)?$")
KEYCHAIN_SERVICE = "CS2 Skin Tracker"
KEYCHAIN_ACCOUNT = "steam-session"
TIMEOUT = 30

_memory = None   # {"steamid": "...", "cookie": "...", "saved_at": ...} — лише в оперативній пам'яті


class SessionError(Exception):
    """Помилка з зрозумілим текстом українською."""


# ---------------------------------------------------------------- Windows DPAPI через ctypes

class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi_available():
    return sys.platform == "win32"


def _keychain_available():
    return sys.platform == "darwin"


def _keychain(*args, input_text=None):
    """Команда macOS `security` для роботи зі «Зв'язкою ключів»."""
    return subprocess.run(["/usr/bin/security", *args], capture_output=True, text=True, timeout=20,
                          input=input_text)


def _blob(data):
    buffer = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer


def _dpapi(data, encrypt):
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    data_in, _keep1 = _blob(data)
    entropy, _keep2 = _blob(ENTROPY)
    data_out = _Blob()
    CRYPTPROTECT_UI_FORBIDDEN = 0x1
    func = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    if encrypt:
        ok = func(ctypes.byref(data_in), "CS2 Skin Tracker", ctypes.byref(entropy), None, None,
                  CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(data_out))
    else:
        ok = func(ctypes.byref(data_in), None, ctypes.byref(entropy), None, None,
                  CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(data_out))
    if not ok:
        raise SessionError("Не вдалося розшифрувати збережений вхід у Steam.")
    try:
        return ctypes.string_at(data_out.pbData, data_out.cbData)
    finally:
        kernel32.LocalFree(data_out.pbData)


# ---------------------------------------------------------------- збереження / завантаження

def steamid_from_cookie(cookie):
    """У cookie steamLoginSecure на початку стоїть SteamID64: 7656119...%7C%7C<токен>."""
    match = re.match(r"^(\d{17})(%7C%7C|\|\|)", cookie or "")
    return match.group(1) if match else None


def save(cookie, remember=True):
    """Запам'ятати вхід. remember=False — лише до закриття програми."""
    global _memory
    steamid = steamid_from_cookie(cookie)
    if not steamid:
        raise SessionError("Steam не видав правильний ключ входу. Спробуйте увійти ще раз.")
    _memory = {"steamid": steamid, "cookie": cookie, "saved_at": int(time.time())}
    _delete_file()
    if remember and _keychain_available():
        raw = f"{steamid}\n{cookie}\n{_memory['saved_at']}".encode("utf-8")
        _keychain("add-generic-password", "-U", "-s", KEYCHAIN_SERVICE, "-a", KEYCHAIN_ACCOUNT,
                  "-w", base64.b64encode(raw).decode("ascii"))
    elif remember and _dpapi_available():
        try:
            raw = f"{steamid}\n{cookie}\n{_memory['saved_at']}".encode("utf-8")
            encrypted = _dpapi(raw, encrypt=True)
            os.makedirs(db.DATA_DIR, exist_ok=True)
            with open(SESSION_FILE, "wb") as f:
                f.write(base64.b64encode(encrypted))
        except Exception:
            _delete_file()      # не вдалося зашифрувати — тримаємо вхід лише в пам'яті
    return steamid


def _load():
    global _memory
    if _memory is not None:
        return _memory
    if _keychain_available():
        try:
            result = _keychain("find-generic-password", "-s", KEYCHAIN_SERVICE,
                               "-a", KEYCHAIN_ACCOUNT, "-w")
            if result.returncode != 0:
                return None
            raw = base64.b64decode(result.stdout.strip()).decode("utf-8")
            steamid, cookie, saved_at = raw.split("\n")
            _memory = {"steamid": steamid, "cookie": cookie, "saved_at": int(saved_at)}
            return _memory
        except Exception:
            _delete_file()
            return None
    if not (os.path.exists(SESSION_FILE) and _dpapi_available()):
        return None
    try:
        with open(SESSION_FILE, "rb") as f:
            raw = _dpapi(base64.b64decode(f.read()), encrypt=False).decode("utf-8")
        steamid, cookie, saved_at = raw.split("\n")
        _memory = {"steamid": steamid, "cookie": cookie, "saved_at": int(saved_at)}
    except Exception:
        _delete_file()          # пошкоджений або чужий файл — просто прибираємо
        return None
    return _memory


def _delete_file():
    if _keychain_available():
        try:
            _keychain("delete-generic-password", "-s", KEYCHAIN_SERVICE, "-a", KEYCHAIN_ACCOUNT)
        except Exception:
            pass
    try:
        if os.path.exists(SESSION_FILE):
            with open(SESSION_FILE, "wb") as f:      # спершу затираємо вміст
                f.write(os.urandom(256))
            os.remove(SESSION_FILE)
    except OSError:
        pass


def logout():
    """Вийти: стерти ключ з пам'яті й диска."""
    global _memory
    _memory = None
    _delete_file()


def current_steamid():
    session = _load()
    return session["steamid"] if session else None


def is_logged_in():
    return current_steamid() is not None


# ---------------------------------------------------------------- єдині дозволені запити

_SESSION_ID = secrets.token_hex(12)   # випадковий ідентифікатор сторінки (Steam звіряє cookie і параметр)


def session_id():
    return _SESSION_ID


def _expired():
    logout()
    raise SessionError("Вхід у Steam застарів. Натисніть «Увійти через Steam» ще раз.")


def authorized_get(url, params=None, headers=None):
    """GET лише до власного інвентаря або власної історії інвентаря. Будь-що інше — відмова."""
    session = _load()
    if not session:
        raise SessionError("Ви не увійшли в Steam.")
    match = INVENTORY_URL.match(url) or HISTORY_URL.match(url)
    if not match or match.group(1) != session["steamid"]:
        raise SessionError("Програма дозволяє використовувати вхід лише для читання вашого інвентаря.")
    cookies = {"steamLoginSecure": session["cookie"], "sessionid": _SESSION_ID}
    response = requests.get(url, params=params, headers=headers, timeout=TIMEOUT,
                            cookies=cookies, allow_redirects=False)   # без переходів на інші адреси
    if response.status_code in (301, 302) and HISTORY_URL.match(url):
        location = response.headers.get("Location", "")
        if HISTORY_REDIRECT.match(location):     # /profiles/<id>/ -> /id/<нік>/ — та сама сторінка
            response = requests.get(location.split("?")[0], params=params, headers=headers,
                                    timeout=TIMEOUT, cookies=cookies, allow_redirects=False)
    if response.status_code in (301, 302, 401) or (
            response.status_code == 403 and "login" in response.headers.get("Location", "")):
        _expired()
    return response
