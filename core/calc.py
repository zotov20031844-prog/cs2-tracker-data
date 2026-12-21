"""Розрахунки CS2 Skin Tracker без інтерфейсу і без бази.

Тут лише чиста логіка на звичайних числах і словниках, щоб її можна було без змін
перенести на сайт (сервер на Python або переписати 1-в-1 на JavaScript):
* комісії маркетів і «скільки отримаю на руки»;
* «Чи вигідно зараз?» — ціна проти середньої за 30 / 90 днів;
* калькулятор трейд-апу (контракту обміну 10 скінів);
* прибуток з історії угод (метод FIFO: першим продається те, що першим куплене);
* статус цілі зі списку бажаного.
"""
from collections import defaultdict
from datetime import datetime

# ---------------------------------------------------------------- комісії

# Комісія продавця, частка від ціни. Приблизні значення — користувач може змінити в налаштуваннях.
DEFAULT_FEES = {
    "skinport": 0.08, "csgomarket": 0.05, "buff163": 0.025, "csfloat": 0.02, "c5game": 0.01,
    "youpin": 0.01, "csgoempire": 0.0, "waxpeer": 0.06, "lisskins": 0.05,
}
TRADE_SITES = ("csmoney", "lootfarm")       # обмінники: виставити предмет на продаж там не можна


def net_after_fee(price, fee):
    """Скільки залишиться після комісії."""
    if price is None:
        return None
    return round(price * (1 - (fee or 0)), 2)


def sell_options(prices, fees, titles=None):
    """Варіанти продажу на кожному маркеті.

    prices: [{market, price (найдешевша пропозиція), buy_order (найвищий ордер)}]
    Повертає список від найвигіднішого: {market, title, fee, list_price, list_net, instant, instant_net, best}
    list_* — виставити трохи дешевше за найдешевшу пропозицію (−1 цент), instant_* — продати в ордер одразу.
    """
    titles = titles or {}
    result = []
    for row in prices:
        market = row["market"]
        if market in TRADE_SITES:
            continue
        fee = fees.get(market, DEFAULT_FEES.get(market, 0.05))
        list_price = round(row["price"] - 0.01, 2) if row.get("price") and row["price"] > 0.02 else None
        instant = row.get("buy_order")
        item = {"market": market, "title": titles.get(market, market), "fee": fee,
                "list_price": list_price, "list_net": net_after_fee(list_price, fee),
                "instant": instant, "instant_net": net_after_fee(instant, fee)}
        item["best"] = max(v for v in (item["list_net"], item["instant_net"], 0) if v is not None)
        result.append(item)
    result.sort(key=lambda r: -r["best"])
    return result


# ---------------------------------------------------------------- «чи вигідно зараз?»

def deal_verdict(price, avg_30=None, avg_90=None, low_90=None, high_90=None):
    """Оцінка поточної ціни для покупця.

    Повертає {label, tone ('good'|'fair'|'bad'|None), vs_30, vs_90, position (0..1 у діапазоні 90 днів), text}.
    """
    def pct(base):
        return None if not price or not base else (price - base) * 100 / base

    vs_30, vs_90 = pct(avg_30), pct(avg_90)
    position = None
    if low_90 is not None and high_90 is not None and high_90 > low_90 and price:
        position = min(max((price - low_90) / (high_90 - low_90), 0), 1)
    main = vs_30 if vs_30 is not None else vs_90
    if main is None:
        return {"label": "Мало даних", "tone": None, "vs_30": vs_30, "vs_90": vs_90,
                "position": position, "text": "Історії ціни поки замало, щоб оцінити."}
    if main <= -5:
        label, tone = "Вигідно купувати", "good"
    elif main >= 5:
        label, tone = "Дорожче за звичайне", "bad"
    else:
        label, tone = "Звичайна ціна", "fair"
    parts = []
    if vs_30 is not None:
        parts.append(f"{abs(vs_30):.1f}% {'нижче' if vs_30 < 0 else 'вище'} середньої за 30 днів")
    if vs_90 is not None:
        parts.append(f"{abs(vs_90):.1f}% {'нижче' if vs_90 < 0 else 'вище'} середньої за 90 днів")
    return {"label": label, "tone": tone, "vs_30": vs_30, "vs_90": vs_90, "position": position,
            "text": ", ".join(parts).capitalize() + "."}


def average(points, since):
    """Середня ціна точок (ts, ціна) з моменту since."""
    values = [p for ts, p in points if ts >= since and p]
    return sum(values) / len(values) if values else None


def low_high(points, since):
    values = [p for ts, p in points if ts >= since and p]
    return (min(values), max(values)) if values else (None, None)


# ---------------------------------------------------------------- трейд-ап

RARITY_ORDER = ["Consumer Grade", "Industrial Grade", "Mil-Spec Grade", "Restricted", "Classified", "Covert"]
WEAR_RANGES = [("Factory New", 0.0, 0.07), ("Minimal Wear", 0.07, 0.15), ("Field-Tested", 0.15, 0.38),
               ("Well-Worn", 0.38, 0.45), ("Battle-Scarred", 0.45, 1.0)]


def wear_for_float(value):
    for wear, lo, hi in WEAR_RANGES:
        if value < hi or wear == "Battle-Scarred":
            return wear
    return "Battle-Scarred"


def next_rarity(rarity):
    if rarity not in RARITY_ORDER or rarity == RARITY_ORDER[-1]:
        return None
    return RARITY_ORDER[RARITY_ORDER.index(rarity) + 1]


def tradeup(inputs, outcomes_by_collection, price_of):
    """Розрахунок контракту обміну (10 скінів однієї рідкості → 1 скін рідкістю вище).

    inputs: [{base, collection, rarity, float, min_float, max_float, price, stattrak}]
    outcomes_by_collection: {колекція: [{base, min_float, max_float}]} — скіни наступної рідкості
    price_of(назва_з_якістю) -> ціна або None
    Правило з жовтня 2023 року: float результату = min + (середній «відносний» float входів) × (max − min).
    Шанс скіна = (скінів з його колекції серед входів / 10) / (кількість можливих скінів у цій колекції).
    """
    errors = []
    if len(inputs) != 10:
        errors.append(f"Потрібно рівно 10 скінів (зараз {len(inputs)}).")
    rarities = {i["rarity"] for i in inputs}
    if len(rarities) > 1:
        errors.append("Усі скіни мають бути однієї рідкості.")
    if any(i["rarity"] == "Covert" for i in inputs):
        errors.append("Таємні (Covert) скіни в цьому калькуляторі не підтримуються.")
    if len({bool(i.get("stattrak")) for i in inputs}) > 1:
        errors.append("Не можна змішувати StatTrak™ і звичайні скіни.")
    cost = sum(i.get("price") or 0 for i in inputs)
    if not inputs:
        return {"errors": errors, "outcomes": [], "cost": 0, "expected": 0, "profit": 0, "chance_profit": 0}
    rel = []
    for i in inputs:
        lo, hi = i.get("min_float") or 0.0, i.get("max_float") or 1.0
        rel.append(0 if hi <= lo else min(max((i["float"] - lo) / (hi - lo), 0), 1))
    avg_rel = sum(rel) / len(rel)
    by_collection = defaultdict(int)
    for i in inputs:
        by_collection[i["collection"]] += 1
    stattrak = all(i.get("stattrak") for i in inputs)
    outcomes = []
    for collection, count in by_collection.items():
        pool = outcomes_by_collection.get(collection) or []
        if not pool:
            errors.append(f"У колекції «{collection}» немає скінів рідкістю вище.")
            continue
        for skin in pool:
            lo, hi = skin.get("min_float") or 0.0, skin.get("max_float") or 1.0
            value = lo + avg_rel * (hi - lo)
            wear = wear_for_float(value)
            name = ("StatTrak™ " if stattrak else "") + f"{skin['base']} ({wear})"
            outcomes.append({"name": name, "base": skin["base"], "collection": collection,
                             "float": value, "wear": wear,
                             "chance": count / len(inputs) / len(pool), "price": price_of(name)})
    merged = {}
    for o in outcomes:                       # той самий скін може бути в кількох колекціях
        if o["name"] in merged:
            merged[o["name"]]["chance"] += o["chance"]
        else:
            merged[o["name"]] = o
    outcomes = sorted(merged.values(), key=lambda o: -(o["price"] or 0))
    expected = sum((o["price"] or 0) * o["chance"] for o in outcomes)
    chance_profit = sum(o["chance"] for o in outcomes if (o["price"] or 0) > cost)
    return {"errors": errors, "outcomes": outcomes, "cost": cost, "expected": expected,
            "profit": expected - cost, "chance_profit": chance_profit, "avg_float": avg_rel}


# ---------------------------------------------------------------- історія угод

def fifo_pnl(deals):
    """Прибуток з угод методом FIFO.

    deals: [{id, name, kind 'buy'|'sell', price (за 1 шт.), quantity, ts}]
    Повертає {months: [(рік-місяць, витрачено, отримано, прибуток)], realized, open: {назва: (к-сть, середня ціна)},
              sells: {id угоди продажу: прибуток}}
    """
    lots = defaultdict(list)          # назва -> [[к-сть, ціна]]
    months = defaultdict(lambda: [0.0, 0.0, 0.0])
    sells = {}
    realized = 0.0
    for d in sorted(deals, key=lambda d: (d["ts"], 0 if d["kind"] == "buy" else 1)):
        month = datetime.fromtimestamp(d["ts"]).strftime("%Y-%m")
        qty = d["quantity"]
        if d["kind"] == "buy":
            lots[d["name"]].append([qty, d["price"]])
            months[month][0] += d["price"] * qty
            continue
        months[month][1] += d["price"] * qty
        profit = 0.0
        left = qty
        queue = lots[d["name"]]
        while left > 0 and queue:
            take = min(left, queue[0][0])
            profit += (d["price"] - queue[0][1]) * take
            queue[0][0] -= take
            left -= take
            if queue[0][0] <= 0:
                queue.pop(0)
        # продано більше, ніж записано покупок — собівартість невідома, рахуємо як 0 прибутку
        sells[d.get("id")] = profit
        months[month][2] += profit
        realized += profit
    open_positions = {}
    for name, queue in lots.items():
        count = sum(q for q, _ in queue)
        if count > 0:
            open_positions[name] = (count, sum(q * p for q, p in queue) / count)
    return {"months": sorted(((m, *v) for m, v in months.items()), reverse=True),
            "realized": realized, "open": open_positions, "sells": sells}


# ---------------------------------------------------------------- бажане

def watch_status(price, target, direction="below"):
    """Чи досягнуто цільової ціни: (досягнуто?, скільки ще у відсотках)."""
    if price is None or not target:
        return False, None
    if direction == "below":
        return price <= target, (price - target) * 100 / target
    return price >= target, (target - price) * 100 / target
