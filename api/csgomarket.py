"""Ціни Market.CSGO (market.csgo.com) — без ключа API.

Публічний файл https://market.csgo.com/api/v2/prices/USD.json містить для кожного предмета
мінімальну ціну продажу (price, у доларах) і кількість пропозицій (volume).
Історії продажів у ньому немає, тому зміни ціни програма рахує з власних знімків.
"""
import time

import requests

import db
from api.skinport import detect_category

PRICES_URL = "https://market.csgo.com/api/v2/prices/USD.json"
HEADERS = {"User-Agent": "CS2-Skin-Tracker/1.0", "Accept-Encoding": "gzip, br"}
TIMEOUT = 60
MIN_UPDATE_INTERVAL = 10 * 60
LAST_UPDATE_KEY = "csgomarket_last_update"


class CsgoMarketError(Exception):
    """Помилка з зрозумілим текстом українською."""


def fetch_prices():
    """Поточні ціни всіх предметів Market.CSGO: список словників для бази."""
    try:
        response = requests.get(PRICES_URL, headers=HEADERS, timeout=TIMEOUT)
    except requests.exceptions.ConnectionError:
        raise CsgoMarketError("Немає з'єднання з Market.CSGO. Перевірте інтернет.") from None
    except requests.exceptions.Timeout:
        raise CsgoMarketError("Market.CSGO не відповів вчасно (тайм-аут).") from None
    except requests.exceptions.RequestException as error:
        raise CsgoMarketError(f"Помилка мережі під час запиту до Market.CSGO: {error}") from None

    if response.status_code == 429:
        raise CsgoMarketError("Market.CSGO обмежив запити (429). Зачекайте кілька хвилин.")
    if response.status_code != 200:
        raise CsgoMarketError(f"Market.CSGO повернув помилку {response.status_code}.")
    try:
        data = response.json()
    except ValueError:
        raise CsgoMarketError("Market.CSGO повернув пошкоджені дані.") from None
    if not data.get("success") or not isinstance(data.get("items"), list):
        raise CsgoMarketError("Market.CSGO повернув неочікувані дані.")

    rows = []
    for item in data["items"]:
        name = item.get("market_hash_name")
        try:
            price = float(item.get("price"))
        except (TypeError, ValueError):
            continue
        if not name or price <= 0:
            continue
        try:
            offers = int(item.get("volume") or 0)
        except (TypeError, ValueError):
            offers = 0
        rows.append({"market_hash_name": name, "price": price, "offers": offers,
                     "category": detect_category(name), "item_page": None})
    return rows


def seconds_until_next_update(minimum=False):
    """Як у skinport.py: minimum=True — лише ліміт 10 хв, інакше інтервал з налаштувань."""
    last = db.get_setting(LAST_UPDATE_KEY)
    if not last:
        return 0
    interval = MIN_UPDATE_INTERVAL if minimum else db.update_interval_seconds()
    return max(0, int(interval - (time.time() - float(last))))


def update_prices(force=False, log=print, manual=False):
    """Завантажити ціни Market.CSGO і зберегти в базу (не частіше ніж раз на 10 хв)."""
    wait = seconds_until_next_update(minimum=manual)
    if wait > 0 and not force:
        return {"updated": False, "count": 0, "wait": wait}
    log("Завантажую ціни Market.CSGO…")
    rows = fetch_prices()
    now = time.time()
    count = db.save_csgo_data(rows, now)
    db.set_setting(LAST_UPDATE_KEY, now)
    db.save_portfolio_snapshot(now, "csgomarket")
    log(f"  Market.CSGO: збережено предметів: {count}")
    return {"updated": True, "count": count, "wait": MIN_UPDATE_INTERVAL}
