"""Передача списку «Моїх скінів» на ваш сайт cs2tracker.pages.dev.

Навіщо: Steam показує сайтам не всі предмети (захист обміну тощо), а програма, де ви увійшли
в Steam, бачить усі. Тому вона надсилає сайту повний список.

Що надсилається: назви предметів, кількість, наліпки на них і ваш SteamID64.
Що НЕ надсилається: вхід у Steam (cookie), пароль, ціни купівлі, ваші угоди.

Підключення: програма створює випадковий ключ і відкриває сайт із його відбитком (sha256).
Ви підтверджуєте на сайті — і ключ починає діяти. Ним можна лише надіслати список:
прочитати щось із сайту або зробити щось у Steam з ним неможливо.
"""
import hashlib
import json
import secrets
import time

import requests

import db

SITE = "https://cs2tracker.pages.dev"
KEY_SECRET = "site_sync_key"          # випадковий ключ цієї програми
KEY_STEAMID = "site_sync_steamid"     # до якого акаунта підключено (порожньо — ще не підтверджено)
KEY_DIGEST = "site_sync_digest"       # відбиток останнього надісланого списку
KEY_LAST_PUSH = "site_sync_last"
KEY_LAST_TRY = "site_sync_try"
CHECK_EVERY = 30 * 60                 # як часто самим оновлювати інвентар для сайту
RESEND_EVERY = 6 * 3600               # незмінений список надсилаємо рідше
TIMEOUT = 30


class SiteSyncError(Exception):
    """Помилка з зрозумілим текстом українською."""


class NotLinked(SiteSyncError):
    """Сайт не знає цього ключа: не підтверджено або відключено на сайті."""


def new_link():
    """Почати підключення: новий ключ. Повертає (адреса сторінки підтвердження, код для звірки)."""
    key = secrets.token_urlsafe(32)
    db.set_setting(KEY_SECRET, key)
    db.set_setting(KEY_STEAMID, "")
    db.set_setting(KEY_DIGEST, "")
    digest = hashlib.sha256(key.encode("ascii")).hexdigest()
    return f"{SITE}/#/connect/{digest}", digest[:6].upper()


def forget():
    for key in (KEY_SECRET, KEY_STEAMID, KEY_DIGEST, KEY_LAST_PUSH, KEY_LAST_TRY):
        db.set_setting(key, "")


def linked_steamid():
    """SteamID64, до якого підключено сайт, або None."""
    return (db.get_setting(KEY_STEAMID) or None) if db.get_setting(KEY_SECRET) else None


def last_push():
    return float(db.get_setting(KEY_LAST_PUSH) or 0)


def due():
    """Чи час самим оновити інвентар і передати його на сайт."""
    return bool(linked_steamid()) and time.time() - float(db.get_setting(KEY_LAST_TRY) or 0) >= CHECK_EVERY


def mark_try():
    db.set_setting(KEY_LAST_TRY, time.time())


def _request(method, path, data=None):
    key = db.get_setting(KEY_SECRET)
    if not key:
        raise NotLinked("Сайт не підключено.")
    try:
        response = requests.request(method, SITE + path, timeout=TIMEOUT, allow_redirects=False,
                                    headers={"Authorization": f"Bearer {key}",
                                             "Content-Type": "application/json",
                                             "User-Agent": "CS2-Skin-Tracker"},
                                    data=data)
    except requests.exceptions.RequestException:
        raise SiteSyncError("Немає з'єднання з сайтом — спробую пізніше.") from None
    if response.status_code == 401:
        raise NotLinked("Сайт відключено. Натисніть «Передавати на сайт», щоб підключити знову.")
    if response.status_code == 409:
        raise SiteSyncError("На сайті ви увійшли іншим акаунтом Steam, ніж у програмі.")
    if response.status_code != 200:
        raise SiteSyncError(f"Сайт повернув помилку {response.status_code} — спробую пізніше.")
    try:
        return response.json()
    except ValueError:
        raise SiteSyncError("Незрозуміла відповідь сайту — спробую пізніше.") from None


def check_link():
    """Чи підтверджено підключення на сайті. Повертає SteamID64 або None."""
    try:
        steamid = str(_request("GET", "/api/app-link").get("steamid") or "")
    except NotLinked:
        return None
    if steamid:
        db.set_setting(KEY_STEAMID, steamid)
    return steamid or None


def unlink():
    """Відключити: сайт забуває ключ і надісланий список."""
    try:
        _request("DELETE", "/api/app-link")
    except NotLinked:
        pass
    forget()


def push(steamid, inventory):
    """Надіслати повний список. Повертає True, якщо надіслано, False — якщо змін немає."""
    linked = linked_steamid()
    if not linked:
        return False
    if linked != str(steamid):
        raise SiteSyncError("На сайті ви увійшли іншим акаунтом Steam, ніж у програмі.")
    items = {e["market_hash_name"]: int(e["quantity"]) for e in inventory}
    stickers = {e["market_hash_name"]: e["stickers"] for e in inventory if e.get("stickers")}
    data = json.dumps({"steamid": str(steamid), "items": items, "stickers": stickers},
                      ensure_ascii=False, sort_keys=True).encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    if digest == db.get_setting(KEY_DIGEST) and time.time() - last_push() < RESEND_EVERY:
        return False
    try:
        _request("POST", "/api/app-inventory", data)
    except NotLinked:
        forget()
        raise
    db.set_setting(KEY_DIGEST, digest)
    db.set_setting(KEY_LAST_PUSH, time.time())
    return True
