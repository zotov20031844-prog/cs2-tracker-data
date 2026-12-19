"""Робота з API Skinport: поточні ціни та історія продажів CS2.

Документація: https://docs.skinport.com
Важливо:
  * заголовок "Accept-Encoding: br" обов'язковий, інакше сервер відповідає 406;
    щоб requests зміг розпакувати відповідь, має бути встановлена бібліотека brotli;
  * ліміт — 8 запитів на 5 хвилин (спільний для обох адрес), дані кешуються на 5 хвилин,
    тому оновлюємо не частіше ніж раз на 10 хвилин.
"""
import time

import requests

import db

BASE_URL = "https://api.skinport.com/v1"
APP_ID = 730  # CS2
HEADERS = {
    "Accept-Encoding": "br",
    "User-Agent": "CS2-Skin-Tracker/1.0",
}
TIMEOUT = 60                 # секунд на один запит (відповідь велика — кілька МБ)
MAX_RETRIES = 3              # скільки разів пробувати при помилці 429
DEFAULT_429_WAIT = 60        # пауза при 429, якщо сервер не сказав, скільки чекати
MAX_429_WAIT = 300
MIN_UPDATE_INTERVAL = 10 * 60  # не оновлювати частіше ніж раз на 10 хв

LAST_UPDATE_KEY = "skinport_last_update"


class SkinportError(Exception):
    """Помилка з зрозумілим текстом українською — його можна показати користувачу."""


# ---------------------------------------------------------------- запити

def _retry_after_seconds(response):
    value = response.headers.get("Retry-After", "")
    try:
        seconds = int(float(value))
    except ValueError:
        seconds = DEFAULT_429_WAIT
    return max(5, min(seconds, MAX_429_WAIT))


def _get(path, currency="USD", log=print):
    """GET-запит до Skinport з обробкою помилок і повтором при 429."""
    url = BASE_URL + path
    params = {"app_id": APP_ID, "currency": currency}

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
        except requests.exceptions.ConnectionError:
            raise SkinportError(
                "Немає з'єднання з інтернетом або сервер Skinport недоступний.\n"
                "Перевірте підключення до інтернету і спробуйте ще раз."
            ) from None
        except requests.exceptions.Timeout:
            raise SkinportError(
                "Skinport не відповів вчасно (тайм-аут). Спробуйте ще раз за кілька хвилин."
            ) from None
        except requests.exceptions.RequestException as error:
            raise SkinportError(f"Помилка мережі під час запиту до Skinport: {error}") from None

        status = response.status_code

        if status == 200:
            try:
                return response.json()
            except ValueError:
                if response.headers.get("Content-Encoding", "").lower() == "br":
                    raise SkinportError(
                        "Не вдалося розпакувати відповідь Skinport (стиснення brotli).\n"
                        "Встановіть бібліотеку командою:  pip install brotli"
                    ) from None
                raise SkinportError("Skinport повернув пошкоджені дані. Спробуйте пізніше.") from None

        if status == 406:
            raise SkinportError(
                "Skinport відхилив запит (помилка 406).\n"
                "Найчастіша причина — не встановлено бібліотеку brotli.\n"
                "Виконайте в терміналі:  pip install brotli"
            )

        if status == 429:
            if attempt < MAX_RETRIES:
                wait = _retry_after_seconds(response)
                log(f"  Skinport: забагато запитів (429). Чекаю {wait} с і пробую ще раз "
                    f"(спроба {attempt + 1} з {MAX_RETRIES})...")
                time.sleep(wait)
                continue
            raise SkinportError(
                "Перевищено ліміт запитів до Skinport (помилка 429).\n"
                "Зачекайте 5–10 хвилин і спробуйте знову."
            )

        if status >= 500:
            raise SkinportError(
                f"На сервері Skinport збій (помилка {status}). Спробуйте пізніше."
            )

        raise SkinportError(f"Skinport повернув помилку {status}. Спробуйте пізніше.")

    raise SkinportError("Не вдалося отримати дані від Skinport.")


def fetch_items(currency="USD", log=print):
    """Поточні ціни всіх предметів CS2 (список словників)."""
    data = _get("/items", currency, log)
    if not isinstance(data, list):
        raise SkinportError("Skinport повернув неочікуваний формат даних (/items).")
    return data


def fetch_sales_history(currency="USD", log=print):
    """Історія продажів: блоки last_24_hours / last_7_days / last_30_days / last_90_days."""
    data = _get("/sales/history", currency, log)
    if not isinstance(data, list):
        raise SkinportError("Skinport повернув неочікуваний формат даних (/sales/history).")
    return data


# ---------------------------------------------------------------- обробка даних

RIFLES = ("AK-47", "M4A4", "M4A1-S", "AWP", "FAMAS", "Galil AR", "AUG", "SG 553",
          "SSG 08", "SCAR-20", "G3SG1")
PISTOLS = ("Glock-18", "USP-S", "P2000", "P250", "Desert Eagle", "Five-SeveN", "Tec-9",
           "CZ75-Auto", "Dual Berettas", "R8 Revolver")
SMGS = ("MAC-10", "MP9", "MP7", "MP5-SD", "UMP-45", "P90", "PP-Bizon")
HEAVY = ("Nova", "XM1014", "Sawed-Off", "MAG-7", "M249", "Negev")


def _weapon_name(name):
    """Назва зброї з market_hash_name: 'StatTrak™ AK-47 | Redline (Field-Tested)' -> 'AK-47'."""
    weapon = name.split(" | ")[0]
    for prefix in ("StatTrak™ ", "Souvenir "):
        if weapon.startswith(prefix):
            weapon = weapon[len(prefix):]
    return weapon.strip()


def detect_category(name):
    """Визначити тип предмета за назвою (для фільтрів у вкладці "Ринок")."""
    if name.startswith("★"):
        if "Gloves" in name or "Hand Wraps" in name:
            return "Рукавиці"
        return "Ножі"
    if name.startswith("Sticker |"):
        return "Наліпки"
    if name.startswith(("Sealed Graffiti |", "Graffiti |")):
        return "Графіті"
    if name.startswith("Patch |"):
        return "Нашивки"
    if name.startswith("Music Kit |") or name.startswith("StatTrak™ Music Kit |"):
        return "Музичні набори"
    if " | " not in name and not name.endswith("Key") and ("Case" in name or "Capsule" in name or "Package" in name
                              or "Terminal" in name):
        return "Кейси"

    weapon = _weapon_name(name)
    if weapon in RIFLES:
        return "Гвинтівки"
    if weapon in PISTOLS:
        return "Пістолети"
    if weapon in SMGS:
        return "ПП"
    if weapon in HEAVY:
        return "Важка зброя"
    if " | " in name and "(" not in name:
        # Агенти мають вигляд "Ім'я | Фракція" і не мають якості в дужках
        return "Агенти"
    return "Інше"


def _num(value):
    """Перетворити значення на число (None, якщо його немає)."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int(value):
    number = _num(value)
    return int(number) if number is not None else None


def _block(history_item, key):
    block = history_item.get(key) or {}
    return _num(block.get("median")), _int(block.get("volume"))


def merge_market_data(items, history):
    """Об'єднати /items та /sales/history в один список рядків для бази."""
    history_by_name = {h.get("market_hash_name"): h for h in history if h.get("market_hash_name")}
    rows = []
    for item in items:
        name = item.get("market_hash_name")
        if not name:
            continue
        h = history_by_name.get(name, {})
        median_24h, volume_24h = _block(h, "last_24_hours")
        median_7d, volume_7d = _block(h, "last_7_days")
        median_30d, volume_30d = _block(h, "last_30_days")
        median_90d, volume_90d = _block(h, "last_90_days")
        extra = {}
        for period, key in (("24h", "last_24_hours"), ("7d", "last_7_days"),
                            ("30d", "last_30_days"), ("90d", "last_90_days")):
            block = h.get(key) or {}
            for kind in ("min", "max", "avg"):
                extra[f"{kind}_{period}"] = _num(block.get(kind))

        min_price = _num(item.get("min_price"))
        suggested = _num(item.get("suggested_price"))

        rows.append({
            "market_hash_name": name,
            "item_page": item.get("item_page") or h.get("item_page"),
            "category": detect_category(name),
            "min_price": min_price,
            "suggested_price": suggested,
            "median_price": _num(item.get("median_price")),
            "quantity": _int(item.get("quantity")) or 0,
            # Поточна ціна: найдешевша пропозиція на Skinport, а якщо її немає — рекомендована.
            "price": min_price if min_price is not None else suggested,
            "median_24h": median_24h,
            "median_7d": median_7d,
            "median_30d": median_30d,
            "median_90d": median_90d,
            "volume_24h": volume_24h or 0,
            "volume_7d": volume_7d or 0,
            "volume_30d": volume_30d or 0,
            "volume_90d": volume_90d or 0,
            **extra,
        })
    return rows


# ---------------------------------------------------------------- головна функція оновлення

def seconds_until_next_update(minimum=False):
    """Скільки секунд ще чекати до наступного оновлення (0 — можна).

    minimum=False — за інтервалом з налаштувань (10/30/60 хв, для автооновлення);
    minimum=True  — лише жорсткий ліміт 10 хв (для кнопки «Оновити зараз»).
    """
    last = db.get_setting(LAST_UPDATE_KEY)
    if not last:
        return 0
    interval = MIN_UPDATE_INTERVAL if minimum else db.update_interval_seconds()
    passed = time.time() - float(last)
    return max(0, int(interval - passed))


def update_prices(force=False, log=print, manual=False):
    """Завантажити ціни та історію продажів Skinport і зберегти в базу.

    Ціни завжди зберігаються в USD; у гривні переводимо вже в інтерфейсі за курсом НБУ.
    Повертає словник: {"updated": True/False, "count": кількість, "wait": секунд до наступного}.
    Кидає SkinportError з текстом українською, якщо щось пішло не так.
    """
    wait = seconds_until_next_update(minimum=manual)
    if wait > 0 and not force:
        log(f"Дані свіжі: оновлення Skinport ще не потрібне. "
            f"Наступне можна через {wait // 60} хв {wait % 60} с.")
        return {"updated": False, "count": 0, "wait": wait}

    log("Завантажую поточні ціни Skinport (/v1/items)...")
    items = fetch_items("USD", log)
    log(f"  Отримано предметів: {len(items)}")

    log("Завантажую історію продажів Skinport (/v1/sales/history)...")
    history = fetch_sales_history("USD", log)
    log(f"  Отримано записів історії: {len(history)}")

    log("Зберігаю в базу...")
    now = time.time()
    rows = merge_market_data(items, history)
    count = db.save_market_data(rows, now)
    db.set_setting(LAST_UPDATE_KEY, now)
    log(f"  Збережено предметів: {count}")
    db.save_portfolio_snapshot(now, "skinport")  # знімок вартості "Моїх скінів" для графіка
    return {"updated": True, "count": count, "wait": MIN_UPDATE_INTERVAL}
