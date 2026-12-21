"""Робота з локальною базою SQLite (data/tracker.db, у встановленій програмі — в AppData).

Кожна функція відкриває власне з'єднання і закриває його.
Так базу можна безпечно використовувати і з головного потоку, і з фонових потоків (QThread).

Маркети (source):
  * "skinport"   — Skinport: поточні ціни + статистика продажів за 24 год / 7 / 30 / 90 днів;
  * "csgomarket" — Market.CSGO (market.csgo.com): поточна мінімальна ціна і кількість пропозицій;
  * інші маркети (BUFF163, CSFloat, Waxpeer, LIS-SKINS, ...) — ціни з GitHub-збирача
    (таблиця market_prices). Для BUFF163, CSFloat, C5Game і Market.CSGO є ще buy_order —
    найвищий ордер на купівлю, тобто скільки дадуть, якщо продати предмет миттєво.
"""
import os
import re
import sqlite3
import sys
import time
from contextlib import closing


APP_FOLDER = "CS2 Skin Tracker"


def get_data_dir():
    """Де лежить база.

    * Запуск з коду (python main.py) — папка data поруч із main.py, як і раніше.
    * Встановлена програма (.exe) — %LOCALAPPDATA%\\CS2 Skin Tracker\\data, бо в Program Files
      писати не можна, а при оновленні програми дані мають лишитись.
    """
    if getattr(sys, "frozen", False):
        if sys.platform == "darwin":       # Mac: ~/Library/Application Support/CS2 Skin Tracker
            root = os.path.expanduser("~/Library/Application Support")
        else:
            root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(root, APP_FOLDER, "data")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


DATA_DIR = get_data_dir()
DB_PATH = os.path.join(DATA_DIR, "tracker.db")


def legacy_data_dirs():
    """Можливі папки data від старого запуску з коду (щоб не втратити зібрану історію)."""
    home = os.path.expanduser("~")
    candidates = [os.path.join(home, "Desktop", "cs2-tracker", "data"),
                  os.path.join(home, "OneDrive", "Desktop", "cs2-tracker", "data"),
                  os.path.join(home, "OneDrive", "Рабочий стол", "cs2-tracker", "data"),
                  os.path.join(home, "OneDrive", "Робочий стіл", "cs2-tracker", "data")]
    return [path for path in candidates if os.path.exists(os.path.join(path, "tracker.db"))]


def import_legacy_data():
    """Перший запуск встановленої програми: перенести базу, вхід Steam і картинки зі старої папки.

    Повертає шлях, звідки перенесено, або None. Стара папка не змінюється.
    """
    import shutil
    if not getattr(sys, "frozen", False) or sys.platform != "win32" or os.path.exists(DB_PATH):
        return None
    sources = legacy_data_dirs()
    if not sources:
        return None
    source = sources[0]
    os.makedirs(DATA_DIR, exist_ok=True)
    try:
        # Безпечна копія відкритої бази SQLite (разом із незаписаними змінами з -wal)
        with closing(sqlite3.connect(os.path.join(source, "tracker.db"), timeout=30)) as old, \
                closing(sqlite3.connect(DB_PATH, timeout=30)) as new:
            old.backup(new)
        session = os.path.join(source, "steam_session.bin")
        if os.path.exists(session):
            shutil.copy2(session, os.path.join(DATA_DIR, "steam_session.bin"))
        icons = os.path.join(source, "icons")
        if os.path.isdir(icons):
            shutil.copytree(icons, os.path.join(DATA_DIR, "icons"), dirs_exist_ok=True)
    except (OSError, sqlite3.Error):
        # Не вийшло — починаємо з чистої бази, програма все одно працює
        if os.path.exists(DB_PATH):
            os.remove(DB_PATH)
        return None
    return source

MARKETS = {
    "skinport": "Skinport",
    "csgomarket": "Market.CSGO",
    "buff163": "BUFF163",
    "csfloat": "CSFloat",
    "c5game": "C5Game",
    "youpin": "YouPin",
    "csgoempire": "CSGOEmpire",
    "waxpeer": "Waxpeer",
    "lisskins": "LIS-SKINS",
    "csmoney": "CS.MONEY",
    "lootfarm": "Loot.farm",
}
# Вид маркету: P2P (гравці продають гравцям), магазин (продає сам сайт), обмінник (трейд-бот)
MARKET_KIND = {
    "skinport": "P2P", "csgomarket": "P2P", "buff163": "P2P", "csfloat": "P2P", "c5game": "P2P",
    "youpin": "P2P", "csgoempire": "P2P", "waxpeer": "P2P", "lisskins": "магазин",
    "csmoney": "обмінник", "lootfarm": "обмінник",
}
ORDER_MARKETS = ("csgomarket", "buff163", "csfloat", "c5game")   # є ордери на купівлю
LIVE_MARKETS = ("skinport", "csgomarket")   # програма сама завантажує їх кожні 10 хв
MARKET_KEY = "market"          # вибраний маркет у налаштуваннях

DAY = 24 * 3600
SNAPSHOT_EVERY = 55 * 60       # знімок цін усього ринку — не частіше ніж раз на годину
SNAPSHOT_MIN_PRICE = 0.5       # дешевші предмети в історію не пишемо (крім моїх)
KEEP_DETAILED_DAYS = 3         # погодинні знімки зберігаємо 3 дні, далі — по одному на день
EXTRA_MIN_PRICE = 1.0          # інші маркети: в історію всього ринку — предмети від $1
EXTRA_KEEP_DAYS = 35           # інші маркети: історію всього ринку тримаємо 35 днів (мої скіни — завжди)

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    market_hash_name TEXT PRIMARY KEY,
    item_page        TEXT,
    icon_url         TEXT,
    category         TEXT
);

-- Історія цін: знімок раз на годину (мої скіни — при кожному оновленні).
CREATE TABLE IF NOT EXISTS price_snapshots (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    market_hash_name TEXT    NOT NULL,
    price            REAL,
    median_24h       REAL,
    volume_24h       INTEGER,
    ts               INTEGER NOT NULL
);

-- Останні дані Skinport по кожному предмету.
CREATE TABLE IF NOT EXISTS market_stats (
    market_hash_name TEXT PRIMARY KEY,
    min_price        REAL,
    suggested_price  REAL,
    median_price     REAL,
    quantity         INTEGER,
    median_24h       REAL,
    median_7d        REAL,
    median_30d       REAL,
    median_90d       REAL,
    volume_24h       INTEGER,
    volume_7d        INTEGER,
    volume_30d       INTEGER,
    volume_90d       INTEGER,
    updated_at       INTEGER
);

-- Останні ціни маркетів, які збирає GitHub (усі маркети, разом з ордерами на купівлю).
CREATE TABLE IF NOT EXISTS market_prices (
    source           TEXT NOT NULL,
    market_hash_name TEXT NOT NULL,
    price            REAL,
    buy_order        REAL,
    offers           INTEGER,
    updated_at       INTEGER,
    PRIMARY KEY (source, market_hash_name)
);
CREATE INDEX IF NOT EXISTS idx_mp_name ON market_prices(market_hash_name);

-- Довга історія продажів із CSFloat / DMarket (кеш, щоб не питати сайт при кожному відкритті).
CREATE TABLE IF NOT EXISTS ext_history (
    source           TEXT NOT NULL,
    market_hash_name TEXT NOT NULL,
    fetched_at       INTEGER NOT NULL,
    data             TEXT NOT NULL,
    PRIMARY KEY (source, market_hash_name)
);

-- Останні дані Market.CSGO по кожному предмету.
CREATE TABLE IF NOT EXISTS csgo_stats (
    market_hash_name TEXT PRIMARY KEY,
    price            REAL,
    offers           INTEGER,
    updated_at       INTEGER
);

CREATE TABLE IF NOT EXISTS my_items (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    market_hash_name TEXT    NOT NULL,
    quantity         INTEGER NOT NULL DEFAULT 1,
    buy_price        REAL,
    added_at         INTEGER NOT NULL,
    source           TEXT    NOT NULL CHECK (source IN ('steam', 'manual'))
);

CREATE TABLE IF NOT EXISTS portfolio_snapshots (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    total_value REAL    NOT NULL,
    ts          INTEGER NOT NULL
);

-- Кожен предмет інвентаря Steam окремо (за assetid): коли з'явився і коли отриманий.
CREATE TABLE IF NOT EXISTS item_assets (
    assetid          TEXT PRIMARY KEY,
    market_hash_name TEXT NOT NULL,
    first_seen       INTEGER NOT NULL,   -- коли програма вперше побачила предмет
    last_seen        INTEGER NOT NULL,   -- коли востаннє бачила (продані/обміняні зникають)
    acquired_at      INTEGER,            -- дата отримання (NULL — ще невідома)
    acquired_source  TEXT                -- seen / steam_lock / history / manual / unknown / seen_late
);

-- Бажане: скіни, за якими стежимо, з цільовою ціною.
CREATE TABLE IF NOT EXISTS watchlist (
    market_hash_name TEXT PRIMARY KEY,
    target           REAL,
    direction        TEXT NOT NULL DEFAULT 'below',   -- below: сповістити, коли стане дешевше
    added_at         INTEGER NOT NULL,
    notified_at      INTEGER
);

-- Історія угод: що купив і що продав.
CREATE TABLE IF NOT EXISTS deals (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    market_hash_name TEXT    NOT NULL,
    kind             TEXT    NOT NULL CHECK (kind IN ('buy', 'sell')),
    price            REAL    NOT NULL,      -- за 1 шт., у доларах
    quantity         INTEGER NOT NULL DEFAULT 1,
    ts               INTEGER NOT NULL,
    market           TEXT,
    note             TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""

# Колонки, яких не було в перших версіях бази: додаються автоматично, дані не втрачаються.
MIGRATIONS = {
    "market_stats": [(f"{kind}_{period}", "REAL") for period in ("24h", "7d", "30d", "90d")
                     for kind in ("min", "max", "avg")],
    "price_snapshots": [("source", "TEXT NOT NULL DEFAULT 'skinport'"), ("buy_order", "REAL")],
    "portfolio_snapshots": [("source", "TEXT NOT NULL DEFAULT 'skinport'")],
}

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_snap_src_name_ts ON price_snapshots(source, market_hash_name, ts);
CREATE INDEX IF NOT EXISTS idx_snap_src_ts ON price_snapshots(source, ts);
CREATE INDEX IF NOT EXISTS idx_portfolio_src_ts ON portfolio_snapshots(source, ts);
CREATE INDEX IF NOT EXISTS idx_assets_name ON item_assets(market_hash_name);
DROP INDEX IF EXISTS idx_snap_name_ts;
DROP INDEX IF EXISTS idx_snap_ts;
"""


def connect():
    """Відкрити з'єднання з базою (папка data створюється автоматично)."""
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row  # рядки можна читати як словник: row["price"]
    conn.execute("PRAGMA journal_mode=WAL")  # читання не блокується під час запису
    return conn


def init_db():
    """Створити таблиці, додати нові колонки до старої бази і прибрати зайві знімки."""
    with closing(connect()) as conn:
        conn.executescript(SCHEMA)
        for table, columns in MIGRATIONS.items():
            existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            for column, kind in columns:
                if column not in existing:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        conn.executescript(INDEXES)
        conn.commit()
    prune_snapshots()


# ---------------------------------------------------------------- налаштування

def get_setting(key, default=None):
    with closing(connect()) as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key, value):
    with closing(connect()) as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )
        conn.commit()


UPDATE_INTERVAL_KEY = "update_interval"   # хвилин між автооновленнями: 10 / 30 / 60


def update_interval_seconds():
    """Інтервал автооновлення з налаштувань (не менше 10 хв — ліміт маркетів)."""
    try:
        minutes = int(get_setting(UPDATE_INTERVAL_KEY, 10))
    except ValueError:
        minutes = 10
    return max(10, minutes) * 60


def current_market():
    """Маркет, вибраний у перемикачі вгорі вікна."""
    market = get_setting(MARKET_KEY, "skinport")
    return market if market in MARKETS else "skinport"


# ---------------------------------------------------------------- збереження цін

def _upsert_items(conn, rows):
    conn.executemany(
        """
        INSERT INTO items(market_hash_name, item_page, category)
        VALUES(:market_hash_name, :item_page, :category)
        ON CONFLICT(market_hash_name) DO UPDATE SET
            item_page = COALESCE(excluded.item_page, items.item_page),
            category  = excluded.category
        """,
        [{"market_hash_name": r["market_hash_name"], "item_page": r.get("item_page"),
          "category": r["category"]} for r in rows],
    )


def _save_snapshots(conn, source, rows, ts):
    """Записати знімок цін в історію.

    Весь ринок — раз на годину (лише предмети від $0.50), мої скіни — при кожному оновленні.
    Так база не роздувається: інакше було б 3 млн рядків на добу.
    """
    my_names = {r[0] for r in conn.execute("SELECT DISTINCT market_hash_name FROM my_items")}
    last_full = conn.execute(
        "SELECT value FROM settings WHERE key = ?", (f"snapshot_full_{source}",)).fetchone()
    full = not last_full or ts - float(last_full["value"]) >= SNAPSHOT_EVERY

    batch = []
    for r in rows:
        price = r.get("price")
        if price is None:
            continue
        name = r["market_hash_name"]
        if name in my_names or (full and price >= SNAPSHOT_MIN_PRICE):
            batch.append((name, price, r.get("median_24h"), r.get("volume_24h"), ts, source))
    conn.executemany(
        "INSERT INTO price_snapshots(market_hash_name, price, median_24h, volume_24h, ts, source) "
        "VALUES(?, ?, ?, ?, ?, ?)", batch)
    if full:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (f"snapshot_full_{source}", str(ts)))


def save_market_data(rows, ts=None):
    """Зберегти дані Skinport (rows — з api.skinport.merge_market_data())."""
    ts = int(ts or time.time())
    with closing(connect()) as conn:
        with conn:  # транзакція: або все збережеться, або нічого
            _upsert_items(conn, rows)
            conn.executemany(
                """
                INSERT INTO market_stats(
                    market_hash_name, min_price, suggested_price, median_price, quantity,
                    median_24h, median_7d, median_30d, median_90d,
                    volume_24h, volume_7d, volume_30d, volume_90d, updated_at,
                    min_24h, max_24h, avg_24h, min_7d, max_7d, avg_7d,
                    min_30d, max_30d, avg_30d, min_90d, max_90d, avg_90d)
                VALUES(
                    :market_hash_name, :min_price, :suggested_price, :median_price, :quantity,
                    :median_24h, :median_7d, :median_30d, :median_90d,
                    :volume_24h, :volume_7d, :volume_30d, :volume_90d, :ts,
                    :min_24h, :max_24h, :avg_24h, :min_7d, :max_7d, :avg_7d,
                    :min_30d, :max_30d, :avg_30d, :min_90d, :max_90d, :avg_90d)
                ON CONFLICT(market_hash_name) DO UPDATE SET
                    min_price = excluded.min_price,
                    suggested_price = excluded.suggested_price,
                    median_price = excluded.median_price,
                    quantity = excluded.quantity,
                    median_24h = excluded.median_24h,
                    median_7d = excluded.median_7d,
                    median_30d = excluded.median_30d,
                    median_90d = excluded.median_90d,
                    volume_24h = excluded.volume_24h,
                    volume_7d = excluded.volume_7d,
                    volume_30d = excluded.volume_30d,
                    volume_90d = excluded.volume_90d,
                    updated_at = excluded.updated_at,
                    min_24h = excluded.min_24h, max_24h = excluded.max_24h, avg_24h = excluded.avg_24h,
                    min_7d = excluded.min_7d, max_7d = excluded.max_7d, avg_7d = excluded.avg_7d,
                    min_30d = excluded.min_30d, max_30d = excluded.max_30d, avg_30d = excluded.avg_30d,
                    min_90d = excluded.min_90d, max_90d = excluded.max_90d, avg_90d = excluded.avg_90d
                """,
                [{**{k: None for k in ("min_24h", "max_24h", "avg_24h", "min_7d", "max_7d",
                                       "avg_7d", "min_30d", "max_30d", "avg_30d", "min_90d",
                                       "max_90d", "avg_90d")}, **r, "ts": ts} for r in rows],
            )
            _save_snapshots(conn, "skinport", rows, ts)
    return len(rows)


def save_csgo_data(rows, ts=None):
    """Зберегти дані Market.CSGO (rows — з api.csgomarket.fetch_prices())."""
    ts = int(ts or time.time())
    with closing(connect()) as conn:
        with conn:
            _upsert_items(conn, rows)
            conn.executemany(
                """
                INSERT INTO csgo_stats(market_hash_name, price, offers, updated_at)
                VALUES(:market_hash_name, :price, :offers, :ts)
                ON CONFLICT(market_hash_name) DO UPDATE SET
                    price = excluded.price, offers = excluded.offers,
                    updated_at = excluded.updated_at
                """,
                [dict(r, ts=ts) for r in rows],
            )
            # Предмети, яких більше немає в продажу на Market.CSGO, — без ціни
            names = {r["market_hash_name"] for r in rows}
            stale = [(n,) for (n,) in conn.execute("SELECT market_hash_name FROM csgo_stats")
                     if n not in names]
            conn.executemany("UPDATE csgo_stats SET price = NULL, offers = 0 WHERE market_hash_name = ?",
                             stale)
            _save_snapshots(conn, "csgomarket", rows, ts)
    return len(rows)


def prune_snapshots():
    """Старші за 3 дні знімки проріджуються до одного на день для кожного предмета."""
    last = get_setting("snapshot_prune_ts")
    if last and time.time() - float(last) < DAY:
        return
    cutoff = int(time.time()) - KEEP_DETAILED_DAYS * DAY
    with closing(connect()) as conn:
        with conn:
            conn.execute(
                """
                DELETE FROM price_snapshots
                WHERE ts < ? AND id NOT IN (
                    SELECT MIN(id) FROM price_snapshots WHERE ts < ?
                    GROUP BY source, market_hash_name, ts / 86400)
                """,
                (cutoff, cutoff),
            )
            # Інші маркети: усе, що старше 35 днів, крім моїх скінів (щоб база не роздувалась)
            live = ",".join("?" * len(LIVE_MARKETS))
            conn.execute(
                f"""
                DELETE FROM price_snapshots
                WHERE source NOT IN ({live}) AND ts < ?
                  AND market_hash_name NOT IN (SELECT market_hash_name FROM my_items)
                """,
                (*LIVE_MARKETS, int(time.time()) - EXTRA_KEEP_DAYS * DAY),
            )
    set_setting("snapshot_prune_ts", time.time())


# ---------------------------------------------------------------- допоміжне

def percent_change(new, old):
    """Зміна у відсотках від old до new (None, якщо порахувати неможливо)."""
    if new is None or old is None or old <= 0:
        return None
    return (new - old) * 100.0 / old


def count_rows(table):
    """Кількість рядків у таблиці (для перевірки)."""
    allowed = {"items", "price_snapshots", "market_stats", "csgo_stats", "my_items",
               "portfolio_snapshots", "settings", "market_prices"}
    if table not in allowed:
        raise ValueError(f"Невідома таблиця: {table}")
    with closing(connect()) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def get_categories():
    """Список типів предметів, які є в базі (для фільтра)."""
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT DISTINCT category FROM items WHERE category IS NOT NULL ORDER BY category"
        ).fetchall()
    return [r["category"] for r in rows]


def _baseline_prices(conn, source, seconds, now=None, slack=None):
    """Ціна кожного предмета з власного знімка, зробленого щонайменше `seconds` тому.

    Береться найсвіжіший такий знімок, але не старший за період + 25%
    (щоб для "24 год" не порівнювати з ціною тижневої давнини).
    """
    now = now or time.time()
    target = now - seconds
    oldest = target - (slack if slack is not None else max(seconds * 0.25, 3 * 3600))
    rows = conn.execute(
        """
        SELECT p.market_hash_name, p.price
        FROM price_snapshots p
        JOIN (SELECT market_hash_name, MAX(ts) AS mts FROM price_snapshots
              WHERE source = ? AND ts <= ? AND ts >= ?
              GROUP BY market_hash_name) b
          ON b.market_hash_name = p.market_hash_name AND b.mts = p.ts
        WHERE p.source = ?
        """,
        (source, target, oldest, source),
    ).fetchall()
    return {r["market_hash_name"]: r["price"] for r in rows}


def history_span(source):
    """Скільки секунд власної історії є для маркету."""
    with closing(connect()) as conn:
        row = conn.execute("SELECT MIN(ts) AS t FROM price_snapshots WHERE source = ?",
                           (source,)).fetchone()
    return time.time() - row["t"] if row and row["t"] else 0


# ---------------------------------------------------------------- вкладка "Ринок"

def _oldest_in_period(conn, source, seconds, now=None, min_age=20 * 60):
    """Найстаріший знімок кожного предмета в межах періоду: {назва: (ціна, час)}.

    Потрібен, коли повного періоду історії ще немає: тоді зміна рахується за стільки,
    скільки є (наприклад, за 3 год замість 24 год). Знімки, молодші за min_age, не беремо.
    """
    now = now or time.time()
    rows = conn.execute(
        """
        SELECT p.market_hash_name, p.price, p.ts
        FROM price_snapshots p
        JOIN (SELECT market_hash_name, MIN(ts) AS mts FROM price_snapshots
              WHERE source = ? AND ts >= ? AND ts <= ?
              GROUP BY market_hash_name) b
          ON b.market_hash_name = p.market_hash_name AND b.mts = p.ts
        WHERE p.source = ?
        """,
        (source, now - seconds, now - min_age, source),
    ).fetchall()
    return {r["market_hash_name"]: (r["price"], r["ts"]) for r in rows}


TRACK_MIN_PRICE_KEY = "track_min_price"   # дешевші скіни — сірі внизу, у змінах не враховуються


def track_min_price():
    try:
        return float(get_setting(TRACK_MIN_PRICE_KEY, 0.30))
    except ValueError:
        return 0.30


def get_market_rows(market="skinport", fallback=True):
    """Усі предмети маркету зі зміною ціни у відсотках.

    Skinport: зміни рахуються з історії продажів Skinport
      (24 год = медіана за добу проти медіани за 7 днів; 7 днів = 7 д проти 30 д; 30 днів = 30 д проти 90 д).
    Market.CSGO: історії продажів немає, тому зміни рахуються з власних знімків
      (ціна зараз проти ціни 24 год / 7 / 30 днів тому). Поки знімків мало — "—".
    Кожен рядок: market_hash_name, category, item_page, price, change_24h, change_7d, change_30d,
    volume_24h (продажі, лише Skinport), quantity (пропозиції).
    """
    with closing(connect()) as conn:
        if market != "skinport":
            if market == "csgomarket":
                rows = conn.execute(
                    """
                    SELECT i.market_hash_name, i.category, i.item_page, c.price,
                           NULL AS volume_24h, c.offers AS quantity, mp.buy_order
                    FROM csgo_stats c
                    JOIN items i ON i.market_hash_name = c.market_hash_name
                    LEFT JOIN market_prices mp
                      ON mp.source = 'csgomarket' AND mp.market_hash_name = c.market_hash_name
                    WHERE c.price IS NOT NULL
                    """
                ).fetchall()
                slack = None
            else:
                rows = conn.execute(
                    """
                    SELECT i.market_hash_name, i.category, i.item_page, mp.price,
                           NULL AS volume_24h, mp.offers AS quantity, mp.buy_order
                    FROM market_prices mp
                    JOIN items i ON i.market_hash_name = mp.market_hash_name
                    WHERE mp.source = ? AND mp.price IS NOT NULL
                    """,
                    (market,),
                ).fetchall()
                slack = 30 * 3600   # для цих маркетів у базі знімки раз на день
            periods = (("24h", DAY), ("7d", 7 * DAY), ("30d", 30 * DAY))
            bases = {key: _baseline_prices(conn, market, sec, slack=slack) for key, sec in periods}
            oldest = ({key: _oldest_in_period(conn, market, sec) for key, sec in periods}
                      if fallback else {})
            now = time.time()
            result = []
            for r in rows:
                item = dict(r)
                name = r["market_hash_name"]
                for key, sec in periods:
                    before = bases[key].get(name)
                    span = sec
                    if before is None and fallback:   # повної історії ще немає — за скільки є
                        found = oldest[key].get(name)
                        if found:
                            before, span = found[0], now - found[1]
                    item[f"before_{key}"] = before
                    item[f"after_{key}"] = r["price"]
                    item[f"span_{key}"] = span if before is not None else None
                    item[f"change_{key}"] = percent_change(r["price"], before)
                result.append(item)
            return result

        rows = conn.execute(
            """
            SELECT i.market_hash_name, i.category, i.item_page,
                   COALESCE(s.min_price, s.suggested_price) AS price,
                   s.median_24h, s.median_7d, s.median_30d, s.median_90d,
                   s.volume_24h, s.volume_7d, s.quantity, NULL AS buy_order
            FROM market_stats s
            JOIN items i ON i.market_hash_name = s.market_hash_name
            """
        ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        # Skinport: медіана продажів за коротший період проти медіани за довший
        for key, now_col, before_col in (("24h", "median_24h", "median_7d"),
                                         ("7d", "median_7d", "median_30d"),
                                         ("30d", "median_30d", "median_90d")):
            item[f"before_{key}"] = r[before_col]
            item[f"after_{key}"] = r[now_col]
            item[f"span_{key}"] = None
            item[f"change_{key}"] = percent_change(r[now_col], r[before_col])
        result.append(item)
    return result


# ---------------------------------------------------------------- вкладка "Топ рухів"

def get_top_movers(period="24h", min_price=1.0, min_volume=5, limit=10, rising=True,
                   market="skinport"):
    """Предмети, що найбільше виросли (rising=True) або впали (rising=False) за період.

    Skinport: медіана 24 год проти 7 днів ("24h") або 7 днів проти 30 днів ("7d"),
              min_volume — мінімум продажів за цей період.
    Market.CSGO: ціна зараз проти ціни з власного знімка 24 год / 7 днів тому,
              min_volume — мінімум пропозицій на продаж.
    Кожен рядок: market_hash_name, category, item_page, price_now, price_before, volume, change_pct.
    """
    if period not in ("24h", "7d"):
        raise ValueError("period має бути '24h' або '7d'")

    if market != "skinport":
        result = []
        for r in get_market_rows(market, fallback=False):   # у топі — лише повний період
            change = r[f"change_{period}"]
            if change is None or r["price"] < min_price or (r["quantity"] or 0) < min_volume:
                continue
            if (rising and change <= 0) or (not rising and change >= 0):
                continue
            result.append({"market_hash_name": r["market_hash_name"], "category": r["category"],
                           "item_page": r["item_page"], "price_now": r["price"],
                           "price_before": r[f"before_{period}"], "volume": r["quantity"] or 0,
                           "change_pct": change})
        result.sort(key=lambda x: x["change_pct"], reverse=rising)
        return result[:limit]

    now_col, before_col, volume_col = {
        "24h": ("s.median_24h", "s.median_7d", "s.volume_24h"),
        "7d": ("s.median_7d", "s.median_30d", "s.volume_7d"),
    }[period]
    order = "DESC" if rising else "ASC"
    sign = ">" if rising else "<"
    with closing(connect()) as conn:
        rows = conn.execute(
            f"""
            SELECT i.market_hash_name, i.category, i.item_page,
                   {now_col} AS price_now, {before_col} AS price_before,
                   COALESCE({volume_col}, 0) AS volume,
                   ({now_col} - {before_col}) * 100.0 / {before_col} AS change_pct
            FROM market_stats s
            JOIN items i ON i.market_hash_name = s.market_hash_name
            WHERE {now_col} IS NOT NULL
              AND {before_col} IS NOT NULL AND {before_col} > 0
              AND {now_col} >= ?
              AND COALESCE({volume_col}, 0) >= ?
              AND {now_col} {sign} {before_col}
            ORDER BY change_pct {order}
            LIMIT ?
            """,
            (min_price, min_volume, limit),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- "Мої скіни"

def search_item_names(text, limit=50):
    """Пошук предметів за назвою (для ручного додавання). Кожне слово має бути в назві."""
    words = (text or "").lower().split()
    if not words:
        return []
    where = " AND ".join("LOWER(i.market_hash_name) LIKE ?" for _ in words)
    params = [f"%{w}%" for w in words] + [limit]
    with closing(connect()) as conn:
        rows = conn.execute(
            f"""
            SELECT i.market_hash_name,
                   COALESCE(s.min_price, s.suggested_price) AS price, c.price AS csgo_price
            FROM items i
            LEFT JOIN market_stats s ON s.market_hash_name = i.market_hash_name
            LEFT JOIN csgo_stats c ON c.market_hash_name = i.market_hash_name
            WHERE {where}
            ORDER BY COALESCE(s.volume_30d, 0) DESC, COALESCE(c.offers, 0) DESC, i.market_hash_name
            LIMIT ?
            """,
            params,
        ).fetchall()
    return [dict(r) for r in rows]


def _ensure_item(conn, name, icon_url=None):
    """Додати предмет у таблицю items, якщо його там немає; запам'ятати картинку зі Steam."""
    from api.skinport import detect_category  # тут, щоб не було циклічного імпорту
    conn.execute(
        """
        INSERT INTO items(market_hash_name, icon_url, category) VALUES(?, ?, ?)
        ON CONFLICT(market_hash_name) DO UPDATE SET
            icon_url = COALESCE(excluded.icon_url, items.icon_url)
        """,
        (name, icon_url, detect_category(name)),
    )


ASSETS_STARTED_KEY = "assets_tracking_started"
LAST_INVENTORY_KEY = "inventory_last_load"
LATE_AFTER = 2 * DAY     # якщо інвентар не завантажувався довше — дата «побачили» неточна
ASSET_FORGET = 60 * DAY  # предмети, яких немає в інвентарі 60 днів, забуваємо


def replace_steam_items(inventory):
    """Замінити предмети зі Steam новим списком.

    Ціни купівлі, які ви вже вписали, зберігаються (за назвою предмета).
    Предмети, додані вручну, не чіпаються.
    Кожен предмет (assetid) запам'ятовується окремо — так видно, коли він з'явився в інвентарі.
    """
    now = int(time.time())
    started = get_setting(ASSETS_STARTED_KEY)
    last_load = float(get_setting(LAST_INVENTORY_KEY) or 0)
    late = bool(started) and now - last_load > LATE_AFTER
    with closing(connect()) as conn:
        with conn:
            old = conn.execute(
                "SELECT market_hash_name, buy_price, added_at FROM my_items WHERE source = 'steam'"
            ).fetchall()
            old_by_name = {r["market_hash_name"]: r for r in old}
            known = {r["assetid"]: dict(r) for r in conn.execute("SELECT * FROM item_assets")}
            conn.execute("DELETE FROM my_items WHERE source = 'steam'")
            for entry in inventory:
                name = entry["market_hash_name"]
                _ensure_item(conn, name, entry.get("icon_url"))
                previous = old_by_name.get(name)
                conn.execute(
                    """
                    INSERT INTO my_items(market_hash_name, quantity, buy_price, added_at, source)
                    VALUES(?, ?, ?, ?, 'steam')
                    """,
                    (name, entry["quantity"],
                     previous["buy_price"] if previous else None,
                     previous["added_at"] if previous else now),
                )
                for asset in entry.get("assets") or []:
                    assetid, hint = asset["assetid"], asset.get("hint")
                    row = known.get(assetid)
                    if row is None:
                        if hint:
                            acquired, source = hint, "steam_lock"
                        elif not started:
                            acquired, source = None, "unknown"      # перше завантаження
                        elif late:
                            acquired, source = now, "seen_late"
                        else:
                            acquired, source = now, "seen"
                        conn.execute("INSERT INTO item_assets VALUES(?, ?, ?, ?, ?, ?)",
                                     (assetid, name, now, now, acquired, source))
                    else:
                        conn.execute("UPDATE item_assets SET last_seen = ? WHERE assetid = ?",
                                     (now, assetid))
                        if hint and row["acquired_source"] in ("unknown", "seen_late"):
                            conn.execute("UPDATE item_assets SET acquired_at = ?, acquired_source = "
                                         "'steam_lock' WHERE assetid = ?", (hint, assetid))
            conn.execute("DELETE FROM item_assets WHERE last_seen < ?", (now - ASSET_FORGET,))
    set_setting(ASSETS_STARTED_KEY, now if not started else started)
    set_setting(LAST_INVENTORY_KEY, now)
    return len(inventory)


def _current_assets(conn):
    """Предмети, які були в останньому завантаженому інвентарі."""
    last = conn.execute("SELECT MAX(last_seen) AS t FROM item_assets").fetchone()["t"]
    if not last:
        return []
    return [dict(r) for r in conn.execute(
        "SELECT * FROM item_assets WHERE last_seen >= ? ORDER BY market_hash_name, first_seen",
        (last - 3600,))]


def get_undated_assets():
    """Назва -> скільки предметів без точної дати отримання (для «Історії інвентаря» Steam)."""
    with closing(connect()) as conn:
        assets = _current_assets(conn)
    result = {}
    for a in assets:
        if a["acquired_source"] in ("unknown", "seen_late"):
            result[a["market_hash_name"]] = result.get(a["market_hash_name"], 0) + 1
    return result


def apply_history_events(events):
    """Розставити дати з «Історії інвентаря» (список (час, назва), новіші спершу).

    Для кожної назви беремо стільки останніх «+», скільки таких предметів зараз є.
    Події, що вже відповідають предметам з відомою датою, пропускаємо.
    """
    by_name = {}
    for ts, name in events:
        by_name.setdefault(name, []).append(ts)
    updated = 0
    with closing(connect()) as conn:
        with conn:
            assets = _current_assets(conn)
            groups = {}
            for a in assets:
                groups.setdefault(a["market_hash_name"], []).append(a)
            for name, items in groups.items():
                times = sorted(by_name.get(name, []), reverse=True)[:len(items)]
                if not times:
                    continue
                undated = [a for a in items if a["acquired_source"] in ("unknown", "seen_late")]
                if not undated:
                    continue
                for a in items:          # події, що вже «зайняті» предметами з відомою датою
                    if a in undated or not a["acquired_at"]:
                        continue
                    close = [t for t in times if abs(t - a["acquired_at"]) <= 3 * DAY]
                    if close:
                        times.remove(min(close, key=lambda t: abs(t - a["acquired_at"])))
                # новіші предмети (пізніше побачені) отримують новіші дати
                undated.sort(key=lambda a: -a["first_seen"])
                for a, ts in zip(undated, times):
                    if a["acquired_source"] == "seen_late" and ts > a["first_seen"]:
                        continue
                    conn.execute("UPDATE item_assets SET acquired_at = ?, acquired_source = 'history' "
                                 "WHERE assetid = ?", (ts, a["assetid"]))
                    updated += 1
    return updated


def set_acquired_date(item_id, ts):
    """Вписати дату отримання вручну (для всіх таких предметів у рядку)."""
    with closing(connect()) as conn:
        with conn:
            row = conn.execute("SELECT market_hash_name, source FROM my_items WHERE id = ?",
                               (item_id,)).fetchone()
            if not row:
                return
            if row["source"] == "manual":
                conn.execute("UPDATE my_items SET added_at = ? WHERE id = ?", (int(ts), item_id))
            else:
                conn.execute("UPDATE item_assets SET acquired_at = ?, acquired_source = 'manual' "
                             "WHERE market_hash_name = ?", (int(ts), row["market_hash_name"]))


def get_ext_history_any(source, name):
    """Збережена історія CSFloat / DMarket будь-якої давності (або [])."""
    import json
    with closing(connect()) as conn:
        row = conn.execute("SELECT data FROM ext_history WHERE source = ? AND market_hash_name = ?",
                           (source, name)).fetchone()
    if not row:
        return []
    # у базі точки (час, ціна, кількість продажів) — тут потрібні лише час і ціна
    return [(p[0], p[1]) for p in json.loads(row["data"]) if len(p) >= 2]


def price_at(conn, name, ts, market):
    """Ціна предмета на певну дату: (ціна, звідки) або (None, None).

    Спершу — власні знімки вибраного маркету (±2 дні), потім інших маркетів,
    потім середня ціна продажів CSFloat за той день (історія з 2020 року).
    """
    window = 2 * DAY
    for where, args, label in (("source = ?", (market,), MARKETS.get(market, market)),
                               ("1 = 1", (), "знімки інших маркетів")):
        row = conn.execute(
            f"SELECT price FROM price_snapshots WHERE market_hash_name = ? AND {where} "
            "AND price IS NOT NULL AND ts BETWEEN ? AND ? ORDER BY ABS(ts - ?) LIMIT 1",
            (name, *args, ts - window, ts + window, ts)).fetchone()
        if row:
            return row["price"], label
    best = None
    for point_ts, price in get_ext_history_any("csfloat", name):
        if price is None:
            continue
        gap = abs(point_ts - ts)
        if gap <= 4 * DAY and (best is None or gap < best[0]):
            best = (gap, price)
    if best:
        return best[1], "CSFloat, середня ціна продажів того дня"
    return None, None


def names_without_acquired_price(market):
    """Назви моїх предметів з відомою датою отримання, для яких ще немає ціни на ту дату."""
    result = []
    for item in get_my_items(market):
        if item.get("held_since") and item.get("since_before") is None and not item.get("junk"):
            result.append(item["market_hash_name"])
    return result


def get_sparklines(names, market, days=30, points=40):
    """Безпечна обгортка: міні-графіки не повинні ламати запуск програми."""
    try:
        return _get_sparklines(names, market, days, points)
    except Exception as error:  # noqa: BLE001
        print(f"[спарклайни] помилка: {error}")
        return {}


def _get_sparklines(names, market, days=30, points=40):
    """Назва -> список цін для міні-графіка (останні days днів, не більше points точок).

    Якщо власних знімків мало — береться історія CSFloat (якщо вже завантажена).
    """
    since = int(time.time()) - days * DAY
    result = {}
    names = list(names)
    with closing(connect()) as conn:
        for start in range(0, len(names), 400):
            chunk = names[start:start + 400]
            marks = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"SELECT market_hash_name, ts, price FROM price_snapshots WHERE source = ? "
                f"AND market_hash_name IN ({marks}) AND ts >= ? AND price IS NOT NULL ORDER BY ts",
                (market, *chunk, since)).fetchall()
            for r in rows:
                result.setdefault(r["market_hash_name"], []).append((r["ts"], r["price"]))
    out = {}
    for name in names:
        series = result.get(name) or []
        if len(series) < 3 or series[-1][0] - series[0][0] < 2 * DAY:
            ext = [p for p in get_ext_history_any("csfloat", name) if p[0] >= since and p[1]]
            if len(ext) >= 3:
                series = ext
        if len(series) < 2:
            continue
        # рівномірно проріджуємо до points точок (по часу)
        first, last = series[0][0], series[-1][0]
        step = max((last - first) / points, 1)
        buckets = {}
        for ts, price in series:
            buckets[int((ts - first) / step)] = price
        out[name] = [buckets[k] for k in sorted(buckets)]
    return out


def get_icon_urls():
    """Назва -> icon_url для всіх предметів, у яких є картинка."""
    with closing(connect()) as conn:
        return {r[0]: r[1] for r in conn.execute(
            "SELECT market_hash_name, icon_url FROM items WHERE icon_url IS NOT NULL AND icon_url != ''")}


def import_images(payload):
    """Картинки з GitHub-збирача: заповнити icon_url тим предметам, у яких його ще немає."""
    images = payload.get("items") or {}
    with closing(connect()) as conn:
        with conn:
            missing = [r[0] for r in conn.execute(
                "SELECT market_hash_name FROM items WHERE icon_url IS NULL OR icon_url = ''")]
            rows = []
            for name in missing:
                key = image_key(name, images)
                if key:
                    rows.append((key, name))
            conn.executemany("UPDATE items SET icon_url = ? WHERE market_hash_name = ?", rows)
    return len(rows)


def image_key(name, images):
    """Знайти картинку для назви: точний збіг або та сама модель без StatTrak / Souvenir / фази."""
    if name in images:
        return images[name]
    simple = name.replace("StatTrak™ ", "").replace("Souvenir ", "")
    if simple in images:
        return images[simple]
    import re
    simple = re.sub(r" Phase \d| (Ruby|Sapphire|Black Pearl|Emerald)(?= \()", "", simple)
    if simple in images:
        return images[simple]
    base = re.sub(r" \((Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)\)$", "", simple)
    for wear in ("Factory New", "Minimal Wear", "Field-Tested", "Well-Worn", "Battle-Scarred"):
        if f"{base} ({wear})" in images:
            return images[f"{base} ({wear})"]
    return images.get(base)


# ---------------------------------------------------------------- опис предметів (рідкість, колекція…)

IMAGES_FILE = os.path.join(DATA_DIR, "images.json.gz")   # з GitHub-збирача: картинки + опис
WEARS = ("Factory New", "Minimal Wear", "Field-Tested", "Well-Worn", "Battle-Scarred")
WEAR_UA = {"Factory New": "Прямо з заводу", "Minimal Wear": "Після мін. використання",
           "Field-Tested": "Після польових", "Well-Worn": "Поношене", "Battle-Scarred": "Закалене в боях"}
WEAR_SHORT = {"Factory New": "FN", "Minimal Wear": "MW", "Field-Tested": "FT", "Well-Worn": "WW",
              "Battle-Scarred": "BS"}
WEAR_FLOATS = {"Factory New": (0.0, 0.07), "Minimal Wear": (0.07, 0.15), "Field-Tested": (0.15, 0.38),
               "Well-Worn": (0.38, 0.45), "Battle-Scarred": (0.45, 1.0)}
RARITY_UA = {
    "Consumer Grade": "Ширвжиток", "Industrial Grade": "Промислова", "Mil-Spec Grade": "Армійська",
    "Restricted": "Заборонена", "Classified": "Засекречена", "Covert": "Таємна",
    "Contraband": "Контрабанда", "Extraordinary": "Надзвичайна", "Base Grade": "Базова",
    "High Grade": "Висока", "Remarkable": "Чудова", "Exotic": "Екзотична", "Default": "Звичайна",
    "Distinguished": "Відзначена", "Exceptional": "Виняткова", "Superior": "Чудова", "Master": "Майстерна",
}
TYPE_UA = {
    "Pistols": "Пістолет", "Rifles": "Гвинтівка", "SMGs": "Пістолет-кулемет", "Heavy": "Важка зброя",
    "Knives": "Ніж", "Gloves": "Рукавички", "Sticker": "Наліпка", "Container": "Кейс / капсула",
    "Agent": "Агент", "Charm": "Брелок", "Graffiti": "Графіті", "Collectible": "Колекційний",
    "Music Kit": "Набір музики", "Patch": "Нашивка", "Key": "Ключ", "Souvenir Highlight": "Хайлайт",
    "Equipment": "Спорядження",
}
_META = None
_META_LOCK = __import__("threading").Lock()
_WEAR_RE = re.compile(r" \((Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)\)$")


def load_meta(force=False):
    """Опис предметів з images.json.gz (кешується в пам'яті; ~0.2 с при першому виклику)."""
    global _META
    with _META_LOCK:
        if _META is not None and not force:
            return _META
        meta = {"items": {}, "rarities": [], "types": [], "weapons": [], "collections": []}
        meta["crates"] = {}
        try:
            import gzip
            import json
            with gzip.open(IMAGES_FILE, "rt", encoding="utf-8") as f:
                payload = json.load(f)
            for key in meta:
                if key == "items":
                    meta["items"] = payload.get("meta") or {}
                else:
                    meta[key] = payload.get(key) or []
            meta["crates"] = payload.get("crates") or {}
        except (OSError, ValueError):
            pass
        _META = meta
        return meta


def _meta_row(name):
    items = load_meta()["items"]
    row = items.get(name)
    if row is None:
        simple = name.replace("StatTrak™ ", "").replace("Souvenir ", "")
        row = items.get(simple)
        if row is None:
            simple = re.sub(r" Phase \d| (Ruby|Sapphire|Black Pearl|Emerald)(?= \()", "", simple)
            row = items.get(simple)
            if row is None:
                base = _WEAR_RE.sub("", simple)
                row = next((items[f"{base} ({w})"] for w in WEARS if f"{base} ({w})" in items),
                           items.get(base))
    return row


def _table(key, index):
    values = load_meta()[key]
    return values[index] if index is not None and 0 <= index < len(values) else None


def rarity_color(name):
    """Колір рідкості предмета (#rrggbb) або None."""
    if not name:
        return None
    row = _meta_row(name)
    rarity = _table("rarities", row[0]) if row else None
    return rarity.split("|", 1)[1] if rarity and "|" in rarity else None


def rarity_colors(names):
    """Назва -> колір рідкості (для таблиць)."""
    result = {}
    for name in names:
        color = rarity_color(name)
        if color:
            result[name] = color
    return result


def split_name(name):
    """('StatTrak™ ' / 'Souvenir ' / '★ StatTrak™ ' / '', назва без префікса і зносу, знос або None)."""
    prefix = ""
    rest = name
    star = rest.startswith("★ ")
    if star:
        rest = rest[2:]
    for p in ("StatTrak™ ", "Souvenir "):
        if rest.startswith(p):
            prefix = p
            rest = rest[len(p):]
    match = _WEAR_RE.search(rest)
    wear = match.group(1) if match else None
    base = _WEAR_RE.sub("", rest)
    return ("★ " if star else ""), prefix, base, wear


def get_item_meta(name):
    """Опис предмета українською: рідкість, колір, тип, зброя, колекція, float, знос, StatTrak/Souvenir."""
    star, prefix, base, wear = split_name(name)
    row = _meta_row(name)
    info = {"wear": wear, "wear_ua": WEAR_UA.get(wear), "stattrak": prefix == "StatTrak™ ",
            "souvenir": prefix == "Souvenir ", "rarity": None, "rarity_ua": None, "rarity_color": None,
            "type": None, "type_ua": None, "weapon": None, "collection": None,
            "min_float": None, "max_float": None}
    if row:
        rarity = _table("rarities", row[0])
        if rarity and "|" in rarity:
            info["rarity"], info["rarity_color"] = rarity.split("|", 1)
            info["rarity_ua"] = RARITY_UA.get(info["rarity"], info["rarity"])
        info["type"] = _table("types", row[1])
        info["type_ua"] = TYPE_UA.get(info["type"], info["type"])
        info["weapon"] = _table("weapons", row[2])
        info["min_float"], info["max_float"] = row[3], row[4]
        info["collection"] = _table("collections", row[5])
    return info


def _best_prices(conn, names):
    """Назва -> (найнижча ціна купівлі серед усіх маркетів, пропозицій на всіх маркетах разом)."""
    names = list(dict.fromkeys(names))
    if not names:
        return {}
    marks = ",".join("?" * len(names))
    per = {}      # назва -> {маркет: (ціна, пропозицій)}
    queries = [
        ("", f"SELECT source AS s, market_hash_name AS n, price AS p, offers AS o FROM market_prices "
             f"WHERE market_hash_name IN ({marks}) AND price > 0"),
        ("skinport", f"SELECT market_hash_name AS n, min_price AS p, quantity AS o FROM market_stats "
                     f"WHERE market_hash_name IN ({marks}) AND min_price > 0"),
        ("csgomarket", f"SELECT market_hash_name AS n, price AS p, offers AS o FROM csgo_stats "
                       f"WHERE market_hash_name IN ({marks}) AND price > 0"),
    ]
    for source, query in queries:
        for r in conn.execute(query, names):
            per.setdefault(r["n"], {})[source or r["s"]] = (r["p"], r["o"] or 0)
    return {n: (min(p for p, _ in m.values()), sum(o for _, o in m.values())) for n, m in per.items()}


def get_wear_variants(name):
    """Усі якості (FN…BS) цього скіна з найнижчою ціною і кількістю пропозицій.

    Повертає (список [{wear, short, ua, name, price, offers, current}], список варіантів
    [{label, name}] — Звичайний / StatTrak™ / Souvenir у тій самій якості).
    """
    star, prefix, base, wear = split_name(name)
    wears = []
    if wear:
        candidates = {w: f"{star}{prefix}{base} ({w})" for w in WEARS}
    else:
        candidates = {}
    kinds = {"": "Звичайний", "StatTrak™ ": "StatTrak™", "Souvenir ": "Сувенірний"}
    kind_names = {k: f"{star}{k}{base}" + (f" ({wear})" if wear else "") for k in kinds}
    with closing(connect()) as conn:
        prices = _best_prices(conn, list(candidates.values()) + list(kind_names.values()))
        known = {r[0] for r in conn.execute(
            f"SELECT market_hash_name FROM items WHERE market_hash_name IN "
            f"({','.join('?' * len(kind_names))})", list(kind_names.values()))}
    for w, full in candidates.items():
        price, offers = prices.get(full, (None, 0))
        wears.append({"wear": w, "short": WEAR_SHORT[w], "ua": WEAR_UA[w], "name": full,
                      "price": price, "offers": offers, "current": full == name})
    variants = []
    for k, label in kinds.items():
        full = kind_names[k]
        if full == name or full in known or full in prices:
            variants.append({"label": label, "name": full, "current": full == name,
                             "price": prices.get(full, (None, 0))[0]})
    if len(variants) < 2:
        variants = []
    return wears, variants


def add_manual_item(name, quantity, buy_price=None):
    with closing(connect()) as conn:
        with conn:
            _ensure_item(conn, name)
            conn.execute(
                """
                INSERT INTO my_items(market_hash_name, quantity, buy_price, added_at, source)
                VALUES(?, ?, ?, ?, 'manual')
                """,
                (name, int(quantity), buy_price, int(time.time())),
            )


def update_my_item(item_id, quantity=None, buy_price=None, clear_buy_price=False):
    with closing(connect()) as conn:
        with conn:
            if quantity is not None:
                conn.execute("UPDATE my_items SET quantity = ? WHERE id = ?", (int(quantity), item_id))
            if clear_buy_price:
                conn.execute("UPDATE my_items SET buy_price = NULL WHERE id = ?", (item_id,))
            elif buy_price is not None:
                conn.execute("UPDATE my_items SET buy_price = ? WHERE id = ?", (buy_price, item_id))


def delete_my_item(item_id):
    with closing(connect()) as conn:
        with conn:
            conn.execute("DELETE FROM my_items WHERE id = ?", (item_id,))


def get_my_items(market="skinport"):
    """Мої предмети з цінами вибраного маркету, змінами та прибутком."""
    with closing(connect()) as conn:
        mine = conn.execute(
            """
            SELECT m.id, m.market_hash_name, m.quantity, m.buy_price, m.added_at, m.source,
                   i.icon_url, i.item_page, i.category
            FROM my_items m
            LEFT JOIN items i ON i.market_hash_name = m.market_hash_name
            """
        ).fetchall()
    market_rows = {r["market_hash_name"]: r for r in get_market_rows(market)}
    best_sell = get_best_sell_prices({r["market_hash_name"] for r in mine})
    min_track = track_min_price()
    with closing(connect()) as conn:
        assets_by_name = {}
        for a in _current_assets(conn):
            assets_by_name.setdefault(a["market_hash_name"], []).append(a)
        price_cache = {}

        def price_then(name, ts):
            key = (name, int(ts // DAY))
            if key not in price_cache:
                price_cache[key] = price_at(conn, name, ts, market)
            return price_cache[key]

        held = {}
        for r in mine:
            held[r["id"]] = _held_info(r, assets_by_name.get(r["market_hash_name"], []), price_then)

    result = []
    for r in mine:
        item = dict(r)
        m = market_rows.get(r["market_hash_name"], {})
        price = m.get("price")
        qty = r["quantity"]
        item["price"] = price
        item["value"] = price * qty if price is not None else None
        for key in ("24h", "7d", "30d"):
            for prefix in ("change", "before", "after", "span"):
                item[f"{prefix}_{key}"] = m.get(f"{prefix}_{key}")
        # Дуже дешеві / без ціни — «сміття»: сірі внизу, у змінах і сповіщеннях не враховуються
        item["junk"] = price is None or price < min_track
        sell, sell_market = best_sell.get(r["market_hash_name"], (None, None))
        item["sell_now"] = sell              # найвищий ордер на купівлю серед усіх маркетів
        item["sell_now_market"] = sell_market
        item["sell_now_value"] = sell * qty if sell is not None else None
        item.update(held.get(r["id"], {}))
        if item.get("since_before") is not None and price is not None:
            item["since_after"] = price
            item["since_change"] = percent_change(price, item["since_before"])
        else:
            item["since_after"] = None
            item["since_change"] = None
        if price is not None and r["buy_price"]:
            item["profit"] = (price - r["buy_price"]) * qty
            item["profit_pct"] = percent_change(price, r["buy_price"])
        else:
            item["profit"] = None
            item["profit_pct"] = None
        result.append(item)
    result.sort(key=lambda x: (x["junk"], -(x["value"] or 0)))
    return result


def _held_info(row, assets, price_then):
    """Скільки предмет у вас і яка була ціна, коли ви його отримали.

    held_since  — дата отримання (найраніша, якщо однакових предметів кілька);
    held_exact  — чи дата точна (False — відомо лише, що предмет є «не пізніше ніж»);
    held_source — звідки дата; since_before — середня ціна за 1 шт. на дату отримання.
    """
    if row["source"] == "manual":
        dates = [(row["added_at"], "manual")]
    else:
        dates = [(a["acquired_at"] or a["first_seen"],
                  a["acquired_source"] if a["acquired_at"] else "unknown") for a in assets]
    if not dates:
        return {"held_since": None, "held_exact": False, "held_source": None,
                "since_before": None, "since_source": None, "held_count": 0}
    exact = all(src not in ("unknown", "seen_late") for _, src in dates)
    prices = []
    label = None
    for ts, src in dates:
        if row["buy_price"]:
            prices.append(row["buy_price"])
            label = "ваша ціна купівлі"
            continue
        price, where = price_then(row["market_hash_name"], ts)
        if price is not None:
            prices.append(price)
            label = label or where
    before = sum(prices) / len(prices) if prices and len(prices) == len(dates) else None
    sources = {src for _, src in dates}
    return {"held_since": min(ts for ts, _ in dates), "held_exact": exact,
            "held_source": sources.pop() if len(sources) == 1 else "mixed",
            "since_before": before, "since_source": label, "held_count": len(dates)}


def get_portfolio_summary(items):
    """Підсумок портфеля: вартість, зміни за день / тиждень / місяць, прибуток."""
    summary = {"value": 0.0, "count": 0, "no_price": 0, "invested": 0.0, "profit": 0.0,
               "sell_now": 0.0}
    sums = {"day": [0.0, 0.0], "week": [0.0, 0.0], "month": [0.0, 0.0]}
    keys = {"day": "change_24h", "week": "change_7d", "month": "change_30d"}
    for it in items:
        qty = it["quantity"]
        summary["count"] += qty
        summary["sell_now"] += it.get("sell_now_value") or 0.0
        if it["price"] is None:
            summary["no_price"] += qty
            continue
        summary["value"] += it["value"]
        if it.get("junk"):
            continue          # дешеві скіни не впливають на зміни і прибуток
        if it["buy_price"]:
            summary["invested"] += it["buy_price"] * qty
            summary["profit"] += it["profit"]
        for period, key in keys.items():
            change = it.get(key)
            if change is not None and change > -100:
                now_value = it["value"]
                sums[period][0] += now_value
                sums[period][1] += now_value / (1 + change / 100.0)
    for period, (now_sum, before_sum) in sums.items():
        summary[f"{period}_diff"] = now_sum - before_sum if before_sum else None
        summary[f"{period}_pct"] = percent_change(now_sum, before_sum) if before_sum else None
    summary["profit_pct"] = (percent_change(summary["invested"] + summary["profit"], summary["invested"])
                             if summary["invested"] else None)
    return summary


def save_portfolio_snapshot(ts=None, market="skinport"):
    """Зберегти поточну вартість портфеля за цінами маркету (якщо в портфелі щось є)."""
    summary = get_portfolio_summary(get_my_items(market))
    if summary["count"] == 0:
        return None
    with closing(connect()) as conn:
        with conn:
            conn.execute("INSERT INTO portfolio_snapshots(total_value, ts, source) VALUES(?, ?, ?)",
                         (summary["value"], int(ts or time.time()), market))
    return summary["value"]


def get_portfolio_snapshots(market="skinport"):
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT total_value, ts FROM portfolio_snapshots WHERE source = ? ORDER BY ts",
            (market,)).fetchall()
    return [(r["ts"], r["total_value"]) for r in rows]


def get_best_sell_prices(names):
    """Для кожної назви: (найвищий ордер на купівлю, маркет) серед усіх маркетів з ордерами."""
    names = list(names)
    result = {}
    if not names:
        return result
    with closing(connect()) as conn:
        for start in range(0, len(names), 500):
            chunk = names[start:start + 500]
            rows = conn.execute(
                f"""
                SELECT market_hash_name, source, buy_order FROM market_prices
                WHERE buy_order IS NOT NULL AND buy_order > 0
                  AND market_hash_name IN ({",".join("?" * len(chunk))})
                """, chunk).fetchall()
            for r in rows:
                best = result.get(r["market_hash_name"])
                if best is None or r["buy_order"] > best[0]:
                    result[r["market_hash_name"]] = (r["buy_order"], r["source"])
    return result


# ---------------------------------------------------------------- графік предмета

def get_item_prices(name):
    """Ціни одного предмета на всіх маркетах: де купити дешевше і де продати дорожче.

    Кожен рядок: market, title, kind, price (купити), buy_order (продати миттєво), offers, updated_at.
    Skinport і Market.CSGO беруться зі свіжих даних програми, решта — з GitHub-збирача.
    """
    with closing(connect()) as conn:
        stored = {r["source"]: dict(r) for r in conn.execute(
            "SELECT source, price, buy_order, offers, updated_at FROM market_prices "
            "WHERE market_hash_name = ?", (name,))}
        sp = conn.execute(
            "SELECT COALESCE(min_price, suggested_price) AS price, quantity, updated_at, min_price "
            "FROM market_stats WHERE market_hash_name = ?", (name,)).fetchone()
        cs = conn.execute("SELECT price, offers, updated_at FROM csgo_stats WHERE market_hash_name = ?",
                          (name,)).fetchone()
    if sp and sp["min_price"] is not None:
        old = stored.get("skinport") or {}
        stored["skinport"] = {"price": sp["price"], "buy_order": None, "offers": sp["quantity"],
                              "updated_at": max(sp["updated_at"] or 0, old.get("updated_at") or 0)}
    if cs and cs["price"] is not None:
        old = stored.get("csgomarket") or {}
        stored["csgomarket"] = {"price": cs["price"], "buy_order": old.get("buy_order"),
                                "offers": cs["offers"], "updated_at": cs["updated_at"]}
    result = []
    for market, title in MARKETS.items():
        row = stored.get(market)
        if not row or (row.get("price") is None and row.get("buy_order") is None):
            continue
        result.append({"market": market, "title": title, "kind": MARKET_KIND[market],
                       "price": row.get("price"), "buy_order": row.get("buy_order"),
                       "offers": row.get("offers"), "updated_at": row.get("updated_at")})
    return result


def save_market_prices(market, payload):
    """Записати останні ціни маркету з файлу GitHub-збирача (замінює попередні)."""
    from api.skinport import detect_category  # тут, щоб не було циклічного імпорту
    fields = payload.get("fields") or []
    ts = int(payload["ts"])
    i_price = fields.index("price")
    i_order = fields.index("buy_order") if "buy_order" in fields else None
    i_offers = fields.index("offers") if "offers" in fields else None
    rows = []
    for name, values in (payload.get("items") or {}).items():
        rows.append((market, name, values[i_price],
                     values[i_order] if i_order is not None else None,
                     values[i_offers] if i_offers is not None else None, ts))
    with closing(connect()) as conn:
        with conn:
            conn.execute("DELETE FROM market_prices WHERE source = ?", (market,))
            conn.executemany("INSERT INTO market_prices VALUES(?, ?, ?, ?, ?, ?)", rows)
            conn.executemany(
                "INSERT OR IGNORE INTO items(market_hash_name, category) VALUES(?, ?)",
                [(r[1], detect_category(r[1])) for r in rows])
    return len(rows)


def get_market_prices_time(market):
    """Коли збирач на GitHub востаннє отримав ціни цього маркету (unix-час або None)."""
    with closing(connect()) as conn:
        row = conn.execute("SELECT MAX(updated_at) AS t FROM market_prices WHERE source = ?",
                           (market,)).fetchone()
    return row["t"] if row else None


def get_ext_history(source, name, max_age):
    """Збережена історія з CSFloat / DMarket, якщо вона не старша за max_age секунд."""
    with closing(connect()) as conn:
        row = conn.execute(
            "SELECT fetched_at, data FROM ext_history WHERE source = ? AND market_hash_name = ?",
            (source, name)).fetchone()
    if row and time.time() - row["fetched_at"] < max_age:
        import json
        return json.loads(row["data"])
    return None


def save_ext_history(source, name, points):
    import json
    with closing(connect()) as conn:
        with conn:
            conn.execute("INSERT OR REPLACE INTO ext_history VALUES(?, ?, ?, ?)",
                         (source, name, int(time.time()), json.dumps(points)))

def get_item_info(name):
    """Уся відома інформація про один предмет (або None)."""
    with closing(connect()) as conn:
        row = conn.execute(
            """
            SELECT i.market_hash_name, i.category, i.item_page, i.icon_url,
                   COALESCE(s.min_price, s.suggested_price) AS price,
                   s.min_price, s.suggested_price, s.quantity,
                   s.median_24h, s.median_7d, s.median_30d, s.median_90d,
                   s.volume_24h, s.volume_7d, s.volume_30d, s.volume_90d, s.updated_at,
                   s.min_24h, s.max_24h, s.avg_24h, s.min_7d, s.max_7d, s.avg_7d,
                   s.min_30d, s.max_30d, s.avg_30d, s.min_90d, s.max_90d, s.avg_90d,
                   c.price AS csgo_price, c.offers AS csgo_offers
            FROM items i
            LEFT JOIN market_stats s ON s.market_hash_name = i.market_hash_name
            LEFT JOIN csgo_stats c ON c.market_hash_name = i.market_hash_name
            WHERE i.market_hash_name = ?
            """,
            (name,),
        ).fetchone()
    return dict(row) if row else None


def get_price_history(name, source="skinport", since_ts=0):
    """Власні знімки ціни предмета: список (ts, price, median_24h, volume_24h)."""
    with closing(connect()) as conn:
        rows = conn.execute(
            """
            SELECT ts, price, median_24h, volume_24h FROM price_snapshots
            WHERE source = ? AND market_hash_name = ? AND ts >= ?
            ORDER BY ts
            """,
            (source, name, int(since_ts)),
        ).fetchall()
    return [(r["ts"], r["price"], r["median_24h"], r["volume_24h"]) for r in rows]


# ---------------------------------------------------------------- історія з GitHub

def _ensure_sync_table(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS synced_files (path TEXT PRIMARY KEY, ts INTEGER)")


def get_synced_files():
    with closing(connect()) as conn:
        _ensure_sync_table(conn)
        return {r["path"] for r in conn.execute("SELECT path FROM synced_files")}


def mark_synced(path):
    with closing(connect()) as conn:
        with conn:
            _ensure_sync_table(conn)
            conn.execute("INSERT OR REPLACE INTO synced_files(path, ts) VALUES(?, ?)",
                         (path, int(time.time())))


def get_my_item_names():
    with closing(connect()) as conn:
        return {r[0] for r in conn.execute("SELECT DISTINCT market_hash_name FROM my_items")}


def import_history(market, payload, keep_names=None, only_keep=False):
    """Додати в історію один файл, зібраний на GitHub.

    Skinport і Market.CSGO: предмети від $0.50; інші маркети: від $1.
    З keep_names (мої скіни) — усі, навіть дешевші. only_keep=True — лише мої скіни.
    """
    keep_names = keep_names or set()
    fields = payload.get("fields") or []
    ts = int(payload["ts"])
    min_price = SNAPSHOT_MIN_PRICE if market in LIVE_MARKETS else EXTRA_MIN_PRICE

    def col(field):
        return fields.index(field) if field in fields else None

    i_price, i_median, i_volume, i_order = (col("price"), col("median_24h"), col("volume_24h"),
                                            col("buy_order"))
    batch = []
    for name, values in (payload.get("items") or {}).items():
        price = values[i_price]
        mine = name in keep_names
        if price is None or (not mine and (only_keep or price < min_price)):
            continue
        batch.append((name, price,
                      values[i_median] if i_median is not None else None,
                      values[i_volume] if i_volume is not None else None,
                      values[i_order] if i_order is not None else None,
                      ts, market))
    with closing(connect()) as conn:
        with conn:
            conn.executemany(
                "INSERT INTO price_snapshots(market_hash_name, price, median_24h, volume_24h, "
                "buy_order, ts, source) VALUES(?, ?, ?, ?, ?, ?, ?)", batch)
    return len(batch)


# ---------------------------------------------------------------- сповіщення

def check_price_alerts(market, threshold_pct):
    """Які мої скіни змінились у ціні на threshold_pct% і більше з минулого сповіщення.

    Для кожного скіна запам'ятовується «базова» ціна. Коли поточна ціна відходить від неї
    на поріг і більше — повертаємо сповіщення і базою стає нова ціна (щоб не повторювати).
    Повертає список: (назва, стара ціна, нова ціна, зміна у %).
    """
    alerts = []
    items = get_my_items(market)
    with closing(connect()) as conn:
        with conn:
            conn.execute("CREATE TABLE IF NOT EXISTS alert_base (market_hash_name TEXT, source TEXT, "
                         "price REAL, ts INTEGER, PRIMARY KEY (market_hash_name, source))")
            bases = {r[0]: r[1] for r in conn.execute(
                "SELECT market_hash_name, price FROM alert_base WHERE source = ?", (market,))}
            now = int(time.time())
            seen = set()
            for it in items:
                name, price = it["market_hash_name"], it["price"]
                if price is None or it.get("junk") or name in seen:
                    continue
                seen.add(name)
                base = bases.get(name)
                change = percent_change(price, base)
                if base is None or (change is not None and abs(change) >= threshold_pct):
                    if base is not None:
                        alerts.append((name, base, price, change))
                    conn.execute("INSERT OR REPLACE INTO alert_base VALUES(?, ?, ?, ?)",
                                 (name, market, price, now))
    alerts.sort(key=lambda a: abs(a[3]), reverse=True)
    return alerts


def reset_price_alerts():
    """Почати відлік змін заново (наприклад, після зміни порогу)."""
    with closing(connect()) as conn:
        with conn:
            conn.execute("DROP TABLE IF EXISTS alert_base")


# ---------------------------------------------------------------- ціни всіх предметів одразу

def all_best_prices():
    """Назва -> (найнижча ціна купівлі серед усіх маркетів, пропозицій разом) — для всього ринку."""
    per = {}
    with closing(connect()) as conn:
        for r in conn.execute("SELECT source, market_hash_name, price, offers FROM market_prices WHERE price > 0"):
            per.setdefault(r[1], {})[r[0]] = (r[2], r[3] or 0)
        for r in conn.execute("SELECT market_hash_name, min_price, quantity FROM market_stats WHERE min_price > 0"):
            per.setdefault(r[0], {})["skinport"] = (r[1], r[2] or 0)
        for r in conn.execute("SELECT market_hash_name, price, offers FROM csgo_stats WHERE price > 0"):
            per.setdefault(r[0], {})["csgomarket"] = (r[1], r[2] or 0)
    return {n: (min(p for p, _ in m.values()), sum(o for _, o in m.values())) for n, m in per.items()}


def best_price(name):
    with closing(connect()) as conn:
        return _best_prices(conn, [name]).get(name, (None, 0))[0]


# ---------------------------------------------------------------- комісії (налаштування)

FEES_KEY = "seller_fees"


def get_fees():
    from core.calc import DEFAULT_FEES
    import json
    fees = dict(DEFAULT_FEES)
    try:
        fees.update(json.loads(get_setting(FEES_KEY) or "{}"))
    except ValueError:
        pass
    return fees


def set_fees(fees):
    import json
    set_setting(FEES_KEY, json.dumps(fees))


# ---------------------------------------------------------------- бажане

def watch_add(name, target=None, direction="below"):
    with closing(connect()) as conn:
        with conn:
            _ensure_item(conn, name)
            conn.execute("INSERT INTO watchlist(market_hash_name, target, direction, added_at) VALUES(?, ?, ?, ?) "
                         "ON CONFLICT(market_hash_name) DO UPDATE SET target = excluded.target, "
                         "direction = excluded.direction, notified_at = NULL",
                         (name, target, direction, int(time.time())))


def watch_remove(name):
    with closing(connect()) as conn:
        with conn:
            conn.execute("DELETE FROM watchlist WHERE market_hash_name = ?", (name,))


def watch_get(name):
    with closing(connect()) as conn:
        row = conn.execute("SELECT * FROM watchlist WHERE market_hash_name = ?", (name,)).fetchone()
    return dict(row) if row else None


def get_watch_rows():
    """Бажане з поточною ціною, ціною при додаванні і зміною."""
    from core.calc import watch_status
    with closing(connect()) as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT w.*, i.icon_url FROM watchlist w LEFT JOIN items i USING(market_hash_name) "
            "ORDER BY w.added_at DESC")]
        prices = _best_prices(conn, [r["market_hash_name"] for r in rows])
        for r in rows:
            r["price"], r["offers"] = prices.get(r["market_hash_name"], (None, 0))
            then = price_at(conn, r["market_hash_name"], r["added_at"], current_market())[0]
            r["price_then"] = then
            r["change"] = percent_change(r["price"], then)
            r["reached"], r["distance"] = watch_status(r["price"], r["target"], r["direction"])
    return rows


def check_watch_alerts():
    """Скіни з бажаного, які щойно досягли цілі (сповіщаємо один раз, поки ціна знову не відійде)."""
    found = []
    now = int(time.time())
    for r in get_watch_rows():
        if not r["target"]:
            continue
        with closing(connect()) as conn:
            with conn:
                if r["reached"] and not r["notified_at"]:
                    conn.execute("UPDATE watchlist SET notified_at = ? WHERE market_hash_name = ?",
                                 (now, r["market_hash_name"]))
                    found.append(r)
                elif not r["reached"] and r["notified_at"]:
                    conn.execute("UPDATE watchlist SET notified_at = NULL WHERE market_hash_name = ?",
                                 (r["market_hash_name"],))
    return found


# ---------------------------------------------------------------- порівняння

COMPARE_KEY = "compare_items"
COMPARE_MAX = 3


def get_compare():
    import json
    try:
        return [n for n in json.loads(get_setting(COMPARE_KEY) or "[]") if isinstance(n, str)][:COMPARE_MAX]
    except ValueError:
        return []


def set_compare(names):
    import json
    set_setting(COMPARE_KEY, json.dumps(list(dict.fromkeys(names))[:COMPARE_MAX]))


def compare_add(name):
    names = [n for n in get_compare() if n != name]
    names.append(name)
    set_compare(names[-COMPARE_MAX:])


# ---------------------------------------------------------------- угоди

def add_deal(name, kind, price, quantity=1, ts=None, market=None, note=None):
    with closing(connect()) as conn:
        with conn:
            _ensure_item(conn, name)
            conn.execute("INSERT INTO deals(market_hash_name, kind, price, quantity, ts, market, note) "
                         "VALUES(?, ?, ?, ?, ?, ?, ?)",
                         (name, kind, float(price), int(quantity), int(ts or time.time()), market, note))


def delete_deal(deal_id):
    with closing(connect()) as conn:
        with conn:
            conn.execute("DELETE FROM deals WHERE id = ?", (deal_id,))


def get_deals():
    with closing(connect()) as conn:
        return [dict(r) for r in conn.execute(
            "SELECT d.*, d.market_hash_name AS name, i.icon_url FROM deals d "
            "LEFT JOIN items i USING(market_hash_name) ORDER BY d.ts DESC, d.id DESC")]


# ---------------------------------------------------------------- каталог (трейд-ап, кейси)

def skin_catalog():
    """База скінів без якості: base -> {collection, rarity, min_float, max_float}, з опису ByMykel."""
    meta = load_meta()
    cached = meta.get("_catalog")
    if cached is not None:
        return cached
    catalog = {}
    for name, row in meta["items"].items():
        if name.startswith(("StatTrak™ ", "Souvenir ")):
            continue
        base = _WEAR_RE.sub("", name)
        if base in catalog or not row:
            continue
        rarity = _table("rarities", row[0])
        catalog[base] = {"base": base, "rarity": rarity.split("|")[0] if rarity else None,
                         "rarity_color": rarity.split("|")[1] if rarity and "|" in rarity else None,
                         "collection": _table("collections", row[5]),
                         "min_float": row[3], "max_float": row[4], "type": _table("types", row[1])}
    meta["_catalog"] = catalog
    return catalog


def tradeup_pool():
    """(колекція, рідкість) -> [скіни] для розрахунку результатів трейд-апу."""
    pool = {}
    for skin in skin_catalog().values():
        if skin["collection"] and skin["rarity"] and skin["min_float"] is not None:
            pool.setdefault((skin["collection"], skin["rarity"]), []).append(skin)
    return pool


def get_cases():
    """Кейси й капсули: назва, ціна, фото і вміст (з цінами найдешевшої якості)."""
    meta = load_meta()
    crates = meta.get("crates") or {}
    prices = all_best_prices()
    icons = get_icon_urls()
    min_by_base = {}
    for name, (price, _offers) in prices.items():
        if name.startswith(("StatTrak™ ", "Souvenir ")):
            continue
        base = _WEAR_RE.sub("", name)
        if base not in min_by_base or price < min_by_base[base][0]:
            min_by_base[base] = (price, name)
    result = []
    for case, (normal, rare) in crates.items():
        price, offers = prices.get(case, (None, 0))
        contents = []
        for title, rarity_index in normal:
            rarity = _table("rarities", rarity_index)
            found = min_by_base.get(title)
            contents.append({"name": title, "rarity": rarity.split("|")[0] if rarity else None,
                             "color": rarity.split("|")[1] if rarity and "|" in rarity else None,
                             "price": found[0] if found else None,
                             "icon_url": icons.get(found[1]) if found else None})
        result.append({"name": case, "price": price, "offers": offers, "icon_url": icons.get(case),
                       "contents": contents, "rare": [r[0] for r in rare]})
    return result


def get_stickers(limit=3000):
    """Наліпки, капсули з наліпками і брелоки з цінами (найпопулярніші зверху)."""
    prices = all_best_prices()
    icons = get_icon_urls()
    rows = []
    for name, (price, offers) in prices.items():
        if name.startswith(("Sticker |", "Charm |", "Patch |")) or name.endswith("Capsule"):
            rows.append({"market_hash_name": name, "price": price, "offers": offers,
                         "icon_url": icons.get(name), "rarity": rarity_color(name)})
    rows.sort(key=lambda r: -r["offers"])
    return rows[:limit]


# ---------------------------------------------------------------- історія + «чи вигідно»

def get_best_history(name, market=None, days=90):
    """Найкраща доступна історія ціни: (точки [(ts, ціна)], звідки).

    Свої знімки вибраного маркету, якщо вони покривають більшу частину періоду, інакше — середні
    ціни продажів CSFloat по днях (якщо вже завантажені), інакше — що є.
    """
    market = market or current_market()
    since = time.time() - days * DAY
    own_market = market if market in LIVE_MARKETS else "skinport"
    own = [(p[0], p[1]) for p in get_price_history(name, own_market, since) if p[1]]
    ext = [(p[0], p[1]) for p in get_ext_history_any("csfloat", name) if p[0] >= since and p[1]]
    span = (own[-1][0] - own[0][0]) if len(own) >= 2 else 0
    if span >= days * DAY * 0.7 or (len(own) >= 2 and not ext):
        return own, MARKETS.get(own_market, own_market)
    if len(ext) >= 2:
        return ext, "CSFloat (продажі)"
    return own, MARKETS.get(own_market, own_market)


def item_verdict(name, price=None, market=None):
    """«Чи вигідно зараз?» для одного скіна (дивіться core.calc.deal_verdict)."""
    from core import calc
    price = price if price is not None else best_price(name)
    points, source = get_best_history(name, market, 90)
    now = time.time()
    avg_30 = calc.average(points, now - 30 * DAY)
    avg_90 = calc.average(points, now - 90 * DAY)
    low, high = calc.low_high(points, now - 90 * DAY)
    if avg_30 is None or avg_90 is None:            # запасний варіант — статистика продажів Skinport
        with closing(connect()) as conn:
            row = conn.execute("SELECT median_30d, median_90d, min_90d, max_90d FROM market_stats "
                               "WHERE market_hash_name = ?", (name,)).fetchone()
        if row:
            avg_30 = avg_30 if avg_30 is not None else row["median_30d"]
            avg_90 = avg_90 if avg_90 is not None else row["median_90d"]
            if low is None:
                low, high = row["min_90d"], row["max_90d"]
            source = source + " + продажі Skinport"
    verdict = calc.deal_verdict(price, avg_30, avg_90, low, high)
    verdict.update({"price": price, "avg_30": avg_30, "avg_90": avg_90, "low_90": low, "high_90": high,
                    "source": source})
    return verdict
