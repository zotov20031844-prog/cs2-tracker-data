"""Коли ви отримали предмет: «Історія інвентаря» Steam (лише для читання, потрібен вхід у Steam).

Звичайний інвентар Steam не показує дату отримання предмета. Вона є лише на сторінці
https://steamcommunity.com/my/inventoryhistory — там видно кожне «+» (обмін, покупка, дроп, кейс).
Програма читає цю сторінку через той самий захищений вхід (api/steam_session.py дозволяє
лише GET до вашого інвентаря та вашої історії інвентаря) і бере дати для предметів,
дата яких ще невідома. Нічого не змінюється і нікуди не відправляється.
"""
import html as html_lib
import json
import re
import time
from datetime import datetime

import requests

from api import steam_session

HISTORY_URL = "https://steamcommunity.com/profiles/{steamid}/inventoryhistory/"
HEADERS = {"User-Agent": "Mozilla/5.0 (CS2 Skin Tracker)", "Accept-Language": "en-US,en;q=0.8"}
MAX_PAGES = 30            # до ~1500 останніх подій; старше зазвичай не потрібно
PAUSE = 2.0               # пауза між сторінками, щоб Steam не обмежував запити

ROW_SPLIT = re.compile(r'<div class="tradehistoryrow"')
DATE_RE = re.compile(r'<div class="tradehistory_date">\s*([^<]+?)\s*<div class="tradehistory_timestamp">\s*([^<]+?)\s*</div>')
GROUP_RE = re.compile(r'<div class="tradehistory_items_plusminus">\s*([+\-–])\s*</div>(.*?)(?=<div class="tradehistory_items_plusminus">|$)', re.S)
ITEM_RE = re.compile(r'<(?:a|span)[^>]*class="history_item[^"]*"([^>]*)>(.*?)</(?:a|span)>', re.S)
ATTR_RE = re.compile(r'data-(appid|classid|instanceid)="(\d+)"')
NAME_RE = re.compile(r'<span class="history_item_name"[^>]*>(.*?)</span>', re.S)
CURSOR_RE = re.compile(r"var g_historyCursor\s*=\s*(\{.*?\});", re.S)
DESC_RE = re.compile(r"var g_rgDescriptions\s*=\s*(\{.*?\});\s*\n", re.S)


class HistoryError(Exception):
    """Помилка з зрозумілим текстом українською."""


def parse_date(day, clock):
    """«20 Dec, 2026» + «2:05pm» -> unix-час (або None)."""
    day = day.strip().rstrip(",")
    for fmt in ("%d %b, %Y %I:%M%p", "%b %d, %Y %I:%M%p", "%d %b %Y %I:%M%p"):
        try:
            return int(datetime.strptime(f"{day} {clock.strip().lower()}", fmt).timestamp())
        except ValueError:
            continue
    return None


def _desc_name(descriptions, appid, classid, instanceid):
    app = descriptions.get(str(appid)) or descriptions.get(appid) or {}
    desc = app.get(f"{classid}_{instanceid}") or app.get(f"{classid}_0") or {}
    return desc.get("market_hash_name")


def parse_events(page_html, descriptions):
    """Список (час, назва предмета) для всього, що прийшло в інвентар («+»), лише CS2."""
    events = []
    for row in ROW_SPLIT.split(page_html)[1:]:
        date = DATE_RE.search(row)
        if not date:
            continue
        ts = parse_date(date.group(1), date.group(2))
        if ts is None:
            continue
        for sign, block in GROUP_RE.findall(row):
            if sign != "+":
                continue
            for attrs, inner in ITEM_RE.findall(block):
                data = dict(ATTR_RE.findall(attrs))
                if data.get("appid") and data["appid"] != "730":
                    continue
                name = None
                if data.get("classid"):
                    name = _desc_name(descriptions, data.get("appid", "730"), data["classid"],
                                      data.get("instanceid", "0"))
                if not name:
                    match = NAME_RE.search(inner)
                    name = html_lib.unescape(re.sub(r"<[^>]+>", "", match.group(1))).strip() if match else None
                if name:
                    events.append((ts, name))
    return events


def _get(steamid, params):
    try:
        response = steam_session.authorized_get(HISTORY_URL.format(steamid=steamid), params, HEADERS)
    except steam_session.SessionError as error:
        raise HistoryError(str(error)) from None
    except requests.exceptions.RequestException:
        raise HistoryError("Немає з'єднання зі Steam — дати отримання підтягнемо пізніше.") from None
    if response.status_code == 429:
        raise HistoryError("Steam тимчасово обмежив запити до історії інвентаря — спробуємо пізніше.")
    if response.status_code != 200:
        raise HistoryError(f"Steam не віддав історію інвентаря (помилка {response.status_code}).")
    return response


def fetch_events(wanted, log=print):
    """Завантажувати історію, поки не знайдемо дати для всіх назв з wanted (назва -> скільки шт.).

    Повертає список (час, назва) від найновішого до найстарішого.
    """
    steamid = steam_session.current_steamid()
    if not steamid:
        raise HistoryError("Щоб дізнатися дати отримання старих предметів, увійдіть у Steam.")
    need = dict(wanted)
    events = []
    log("Читаю «Історію інвентаря» Steam (дати отримання)…")
    response = _get(steamid, {"l": "english", "app[]": "730"})
    text = response.text
    descriptions = {}
    match = DESC_RE.search(text)
    if match:
        try:
            descriptions = json.loads(match.group(1))
        except ValueError:
            descriptions = {}
    cursor = None
    match = CURSOR_RE.search(text)
    if match:
        try:
            cursor = json.loads(match.group(1))
        except ValueError:
            cursor = None
    page_events = parse_events(text, descriptions)

    page = 1
    while True:
        events.extend(page_events)
        for _, name in page_events:
            if need.get(name):
                need[name] -= 1
        if not any(v > 0 for v in need.values()) or not cursor or page >= MAX_PAGES:
            break
        time.sleep(PAUSE)
        page += 1
        log(f"Історія інвентаря Steam: сторінка {page}…")
        params = {"ajax": "1", "l": "english", "app[]": "730", "sessionid": steam_session.session_id(),
                  "cursor[time]": cursor.get("time"), "cursor[time_frac]": cursor.get("time_frac", 0),
                  "cursor[s]": cursor.get("s")}
        try:
            data = _get(steamid, params).json()
        except ValueError:
            break
        if not data or not data.get("success"):
            break
        page_events = parse_events(data.get("html") or "", data.get("descriptions") or {})
        cursor = data.get("cursor")
    events.sort(key=lambda e: -e[0])
    return events
