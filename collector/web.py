"""Легкі файли для сайту CS2 Tracker (папка web/ у гілці data).

Сайт працює прямо в браузері, без сервера, тому йому потрібні невеликі готові файли:
  web/items.json.gz        — усі предмети: ціни на всіх маркетах, ордери, зміни 24г/7д/30д, міні-графік;
  web/hourly.json.gz       — погодинна «ринкова ціна» за 3 дні (службовий файл для змін за 24 год);
  web/hist/<00..ff>.json.gz — історія кожного предмета: по днях і погодинно за 3 дні
                             (256 частин, сайт завантажує лише одну потрібну).

«Ринкова ціна» (ref) = медіана найнижчих цін на кількох великих маркетах — так один дивний лот
на одному маркеті не робить фейкового стрибка.
"""
import gzip
import json
import os
import statistics

MARKETS = ["skinport", "csgomarket", "buff163", "csfloat", "c5game", "youpin",
           "csgoempire", "csmoney", "waxpeer", "lisskins", "lootfarm",
           "dmarket", "whitemarket", "cstrade"]
ORDER_MARKETS = ["csgomarket", "buff163", "csfloat", "c5game", "dmarket"]
REF_MARKETS = ["skinport", "csgomarket", "buff163", "csfloat", "c5game", "youpin"]
HIST_SERIES = ["ref", "skinport", "csgomarket", "csfloat"]
HOURLY_KEEP = 72          # годин у web/hourly.json.gz
HIST_MIN_PRICE = 0.03     # дешевші предмети в історію не пишемо
BACKFILL_MIN = 0.30       # у старих погодинних файлах збирача немає лотів < $0.10, тож дешеві предмети звідти не беремо
SHARDS = 256


def shard_of(name):
    """FNV-1a (32 біти) від UTF-8 назви → номер частини 0..255. Так само рахує сайт."""
    h = 0x811C9DC5
    for b in name.encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h % SHARDS


def read_gz(path, default=None):
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_gz(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def r2(v):
    return None if v is None else round(v, 2)


def snapshot(out, kind, market, key):
    """{назва: (ціна, ордер)} з одного файлу збирача."""
    data = read_gz(os.path.join(out, kind, market, f"{key}.json.gz"))
    if not data:
        return {}
    fields = data.get("fields") or ["price"]
    io = fields.index("buy_order") if "buy_order" in fields else None
    result = {}
    for name, row in data.get("items", {}).items():
        price = row[0] if row and row[0] else None
        order = row[io] if io is not None and len(row) > io and row[io] else None
        result[name] = (price, order)
    return result


def ref_prices(snaps):
    """Ринкова ціна кожного предмета з кількох маркетів."""
    values = {}
    for market in REF_MARKETS:
        for name, (price, _o) in snaps.get(market, {}).items():
            if price:
                values.setdefault(name, []).append(price)
    return {n: statistics.median(v) for n, v in values.items()}


def files(out, kind, market):
    folder = os.path.join(out, kind, market)
    if not os.path.isdir(folder):
        return []
    return sorted(f[:-len(".json.gz")] for f in os.listdir(folder) if f.endswith(".json.gz"))


def pct(now, old):
    if not now or not old:
        return None
    return round((now / old - 1) * 100, 2)


# ------------------------------------------------------------------ погодинні ціни

def update_hourly(out, latest_refs, latest_snaps, ts):
    """Додати поточну годину; при першому запуску заповнити з hourly/-файлів збирача."""
    path = os.path.join(out, "web", "hourly.json.gz")
    data = read_gz(path)
    if not data:
        data = {"hours": [], "ref": {}, "skinport": {}, "csgomarket": {}}
        keys = files(out, "hourly", "skinport")[-HOURLY_KEEP:-1]
        for key in keys:
            snaps = {m: snapshot(out, "hourly", m, key) for m in REF_MARKETS}
            refs = {n: v for n, v in ref_prices(snaps).items() if v >= BACKFILL_MIN}
            _append_hour(data, refs, snaps, _hour_ts(key))
    hour = ts - ts % 3600
    if data["hours"] and data["hours"][-1] == hour:
        _drop_last(data)
    _append_hour(data, latest_refs, latest_snaps, hour)
    while len(data["hours"]) > HOURLY_KEEP:
        _drop_first(data)
    write_gz(path, data)
    return data


def _hour_ts(key):
    from datetime import datetime, timezone
    return int(datetime.strptime(key, "%Y-%m-%dT%H").replace(tzinfo=timezone.utc).timestamp())


def _append_hour(data, refs, snaps, hour):
    n = len(data["hours"])
    data["hours"].append(hour)
    series = {"ref": refs,
              "skinport": {k: v[0] for k, v in snaps.get("skinport", {}).items()},
              "csgomarket": {k: v[0] for k, v in snaps.get("csgomarket", {}).items()}}
    for key, values in series.items():
        store = data[key]
        for name, value in values.items():
            if value is None or value < HIST_MIN_PRICE:
                continue
            arr = store.setdefault(name, [])
            arr.extend([None] * (n - len(arr)))
            arr.append(r2(value))
        for arr in store.values():
            arr.extend([None] * (n + 1 - len(arr)))


def _drop_last(data):
    data["hours"].pop()
    for key in ("ref", "skinport", "csgomarket"):
        for arr in data[key].values():
            if len(arr) > len(data["hours"]):
                arr.pop()


def _drop_first(data):
    data["hours"].pop(0)
    for key in ("ref", "skinport", "csgomarket"):
        store = data[key]
        for name in list(store):
            store[name].pop(0)
            if not any(v is not None for v in store[name]):
                del store[name]


# ------------------------------------------------------------------ історія по днях

def load_history(out):
    """Зібрати всі 256 частин у пам'ять: days + {назва: {серія: [...]}}."""
    days, items = None, {}
    for i in range(SHARDS):
        part = read_gz(os.path.join(out, "web", "hist", f"{i:02x}.json.gz"))
        if not part:
            return None, {}
        if days is None:
            days = part["days"]
        items.update(part["items"])
    return days, items


def update_history(out, day_key, refs, snaps):
    days, items = load_history(out)
    if days is None:
        # Перший запуск: заповнюємо з усіх daily/-файлів, що вже є
        days, items = [], {}
        for key in files(out, "daily", "skinport")[:-1]:
            day_snaps = {m: snapshot(out, "daily", m, key) for m in set(REF_MARKETS) | set(HIST_SERIES[1:])}
            _put_day(days, items, key, ref_prices(day_snaps), day_snaps)
    _put_day(days, items, day_key, refs, snaps)
    return days, items


def write_history(out, days, items, hourly):
    """Записати 256 частин: історія по днях + погодинні ціни за 3 дні."""
    parts = [({}, {}) for _ in range(SHARDS)]
    for name, series in items.items():
        parts[shard_of(name)][0][name] = series
    for key in ("ref", "skinport", "csgomarket"):
        for name, arr in hourly[key].items():
            parts[shard_of(name)][1].setdefault(name, {})[key] = arr
    for i, (part, hours_part) in enumerate(parts):
        write_gz(os.path.join(out, "web", "hist", f"{i:02x}.json.gz"),
                 {"days": days, "items": part, "hours": hourly["hours"], "hourly": hours_part})


def _put_day(days, items, day_key, refs, snaps):
    if days and days[-1] == day_key:
        idx = len(days) - 1
    else:
        days.append(day_key)
        idx = len(days) - 1
    values = {"ref": refs}
    for market in HIST_SERIES[1:]:
        values[market] = {k: v[0] for k, v in snaps.get(market, {}).items()}
    for series_name, vals in values.items():
        for name, value in vals.items():
            if value is None or (series_name == "ref" and value < HIST_MIN_PRICE):
                continue
            if name not in items:
                if refs.get(name, 0) < HIST_MIN_PRICE:
                    continue
                items[name] = {}
            arr = items[name].setdefault(series_name, [])
            arr.extend([None] * (idx + 1 - len(arr)))
            arr[idx] = r2(value)
    for series in items.values():
        for arr in series.values():
            arr.extend([None] * (idx + 1 - len(arr)))


# ------------------------------------------------------------------ головний файл

def spark(values, points):
    vals = [v for v in values if v is not None]
    if len(vals) < 3:
        return None
    if len(vals) > points:
        step = len(vals) / points
        vals = [vals[int(i * step)] for i in range(points - 1)] + [vals[-1]]
    return [r2(v) for v in vals]


def build(out, ts, skinport_stats):
    from datetime import datetime, timezone
    day_key = datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")
    preload_skinport_median(out, day_key)
    snaps = {m: snapshot(out, "daily", m, day_key) for m in MARKETS}
    refs = ref_prices(snaps)

    hourly = update_hourly(out, refs, snaps, ts)
    days, hist = update_history(out, day_key, refs, snaps)
    write_history(out, days, hist, hourly)

    hours = hourly["hours"]
    h_ref = hourly["ref"]
    i24 = None
    for i, h in enumerate(hours):
        if h <= hours[-1] - 23 * 3600:
            i24 = i

    names = set()
    for m in MARKETS:
        names.update(snaps[m])
    rows = []
    for name in sorted(names):
        prices = [r2(snaps[m].get(name, (None, None))[0]) for m in MARKETS]
        orders = [r2(snaps[m].get(name, (None, None))[1]) for m in ORDER_MARKETS]
        ref = refs.get(name)
        sp = (snaps["skinport"].get(name) or (None, None))
        stats = skinport_stats.get(name) or [None] * 6
        # зміна за 24 год — з погодинних цін
        hr = h_ref.get(name) or []
        ch24 = None
        if i24 is not None and len(hr) > i24:
            # медіана 3 годин зараз проти медіани 3 годин добу тому — одна дивна година не дає стрибка
            now_vals = [v for v in hr[-3:] if v is not None]
            old_vals = [v for v in hr[max(0, i24 - 1):i24 + 2] if v is not None]
            if now_vals and old_vals:
                ch24 = pct(statistics.median(now_vals), statistics.median(old_vals))
        # 7 і 30 днів — з власної історії, а поки її мало — з медіан продажів Skinport
        d_ref = (hist.get(name) or {}).get("ref") or []
        ch7 = pct(ref, d_ref[-8]) if len(d_ref) >= 8 else pct(stats[0] and sp_median(snaps, name), stats[0])
        ch30 = pct(ref, d_ref[-31]) if len(d_ref) >= 31 else pct(stats[2] and sp_median(snaps, name), stats[2])
        line = spark(d_ref[-30:], 30) if len([v for v in d_ref if v]) >= 8 else spark(hr, 24)
        rows.append([name, r2(ref), prices, orders, ch24, ch7, ch30, stats, line, _SP_VOL.get(name, 0)])
    payload = {"ts": ts, "markets": MARKETS, "order_markets": ORDER_MARKETS, "days": len(days),
               "fields": ["name", "ref", "prices", "orders", "ch24", "ch7", "ch30",
                          "skinport_stats(med7,vol7,med30,vol30,med90,vol90)", "spark", "skinport_sales_24h"],
               "rows": rows}
    write_gz(os.path.join(out, "web", "items.json.gz"), payload)
    print(f"сайт: {len(rows)} предметів, історія {len(days)} дн., {len(hist)} предметів в історії")


_SP_FIELDS = {}
_SP_VOL = {}


def sp_median(snaps, name):
    """Медіана продажів Skinport за 24 год (з поточного daily-файлу)."""
    return _SP_FIELDS.get(name)


def preload_skinport_median(out, day_key):
    data = read_gz(os.path.join(out, "daily", "skinport", f"{day_key}.json.gz")) or {}
    fields = data.get("fields") or []
    if "median_24h" in fields:
        i = fields.index("median_24h")
        for name, row in data.get("items", {}).items():
            if len(row) > i and row[i]:
                _SP_FIELDS[name] = row[i]
    if "volume_24h" in fields:
        i = fields.index("volume_24h")
        for name, row in data.get("items", {}).items():
            if len(row) > i and row[i]:
                _SP_VOL[name] = row[i]
