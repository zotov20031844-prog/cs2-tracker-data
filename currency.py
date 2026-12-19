"""Валюта відображення: долари або гривні за курсом НБУ.

Усі ціни в базі зберігаються в доларах (так їх дають маркети).
Ці функції лише переводять їх у вибрану валюту для показу і назад — для введення.
"""
import time

import db

CURRENCY_KEY = "currency"          # "USD" або "UAH"
RATE_KEY = "usd_uah_rate"
RATE_TS_KEY = "usd_uah_rate_ts"
RATE_REFRESH = 6 * 3600            # курс НБУ змінюється раз на день — перевіряти раз на 6 год
FALLBACK_RATE = 41.5               # лише якщо курс ще жодного разу не вдалося отримати

_cache = {"currency": None, "rate": None}


def reset_cache():
    _cache["currency"] = None
    _cache["rate"] = None


def code():
    if _cache["currency"] is None:
        value = db.get_setting(CURRENCY_KEY, "USD")
        _cache["currency"] = value if value in ("USD", "UAH") else "USD"
    return _cache["currency"]


def symbol():
    return "₴" if code() == "UAH" else "$"


def rate():
    """Скільки гривень за 1 долар (останній збережений курс НБУ)."""
    if _cache["rate"] is None:
        saved = db.get_setting(RATE_KEY)
        _cache["rate"] = float(saved) if saved else FALLBACK_RATE
    return _cache["rate"]


def has_real_rate():
    return db.get_setting(RATE_KEY) is not None


def rate_time():
    ts = db.get_setting(RATE_TS_KEY)
    return float(ts) if ts else None


def to_display(usd):
    """Долари з бази -> число у вибраній валюті."""
    if usd is None:
        return None
    return usd * rate() if code() == "UAH" else usd


def from_display(value):
    """Число, введене у вибраній валюті -> долари для бази."""
    if value is None:
        return None
    return value / rate() if code() == "UAH" else value


def money(usd, sign=False):
    """Гарний запис ціни у вибраній валюті: $1,234.56 або 51 234,56 ₴."""
    if usd is None:
        return "—"
    value = to_display(usd)
    plus = "+" if sign and value > 0 else ""
    minus = "−" if value < 0 else ""
    if code() == "UAH":
        text = f"{abs(value):,.2f}".replace(",", " ").replace(".", ",")
        return f"{plus}{minus}{text} ₴"
    return f"{plus}{minus}${abs(value):,.2f}"


def refresh_rate(force=False, log=print):
    """Оновити курс з НБУ (у фоновому потоці). Повертає курс або None."""
    from api import nbu
    last = rate_time()
    if not force and last and time.time() - last < RATE_REFRESH:
        return rate()
    log("Оновлюю курс долара НБУ…")
    value = nbu.fetch_usd_rate()
    db.set_setting(RATE_KEY, value)
    db.set_setting(RATE_TS_KEY, time.time())
    _cache["rate"] = value
    return value
