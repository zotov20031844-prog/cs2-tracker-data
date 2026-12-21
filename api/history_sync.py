"""Підтягування історії цін, яку щогодини збирає GitHub (репозиторій cs2-tracker-data).

Збирач працює 24/7 на серверах GitHub, тож історія накопичується, навіть коли ваш ПК вимкнений.
Програма при кожному оновленні докачує нові файли й додає їх у локальну базу:
  * щоденні знімки — для всіх предметів від $0.50 (історія за місяці й роки);
  * погодинні знімки за останні 3 дні — для всіх предметів від $0.50 і всіх ваших скінів.

Маркети, які програма сама не завантажує (BUFF163, CSFloat, Waxpeer, LIS-SKINS, ...):
  * останній погодинний файл — це їхні поточні ціни (таблиця market_prices);
  * щоденні файли — історія (предмети від $1 і всі ваші скіни);
  * старші погодинні файли не качаються (щоб перше завантаження не було на сотні МБ).
"""
import gzip
import json
import os
import time
from datetime import datetime, timezone

import requests

import db

DEFAULT_REPO = "zotov20031844-prog/cs2-tracker-data"   # де GitHub щогодини збирає ціни
REPO_KEY = "history_repo"
LAST_SYNC_KEY = "history_last_sync"
SYNC_EVERY = 30 * 60          # перевіряти нові файли не частіше ніж раз на 30 хв
RAW_URL = "https://raw.githubusercontent.com/{repo}/data/{path}"
TIMEOUT = 60


IMAGES_FILE = db.IMAGES_FILE
IMAGES_TS_KEY = "images_ts"
IMAGES_IMPORT_KEY = "images_last_import"
IMAGES_IMPORT_EVERY = 6 * 3600


class HistorySyncError(Exception):
    """Помилка з зрозумілим текстом українською."""


def get_repo():
    return (db.get_setting(REPO_KEY) or DEFAULT_REPO).strip().strip("/")


def _download(repo, path):
    url = RAW_URL.format(repo=repo, path=path)
    try:
        response = requests.get(url, timeout=TIMEOUT, params={"t": int(time.time() // 300)})
    except requests.exceptions.RequestException:
        raise HistorySyncError("Немає з'єднання з GitHub — історію підтягнемо пізніше.") from None
    if response.status_code == 404:
        raise HistorySyncError(
            f"На GitHub не знайдено даних у репозиторії {repo}. Перевірте назву репозиторію "
            "і що він публічний, а збирач хоча б раз відпрацював.")
    if response.status_code != 200:
        raise HistorySyncError(f"GitHub повернув помилку {response.status_code}.")
    return response.content


def sync(force=False, log=print):
    """Докачати нові файли історії. Повертає кількість імпортованих файлів."""
    repo = get_repo()
    if not repo:
        return 0
    last = db.get_setting(LAST_SYNC_KEY)
    if not force and last and time.time() - float(last) < SYNC_EVERY:
        return 0

    log("Перевіряю історію цін на GitHub…")
    try:
        index = json.loads(_download(repo, "index.json"))
    except ValueError:
        raise HistorySyncError("Файл index.json на GitHub пошкоджений.") from None

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    synced = db.get_synced_files()
    my_names = db.get_my_item_names()
    todo = []      # (маркет, шлях, це найсвіжіший погодинний файл маркету)
    for market in db.MARKETS:
        for day in index.get("daily", {}).get(market, []):
            path = f"daily/{market}/{day}.json.gz"
            if day < today and path not in synced:       # лише завершені дні
                todo.append((market, path, False))
        hours = index.get("hourly", {}).get(market, [])
        for hour in hours:
            path = f"hourly/{market}/{hour}.json.gz"
            latest = hour == hours[-1]
            if path in synced:
                continue
            if market in db.LIVE_MARKETS or latest:
                todo.append((market, path, latest))
            else:
                db.mark_synced(path)    # проміжні години інших маркетів не потрібні

    for number, (market, path, latest) in enumerate(todo, start=1):
        log(f"Історія з GitHub: файл {number} з {len(todo)} ({path})")
        try:
            payload = json.loads(gzip.decompress(_download(repo, path)))
        except (OSError, ValueError):
            log(f"Пропускаю пошкоджений файл {path}")
            db.mark_synced(path)
            continue
        if latest and market not in db.LIVE_MARKETS:
            db.save_market_prices(market, payload)
            db.import_history(market, payload, keep_names=my_names, only_keep=True)
        elif latest and market == "csgomarket":
            db.save_market_prices(market, payload)   # потрібні ордери на купівлю Market.CSGO
            db.import_history(market, payload, keep_names=my_names)
        else:
            db.import_history(market, payload, keep_names=my_names)
        db.mark_synced(path)

    sync_images(repo, index, log)
    db.set_setting(LAST_SYNC_KEY, time.time())
    return len(todo)


def sync_images(repo, index, log=print):
    """Картинки для всіх скінів: список «назва -> картинка Steam» (~1.3 МБ, оновлюється раз на добу)."""
    remote_ts = index.get("images")
    have_ts = db.get_setting(IMAGES_TS_KEY)
    fresh = False
    if remote_ts and str(remote_ts) != str(have_ts or ""):
        log("Завантажую список картинок скінів…")
        try:
            content = _download(repo, "images.json.gz")
            json.loads(gzip.decompress(content))          # перевірка, що файл цілий
        except (HistorySyncError, OSError, ValueError):
            return 0                                      # не вийшло — спробуємо наступного разу
        os.makedirs(db.DATA_DIR, exist_ok=True)
        with open(IMAGES_FILE, "wb") as f:
            f.write(content)
        db.set_setting(IMAGES_TS_KEY, remote_ts)
        db.load_meta(force=True)          # новий опис предметів (рідкість, колекції…)
        fresh = True
    last = float(db.get_setting(IMAGES_IMPORT_KEY) or 0)
    if not os.path.exists(IMAGES_FILE) or (not fresh and time.time() - last < IMAGES_IMPORT_EVERY):
        return 0
    try:
        with gzip.open(IMAGES_FILE, "rt", encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, ValueError):
        return 0
    count = db.import_images(payload)
    db.set_setting(IMAGES_IMPORT_KEY, time.time())
    return count
