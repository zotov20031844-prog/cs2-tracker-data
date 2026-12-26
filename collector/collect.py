"""Збирач цін для CS2 Skin Tracker. Запускається щогодини в GitHub Actions.

Завантажує поточні ціни з багатьох маркетів (лише відкриті джерела без ключів) і зберігає їх у папку з даними (гілка `data`):
  hourly/<market>/<YYYY-MM-DDTHH>.json.gz  — погодинні знімки за останні HOURLY_KEEP_DAYS днів;
  daily/<market>/<YYYY-MM-DD>.json.gz      — знімок на кінець кожного дня (зберігається назавжди);
  index.json                               — список усіх файлів (його читає програма).

Формат файлу: {"ts": unix-час, "market": "...", "fields": [...], "items": {назва: [значення...]}}
Перше поле завжди "price" — ціна, за яку предмет можна КУПИТИ (найдешевша пропозиція).
Поле "buy_order" — найвищий ордер на купівлю, тобто скільки дадуть, якщо ПРОДАТИ миттєво.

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


SKINPORT_STATS = {}   # назва → [медіана 7д, продажі 7д, медіана 30д, продажі 30д, медіана 90д, продажі 90д] (для сайту)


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
        stats = []
        for period in ("last_7_days", "last_30_days", "last_90_days"):
            p = h.get(period) or {}
            stats += [num(p.get("median")), int(p.get("volume") or 0)]
        SKINPORT_STATS[name] = stats
        result[name] = [price, num(d.get("median")), int(d.get("volume") or 0),
                        num(d.get("min")), num(d.get("max")), int(it.get("quantity") or 0)]
    return ["price", "median_24h", "volume_24h", "min_24h", "max_24h", "offers"], result


def collect_csgomarket():
    headers = {"User-Agent": UA, "Accept-Encoding": "gzip"}
    data = get_json("https://market.csgo.com/api/v2/prices/USD.json", headers)
    result = {}
    for it in data.get("items") or []:
        name = it.get("market_hash_name")
        price = num(it.get("price"))
        if name and price:
            result[name] = [price, int(it.get("volume") or 0), None]
    # Ордери на купівлю є лише в детальному файлі (по class_instance) — беремо найвищий для назви
    try:
        detail = get_json("https://market.csgo.com/api/v2/prices/class_instance/USD.json", headers)
        for it in (detail.get("items") or {}).values():
            row = result.get(it.get("market_hash_name"))
            order = num(it.get("buy_order"))
            if row is not None and order and (row[2] is None or order > row[2]):
                row[2] = order
    except Exception as error:
        print(f"[УВАГА] csgomarket: ордери на купівлю не отримано: {error}")
    return ["price", "offers", "buy_order"], result


def collect_waxpeer():
    data = get_json("https://api.waxpeer.com/v1/prices?game=csgo&minified=0", {"User-Agent": UA})
    result = {}
    for it in data.get("items") or []:
        name, price = it.get("name"), it.get("min")
        if name and price:
            result[name] = [num(price / 1000), int(it.get("count") or 0)]  # ціни в тисячних долара
    return ["price", "offers"], result


def collect_lisskins():
    data = get_json("https://lis-skins.com/market_export_json/csgo.json", {"User-Agent": UA})
    result = {}
    for it in data or []:
        name, price = it.get("name"), num(it.get("price"))
        if name and price:
            result[name] = [price, int(it.get("count") or 0)]
    return ["price", "offers"], result


def collect_lootfarm():
    data = get_json("https://loot.farm/fullprice.json", {"User-Agent": UA})
    result = {}
    for it in data or []:
        name, price = it.get("name"), it.get("price")
        if name and price:
            result[name] = [num(price / 100), int(it.get("have") or 0)]  # ціни в центах
    return ["price", "offers"], result


def collect_whitemarket():
    # Відкритий файл для партнерів: https://api.white.market/docs_partner/5-skins-buy/prices.html
    data = get_json("https://export.white.market/v1/prices/730.json", {"User-Agent": UA})
    result = {}
    for it in data or []:
        name, price = it.get("market_hash_name"), num(it.get("price"))
        if name and price:
            result[name] = [price, int(it.get("market_product_count") or 0)]
    return ["price", "offers"], result


def collect_cstrade():
    # Відкритий файл для розробників: https://cs.trade/developers
    # "price" — ціна для обміну (завищена приблизно на 40%), "store_price" — ціна за гроші; беремо другу
    data = get_json("https://cdn.cs.trade/developer/api/prices_CSGO", {"User-Agent": UA})
    result = {}
    for name, it in (data or {}).items():
        have = int(it.get("have") or 0)
        price = num(it.get("available_lowest_store_price")) or num(it.get("store_price"))
        if have > 0 and price:   # лише те, що справді є в наявності
            result[name] = [price, have]
    return ["price", "offers"], result


DMARKET_URL = "https://api.dmarket.com/marketplace-api/v1/aggregated-prices"
DMARKET_MAX_PAGES = 100   # запобіжник; зараз вистачає приблизно 40 сторінок по 1000 предметів


def collect_dmarket():
    result = {}
    cursor = ""
    for _page in range(DMARKET_MAX_PAGES):
        body = {"filter": {"game": "a8db"}, "limit": "1000", "cursor": cursor}
        for attempt in range(1, 4):
            response = requests.post(DMARKET_URL, json=body, headers={"User-Agent": UA}, timeout=TIMEOUT)
            if response.status_code != 429 or attempt == 3:
                break
            time.sleep(5 * attempt)
        response.raise_for_status()
        data = response.json()
        for it in data.get("aggregatedPrices") or []:
            # ціни в центах; "0" означає, що пропозицій або ордерів немає
            price = num((it.get("offerBestPrice") or {}).get("Amount"))
            order = num((it.get("orderBestPrice") or {}).get("Amount"))
            if it.get("title") and price:
                result[it["title"]] = [num(price / 100), int(it.get("offerCount") or 0),
                                       num(order / 100) if order else None]
        cursor = data.get("nextCursor")
        if not cursor:
            return ["price", "offers", "buy_order"], result
        time.sleep(0.3)       # ліміт DMarket без ключа — кілька запитів на секунду
    raise RuntimeError("DMarket: забагато сторінок, список неповний")


# Відкриті файли цін від розширення CSGO Trader (prices.csgotrader.app) — без ключів
CSGOTRADER = "https://prices.csgotrader.app/latest/{}.json"


def _price_of(value):
    """Ціна з запису CSGO Trader: число, {"price": x} або {"starting_at": {"price": x}}."""
    if isinstance(value, dict):
        if "price" in value and not isinstance(value["price"], dict):
            return num(value["price"])
        return _price_of(value.get("starting_at"))
    return num(value)


def csgotrader_collector(source, with_orders=False):
    def collect():
        data = get_json(CSGOTRADER.format(source), {"User-Agent": UA})
        result = {}
        for name, value in (data or {}).items():
            price = _price_of(value.get("starting_at") if isinstance(value, dict) and "starting_at" in value else value)
            if not price:
                continue
            if with_orders:
                order = value.get("highest_order") if isinstance(value, dict) else None
                result[name] = [price, _price_of(order) or None]
            else:
                result[name] = [price]
        return (["price", "buy_order"] if with_orders else ["price"]), result
    return collect


COLLECTORS = {
    "skinport": collect_skinport,
    "csgomarket": collect_csgomarket,
    "buff163": csgotrader_collector("buff163", with_orders=True),
    "csfloat": csgotrader_collector("csfloat", with_orders=True),
    "c5game": csgotrader_collector("c5game", with_orders=True),
    "youpin": csgotrader_collector("youpin"),
    "csgoempire": csgotrader_collector("csgoempire"),
    "csmoney": csgotrader_collector("csmoney"),
    "waxpeer": collect_waxpeer,
    "lisskins": collect_lisskins,
    "lootfarm": collect_lootfarm,
    "dmarket": collect_dmarket,
    "whitemarket": collect_whitemarket,
    "cstrade": collect_cstrade,
}


# ---- Картинки скінів: відкрита база ByMykel/CSGO-API (GitHub), раз на добу
IMAGES_BASE = "https://raw.githubusercontent.com/ByMykel/CSGO-API/main/public/api/en/"
IMAGE_FILES = ("skins_not_grouped", "stickers", "crates", "agents", "keychains", "graffiti",
               "collectibles", "music_kits", "patches", "keys", "highlights")
IMAGE_PREFIX = "/economy/image/"
IMAGES_EVERY = 24 * 3600


FILE_TYPES = {"stickers": "Sticker", "crates": "Container", "agents": "Agent", "keychains": "Charm",
              "graffiti": "Graffiti", "collectibles": "Collectible", "music_kits": "Music Kit",
              "patches": "Patch", "keys": "Key", "highlights": "Souvenir Highlight"}


def collect_images():
    """Картинки й опис предметів.

    images: назва -> хвіст адреси картинки Steam (після /economy/image/)
    meta:   назва -> [рідкість, тип, зброя, мін. float, макс. float, колекція] (індекси в таблицях
            rarities / types / weapons / collections, щоб файл був маленьким)
    """
    images = {}
    meta = {}
    tables = {"rarities": [], "types": [], "weapons": [], "collections": []}
    index = {key: {} for key in tables}

    def ref(table, value):
        if not value:
            return -1
        found = index[table].get(value)
        if found is None:
            found = index[table][value] = len(tables[table])
            tables[table].append(value)
        return found

    # колекції — з «згрупованого» файла skins.json (за skin_id)
    collections = {}
    try:
        response = requests.get(IMAGES_BASE + "skins.json", timeout=180)
        response.raise_for_status()
        for entry in response.json():
            cols = entry.get("collections") or []
            crates = entry.get("crates") or []
            name = (cols[0].get("name") if cols else None) or (crates[0].get("name") if crates else None)
            if name:
                collections[entry.get("id")] = name
    except Exception as error:   # опис не головне
        print(f"[ПОМИЛКА] колекції: {error}")

    crate_contents = {}      # кейс / капсула -> [[назва, рідкість], ...] і [рідкісні предмети (ножі, рукавички)]
    for file_name in IMAGE_FILES:
        response = requests.get(IMAGES_BASE + file_name + ".json", timeout=180)
        response.raise_for_status()
        for entry in response.json():
            if file_name == "crates" and (entry.get("contains") or entry.get("contains_rare")):
                title_c = entry.get("market_hash_name") or entry.get("name")
                if title_c:
                    def pack(items):
                        out = []
                        for item in items or []:
                            r = item.get("rarity") or {}
                            key = f"{r.get('name')}|{r.get('color')}" if r.get("name") else None
                            out.append([item.get("name"), ref("rarities", key)])
                        return out
                    crate_contents[title_c] = [pack(entry.get("contains")), pack(entry.get("contains_rare"))]
            url = entry.get("image") or ""
            title = entry.get("market_hash_name") or entry.get("name")
            if not title:
                continue
            if IMAGE_PREFIX in url:
                images.setdefault(title, url.split(IMAGE_PREFIX, 1)[1])
            if title in meta:
                continue
            rarity = entry.get("rarity") or {}
            category = (entry.get("category") or {}).get("name") or FILE_TYPES.get(file_name)
            weapon = (entry.get("weapon") or {}).get("name")
            cols = entry.get("collections") or []
            crates = entry.get("crates") or []
            collection = (collections.get(entry.get("skin_id"))
                          or (cols[0].get("name") if cols else None)
                          or (crates[0].get("name") if crates and file_name != "skins_not_grouped" else None)
                          or (entry.get("tournament") or {}).get("name"))
            rarity_key = f"{rarity.get('name')}|{rarity.get('color')}" if rarity.get("name") else None
            meta[title] = [ref("rarities", rarity_key), ref("types", category), ref("weapons", weapon),
                           entry.get("min_float"), entry.get("max_float"), ref("collections", collection)]
    tables["crates"] = crate_contents
    return images, meta, tables


def update_images(out, ts):
    path = os.path.join(out, "images.json.gz")
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            old = json.load(f)
        # файл без опису предметів (старий формат) — оновлюємо одразу
        old_ts = old.get("ts", 0) if "crates" in old else 0
    except (OSError, ValueError):
        old_ts = 0
    if ts - old_ts < IMAGES_EVERY:
        return old_ts
    try:
        images, meta, tables = collect_images()
    except Exception as error:   # картинки не головне — ціни зберігаємо все одно
        print(f"[ПОМИЛКА] картинки: {error}")
        return old_ts
    write_gz(path, {"ts": ts, "base": "https://community.akamai.steamstatic.com/economy/image/",
                    "items": images, "meta": meta, **tables})
    print(f"картинки: {len(images)} предметів")
    return ts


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

    images_ts = update_images(out, ts)

    # Оновити index.json
    index = {"updated": ts, "images": images_ts, "hourly": {}, "daily": {}}
    for kind in ("hourly", "daily"):
        for market in COLLECTORS:
            folder = os.path.join(out, kind, market)
            files = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
            index[kind][market] = [f[:-len(".json.gz")] for f in files if f.endswith(".json.gz")]
    with open(os.path.join(out, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, separators=(",", ":"))

    # Легкі файли для сайту (web/): помилка тут не зупиняє збір цін
    try:
        import web
        web.build(out, ts, SKINPORT_STATS)
    except Exception as error:
        print(f"[ПОМИЛКА] файли для сайту: {error}")

    if ok == 0:
        sys.exit("Жоден маркет не вдалося зібрати")


if __name__ == "__main__":
    main()
