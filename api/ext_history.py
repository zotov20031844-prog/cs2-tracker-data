"""Довга історія продажів предмета з CSFloat і DMarket (безкоштовно, без ключів).

* CSFloat  — середня ціна продажу за кожен день, аж із 2020 року.
* DMarket  — середня ціна продажу: по днях за останній місяць і по тижнях за рік.

Запит робиться лише для одного предмета, коли ви відкриваєте його графік.
Результат зберігається в базі на 6 годин, щоб не смикати сайти зайвий раз.
"""
import statistics
from datetime import datetime

import requests

import db

CACHE_SECONDS = 6 * 3600
TIMEOUT = 30
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CS2-Skin-Tracker/1.0",
           "Accept": "application/json"}
CSFLOAT_URL = "https://csfloat.com/api/v1/history/{name}/graph"
DMARKET_URL = "https://api.dmarket.com/trade-aggregator/v1/avg-sales-graph"
SOURCES = {"csfloat": "CSFloat", "dmarket": "DMarket"}


class ExtHistoryError(Exception):
    """Помилка з зрозумілим текстом українською."""


def _get(url, params=None, site=""):
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
    except requests.exceptions.RequestException:
        raise ExtHistoryError(f"{site}: немає з'єднання — історію покажемо пізніше.") from None
    if response.status_code == 429:
        raise ExtHistoryError(f"{site}: забагато запитів, спробуйте відкрити графік за кілька хвилин.")
    if response.status_code in (400, 404):
        return None                       # для цього предмета історії немає
    if response.status_code != 200:
        raise ExtHistoryError(f"{site}: сайт повернув помилку {response.status_code}.")
    try:
        return response.json()
    except ValueError:
        raise ExtHistoryError(f"{site}: незрозуміла відповідь сайту.") from None


def _drop_outliers(points, window=3, limit=1.6):
    """Прибрати дні, коли середню ціну зіпсував один дорогий продаж (наліпки, рідкісний float)."""
    prices = [p[1] for p in points]
    result = []
    for i, point in enumerate(points):
        around = prices[max(0, i - window): i + window + 1]
        median = statistics.median(around)
        if median > 0 and (point[1] > median * limit or point[1] < median / limit):
            continue
        result.append(point)
    return result


def fetch_csfloat(name):
    """Список (unix-час, ціна $, продажів за день), від найстаршого до найновішого."""
    url = CSFLOAT_URL.format(name=requests.utils.quote(name, safe=""))
    data = _get(url, site="CSFloat") or []
    points = []
    for row in data if isinstance(data, list) else []:
        try:
            ts = int(datetime.fromisoformat(row["day"].replace("Z", "+00:00")).timestamp())
            points.append((ts, round(row["avg_price"] / 100.0, 2), int(row.get("count") or 0)))
        except (KeyError, TypeError, ValueError):
            continue
    points.sort()
    return _drop_outliers(points)


def _dmarket_period(name, period):
    data = _get(DMARKET_URL, {"gameId": "a8db", "title": name, "period": period}, site="DMarket")
    if not isinstance(data, dict):
        return []
    points = []
    for ts, price, count in zip(data.get("date") or [], data.get("avgPrice") or [],
                                data.get("totalSales") or []):
        try:
            if float(price) > 0:
                points.append((int(ts), round(float(price), 2), int(count)))
        except (TypeError, ValueError):
            continue
    return sorted(points)


def fetch_dmarket(name):
    """Тижневі точки за рік + денні за останній місяць."""
    year = _dmarket_period(name, "1Y")
    month = _dmarket_period(name, "1M")
    start = month[0][0] if month else None
    return [p for p in year if start is None or p[0] < start] + month


FETCHERS = {"csfloat": fetch_csfloat, "dmarket": fetch_dmarket}


def get_history(source, name, force=False):
    """Історія з кешу або з сайту. Повертає список (ts, ціна, продажів)."""
    if not force:
        cached = db.get_ext_history(source, name, CACHE_SECONDS)
        if cached is not None:
            return [tuple(p) for p in cached]
    points = FETCHERS[source](name)
    db.save_ext_history(source, name, points)
    return points
