"""Завантаження інвентаря CS2 зі Steam (без ключа API).

Без входу — як будь-який сторонній (інвентар має бути публічним; предмети із захистом
обміну Steam стороннім не показує). Якщо ви увійшли через Steam (api/steam_session.py)
і завантажуєте СВІЙ інвентар — запит іде з вашим входом, і видно всі предмети.
"""
import html
import re
import time
from datetime import datetime, timedelta, timezone

import requests

INVENTORY_URL = "https://steamcommunity.com/inventory/{steamid}/730/2"
IMAGE_URL = "https://community.cloudflare.steamstatic.com/economy/image/{icon_url}/256fx192f"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CS2-Skin-Tracker/1.0",
    "Accept-Language": "en-US,en;q=0.9",
}
TIMEOUT = 30
PAGE_SIZE = 1000
STEAMID64_BASE = 76561197960265728
PAUSE_BETWEEN_PAGES = 1.5   # секунд між сторінками, щоб Steam не обмежив запити

PRIVATE_HELP = (
    "Інвентар закритий (приватний), тому програма не може його прочитати.\n\n"
    "Як відкрити інвентар:\n"
    "1. Відкрийте Steam → натисніть своє ім'я вгорі → «Профіль».\n"
    "2. Натисніть «Редагувати профіль» → зліва «Налаштування приватності».\n"
    "3. «Мій профіль» → «Публічний», «Інвентар» → «Публічний».\n"
    "4. Зачекайте 1–2 хвилини і натисніть «Завантажити інвентар» ще раз."
)


class SteamError(Exception):
    """Помилка з зрозумілим текстом українською."""


def _request(url, params=None):
    try:
        return requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
    except requests.exceptions.ConnectionError:
        raise SteamError(
            "Немає з'єднання з інтернетом або Steam недоступний.\n"
            "Перевірте підключення і спробуйте ще раз."
        ) from None
    except requests.exceptions.Timeout:
        raise SteamError("Steam не відповів вчасно (тайм-аут). Спробуйте ще раз.") from None
    except requests.exceptions.RequestException as error:
        raise SteamError(f"Помилка мережі під час запиту до Steam: {error}") from None


# ---------------------------------------------------------------- SteamID

def resolve_steam_id(text):
    """Отримати SteamID64 з того, що ввів користувач.

    Підходить:
      * трейд-посилання: https://steamcommunity.com/tradeoffer/new/?partner=838989546&token=...
      * 76561198000000000
      * https://steamcommunity.com/profiles/76561198000000000
      * https://steamcommunity.com/id/my_nickname   (тоді ID дізнаємось у Steam)
      * my_nickname
    """
    text = (text or "").strip().rstrip("/")
    if not text:
        raise SteamError("Введіть SteamID64 або посилання на профіль Steam.")

    match = re.search(r"(7656119\d{10})", text)
    if match:
        return match.group(1)

    # Трейд-посилання: partner — це короткий номер акаунта (AccountID).
    # SteamID64 = 76561197960265728 + AccountID. Токен для читання інвентаря не потрібен.
    match = re.search(r"[?&]partner=(\d+)", text)
    if match:
        return str(STEAMID64_BASE + int(match.group(1)))

    match = re.search(r"steamcommunity\.com/id/([^/?#]+)", text)
    vanity = match.group(1) if match else text
    if not re.fullmatch(r"[A-Za-z0-9_-]{2,64}", vanity):
        raise SteamError(
            "Не вдалося розпізнати SteamID.\n"
            "Вставте трейд-посилання або посилання на профіль, наприклад:\n"
            "https://steamcommunity.com/tradeoffer/new/?partner=123456789&token=abcd1234\n"
            "https://steamcommunity.com/profiles/76561198000000000\n"
            "або https://steamcommunity.com/id/ваш_нік"
        )

    response = _request(f"https://steamcommunity.com/id/{vanity}/", params={"xml": 1})
    match = re.search(r"<steamID64>(\d{17})</steamID64>", response.text or "")
    if response.status_code != 200 or not match:
        raise SteamError(
            f"Профіль «{vanity}» не знайдено в Steam.\n"
            "Перевірте посилання або вставте SteamID64 (17 цифр, починається з 7656119)."
        )
    return match.group(1)


# ---------------------------------------------------------------- інвентар

def _fetch_page(steamid, start_assetid=None, context=2):
    params = {"l": "english", "count": PAGE_SIZE}
    if start_assetid:
        params["start_assetid"] = start_assetid
    url = INVENTORY_URL.format(steamid=steamid)
    if context != 2:
        url = url.replace("/730/2", f"/730/{context}")

    from api import steam_session  # тут, щоб не було циклічного імпорту
    if steam_session.current_steamid() == str(steamid):
        try:
            response = steam_session.authorized_get(url, params, HEADERS)
        except steam_session.SessionError as error:
            raise SteamError(str(error)) from None
        except requests.exceptions.RequestException:
            raise SteamError("Немає з'єднання зі Steam. Спробуйте ще раз.") from None
    else:
        response = _request(url, params)
    status = response.status_code
    if status == 403:
        raise SteamError(PRIVATE_HELP)
    if status == 429:
        raise SteamError(
            "Steam тимчасово обмежив запити (помилка 429).\n"
            "Зачекайте 5–10 хвилин і спробуйте ще раз."
        )
    if status in (400, 404):
        raise SteamError("Steam не знайшов такий профіль. Перевірте SteamID.")
    if status >= 500:
        raise SteamError(
            f"Steam зараз не відповідає (помилка {status}).\n"
            "Іноді так буває і з приватним інвентарем. Перевірте, що інвентар публічний,\n"
            "і спробуйте ще раз за кілька хвилин."
        )
    if status != 200:
        raise SteamError(f"Steam повернув помилку {status}. Спробуйте пізніше.")

    try:
        data = response.json()
    except ValueError:
        raise SteamError("Steam повернув пошкоджені дані. Спробуйте пізніше.") from None

    if data is None:
        raise SteamError(PRIVATE_HELP)
    if not data.get("success"):
        raise SteamError(
            "Steam не віддав інвентар. Найчастіше причина — приватний інвентар.\n\n" + PRIVATE_HELP
        )
    return data


def _known_names():
    """Назви предметів, для яких у базі є ціна хоча б на одному маркеті."""
    import db  # тут, щоб не було циклічного імпорту
    from contextlib import closing
    with closing(db.connect()) as conn:
        return {r[0] for r in conn.execute("SELECT market_hash_name FROM items")}


def _fetch_context(steamid, context, log):
    assets, descriptions = [], {}
    start = None
    page = 1
    while True:
        log(f"Завантажую інвентар Steam (розділ {context}), сторінка {page}…")
        data = _fetch_page(steamid, start, context)
        assets.extend(data.get("assets") or [])
        for d in data.get("descriptions") or []:
            descriptions[(str(d.get("classid")), str(d.get("instanceid", "0")))] = d
        if data.get("more_items") and data.get("last_assetid"):
            start = data["last_assetid"]
            page += 1
            time.sleep(PAUSE_BETWEEN_PAGES)
            continue
        return assets, descriptions


STICKER_RE = re.compile(r'title="(Sticker|Charm|Patch): ([^"]{1,120})"')


def attached(desc):
    """Наліпки, брелоки й нашивки на предметі: ["Sticker | Crown (Foil)", …]."""
    found = []
    for line in desc.get("descriptions") or []:
        if isinstance(line, dict):
            found += [f"{kind} | {html.unescape(name)}"
                      for kind, name in STICKER_RE.findall(str(line.get("value") or ""))]
    return found[:8]


def fetch_inventory(steamid, log=print, info=None):
    """Завантажити весь інвентар CS2 і згрупувати однакові предмети.

    Повертає список словників: market_hash_name, quantity, icon_url.
    Береться і звичайний розділ інвентаря (2), і розділ "Trade Protected" (16) — туди Steam
    з 2025 року кладе предмети після обміну, поки на них діє захист / трейд-бан.
    Предмети з тимчасовою забороною продажу (щойно отримані) теж рахуються, якщо для них
    відома ринкова ціна. Пропускаються лише ті, що не продаються взагалі (медалі, значки, монети).
    info — словник, куди записується complete: чи віддав Steam обидва розділи.
    """
    assets, descriptions = _fetch_context(steamid, 2, log)
    protected = 0
    complete = True
    try:
        time.sleep(PAUSE_BETWEEN_PAGES)
        extra_assets, extra_desc = _fetch_context(steamid, 16, log)
        seen = {a.get("assetid") for a in assets if a.get("assetid")}
        extra_assets = [a for a in extra_assets if not a.get("assetid") or a["assetid"] not in seen]
        protected = len(extra_assets)
        assets += extra_assets
        descriptions.update(extra_desc)
    except SteamError:
        complete = False
        log("Розділ «Trade Protected» Steam не віддав — показую звичайний інвентар.")

    known = _known_names()
    grouped = {}
    skipped = 0
    for asset in assets:
        key = (str(asset.get("classid")), str(asset.get("instanceid", "0")))
        desc = descriptions.get(key)
        name = desc.get("market_hash_name") if desc else None
        if not name:
            skipped += 1
            continue
        # Тимчасово не можна продати (трейд-бан / захист обміну) — беремо, якщо предмет є на ринку
        if not desc.get("marketable") and name not in known:
            skipped += 1
            continue
        try:
            amount = int(asset.get("amount", 1))
        except (TypeError, ValueError):
            amount = 1
        entry = grouped.setdefault(name, {"market_hash_name": name, "quantity": 0,
                                          "icon_url": desc.get("icon_url"), "assets": [], "stickers": []})
        entry["quantity"] += amount
        on_item = attached(desc)
        if on_item:
            entry["stickers"].append(on_item)
        if asset.get("assetid"):
            entry["assets"].append({"assetid": str(asset["assetid"]),
                                    "hint": acquired_hint(desc)})

    log(f"Знайдено предметів: {len(assets)} (із захистом обміну: {protected}), "
        f"з них зі скінами для ринку: {sum(e['quantity'] for e in grouped.values())} "
        f"(пропущено {skipped}).")
    if info is not None:
        info["complete"] = complete
    return sorted(grouped.values(), key=lambda e: e["market_hash_name"])


LOCK_DATE_RE = re.compile(r"(?:until|After)\s+([A-Z][a-z]{2}) (\d{1,2}), (\d{4})")
MONTHS = {m: i for i, m in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep",
                                      "Oct", "Nov", "Dec"), start=1)}
LOCK_DAYS = 7     # захист обміну / заборона продажу після отримання — 7 днів


def acquired_hint(desc):
    """Приблизна дата отримання за написом «trade-protected … until Dec 27, 2026» (мінус 7 днів).

    Такий напис є лише в предметів, отриманих за останній тиждень. Інакше — None.
    """
    texts = []
    for key in ("owner_descriptions", "descriptions"):
        for line in desc.get(key) or []:
            if isinstance(line, dict) and line.get("value"):
                texts.append(str(line["value"]))
    for key in ("cache_expiration", "market_tradable_restriction"):
        if desc.get(key):
            texts.append(str(desc[key]))
    for text in texts:
        match = LOCK_DATE_RE.search(text)
        if match and match.group(1) in MONTHS:
            try:
                until = datetime(int(match.group(3)), MONTHS[match.group(1)], int(match.group(2)),
                                 tzinfo=timezone.utc)
            except ValueError:
                continue
            return int((until - timedelta(days=LOCK_DAYS)).timestamp())
    return None


def image_url(icon_url):
    """Повна адреса картинки предмета."""
    return IMAGE_URL.format(icon_url=icon_url)


def download_image(icon_url):
    """Завантажити картинку предмета (байти PNG) або None, якщо не вдалося."""
    try:
        response = requests.get(image_url(icon_url), headers=HEADERS, timeout=TIMEOUT)
    except requests.exceptions.RequestException:
        return None
    if response.status_code != 200:
        return None
    return response.content
