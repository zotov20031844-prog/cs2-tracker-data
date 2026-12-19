"""Збирач цін для CS2 Skin Tracker. Запускається щогодини в GitHub Actions.

Завантажує поточні ціни Skinport і Market.CSGO та зберігає їх у папку з даними (гілка `data`):
  hourly/<market>/<YYYY-MM-DDTHH>.json.gz  — погодинні знімки за останні HOURLY_KEEP_DAYS днів;
  daily/<market>/<YYYY-MM-DD>.json.gz      — знімок на кінець кожного дня (зберігається назавжди);
  index.json                               — список усіх файлів (його читає програма).

Формат файлу: {"ts": unix-час, "market": "...", "fields": [...], "items": {назва: [значення...]}}

Запуск:  python collect.py <папка-з-даними>
"""
import gzip
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

HOURLY_KEEP_DAYS = 3
HOURLY_MIN_PRICE = 0.10   # у погодинні файли не пишемо зовсім дешеві предмети
TIMEOUT = 90
UA = "CS2-Skin-Tracker-Collector/1.0 (+github actions)"


def num(value):
    try:
        return None if value is None else round(float(value), 3)
    except (TypeError, ValueError):
        return None


def get_json(url, headers, retries=3):
    for attempt in range(1, retries + 1):
        response = requests.get(url, headers=headers, timeout=TIMEOUT)
        if response.status_code == 429 and attempt < retries:
            wait = int(response.headers.get("Retry-After") or 60)
            print(f"429 від {url}, чекаю {wait} с")
            time.sleep(min(max(wait, 5), 300))
            continue
        response.raise_for_status()
        return response.json()
    raise RuntimeError(f"Не вдалося отримати {url}")


def collect_skinport():
    headers = {"Accept-Encoding": "br", "User-Agent": UA}
    params = "?app_id=730&currency=USD"
    items = get_json("https://api.skinport.com/v1/items" + params, headers)
    history = get_json("https://api.skinport.com/v1/sales/history" + params, headers)
    hist = {h.get("market_hash_name"): h for h in history}
    result = {}
    for it in items:
        name = it.get("market_hash_name")
        if not name:
            continue
        price = num(it.get("min_price"))
        if price is None:
            price = num(it.get("suggested_price"))
        h = hist.get(name) or {}
        d = h.get("last_24_hours") or {}
        result[name] = [price, num(d.get("median")), int(d.get("volume") or 0),
                        num(d.get("min")), num(d.get("max")), int(it.get("quantity") or 0)]
    return ["price", "median_24h", "volume_24h", "min_24h", "max_24h", "offers"], result


def collect_csgomarket():
    data = get_json("https://market.csgo.com/api/v2/prices/USD.json",
                    {"User-Agent": UA, "Accept-Encoding": "gzip"})
    result = {}
    for it in data.get("items") or []:
        name = it.get("market_hash_name")
        price = num(it.get("price"))
        if name and price:
            result[name] = [price, int(it.get("volume") or 0)]
    return ["price", "offers"], result


COLLECTORS = {"skinport": collect_skinport, "csgomarket": collect_csgomarket}


def write_gz(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "data"
    now = datetime.now(timezone.utc)
    ts = int(now.timestamp())
    hour_key = now.strftime("%Y-%m-%dT%H")
    day_key = now.strftime("%Y-%m-%d")
    ok = 0

    for market, collect in COLLECTORS.items():
        try:
            fields, items = collect()
        except Exception as error:  # один маркет упав — інший все одно збираємо
            print(f"[ПОМИЛКА] {market}: {error}")
            continue
        print(f"{market}: {len(items)} предметів")
        daily = {"ts": ts, "market": market, "fields": fields, "items": items}
        write_gz(os.path.join(out, "daily", market, f"{day_key}.json.gz"), daily)
        hourly_items = {n: v for n, v in items.items() if v[0] is not None and v[0] >= HOURLY_MIN_PRICE}
        write_gz(os.path.join(out, "hourly", market, f"{hour_key}.json.gz"),
                 dict(daily, items=hourly_items))
        ok += 1

    # Прибрати старі погодинні файли
    border = (now - timedelta(days=HOURLY_KEEP_DAYS)).strftime("%Y-%m-%dT%H")
    for market in COLLECTORS:
        folder = os.path.join(out, "hourly", market)
        if os.path.isdir(folder):
            for name in os.listdir(folder):
                if name[:13] < border:
                    os.remove(os.path.join(folder, name))

    # Оновити index.json
    index = {"updated": ts, "hourly": {}, "daily": {}}
    for kind in ("hourly", "daily"):
        for market in COLLECTORS:
            folder = os.path.join(out, kind, market)
            files = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
            index[kind][market] = [f[:-len(".json.gz")] for f in files if f.endswith(".json.gz")]
    with open(os.path.join(out, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, separators=(",", ":"))

    if ok == 0:
        sys.exit("Жоден маркет не вдалося зібрати")


if __name__ == "__main__":
    main()
