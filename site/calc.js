// Розрахунки (перенесено 1-в-1 з core/calc.py програми).

export const DEFAULT_FEES = { skinport: .08, csgomarket: .05, buff163: .025, csfloat: .02, c5game: .01,
  youpin: .01, csgoempire: 0, waxpeer: .06, lisskins: .05,
  dmarket: .05, whitemarket: .05 };
export const TRADE_SITES = ["csmoney", "lootfarm", "cstrade"];

export const netAfterFee = (price, fee) => (price == null ? null : Math.round(price * (1 - (fee || 0)) * 100) / 100);

/** Варіанти продажу: prices = [{market, price, buy_order}] → від найвигіднішого. */
export function sellOptions(prices, fees, titles = {}) {
  const out = [];
  for (const row of prices) {
    if (TRADE_SITES.includes(row.market)) continue;
    const fee = fees[row.market] ?? DEFAULT_FEES[row.market] ?? .05;
    const list = row.price && row.price > .02 ? Math.round((row.price - .01) * 100) / 100 : null;
    const item = { market: row.market, title: titles[row.market] || row.market, fee, list, listNet: netAfterFee(list, fee),
      instant: row.buy_order ?? null, instantNet: netAfterFee(row.buy_order, fee) };
    item.best = Math.max(item.listNet || 0, item.instantNet || 0);
    out.push(item);
  }
  return out.sort((a, b) => b.best - a.best);
}

/** «Чи вигідно зараз?» */
export function dealVerdict(price, avg30, avg90, low90, high90) {
  const p = base => (!price || !base ? null : (price - base) * 100 / base);
  const vs30 = p(avg30), vs90 = p(avg90);
  let position = null;
  if (low90 != null && high90 != null && high90 > low90 && price) position = Math.min(Math.max((price - low90) / (high90 - low90), 0), 1);
  const main = vs30 ?? vs90;
  if (main == null) return { label: "Мало даних", tone: null, vs30, vs90, position, text: "Історії ціни поки замало, щоб оцінити." };
  const [label, tone] = main <= -5 ? ["Вигідно купувати", "good"] : main >= 5 ? ["Дорожче за звичайне", "bad"] : ["Звичайна ціна", "fair"];
  const parts = [];
  if (vs30 != null) parts.push(`${Math.abs(vs30).toFixed(1)}% ${vs30 < 0 ? "нижче" : "вище"} середньої за 30 днів`);
  if (vs90 != null) parts.push(`${Math.abs(vs90).toFixed(1)}% ${vs90 < 0 ? "нижче" : "вище"} середньої за 90 днів`);
  const text = parts.join(", ");
  return { label, tone, vs30, vs90, position, text: text.charAt(0).toUpperCase() + text.slice(1) + "." };
}

// ---------------------------------------------------------------- трейд-ап

export const RARITY_ORDER = ["Consumer Grade", "Industrial Grade", "Mil-Spec Grade", "Restricted", "Classified", "Covert"];
export const WEAR_RANGES = [["Factory New", 0, .07], ["Minimal Wear", .07, .15], ["Field-Tested", .15, .38],
  ["Well-Worn", .38, .45], ["Battle-Scarred", .45, 1]];
export function wearForFloat(v) {
  for (const [w, , hi] of WEAR_RANGES) if (v < hi) return w;
  return "Battle-Scarred";
}
export function nextRarity(r) {
  const i = RARITY_ORDER.indexOf(r);
  return i < 0 || i === RARITY_ORDER.length - 1 ? null : RARITY_ORDER[i + 1];
}

/**
 * inputs: [{base, collection, rarity, float, minF, maxF, price, stattrak}]
 * outcomesByCollection: {колекція: [{base, minF, maxF}]}, priceOf(назва) → ціна
 * Правило з жовтня 2023: float = min + (середній відносний float входів) × (max − min).
 */
export function tradeup(inputs, outcomesByCollection, priceOf) {
  const errors = [];
  if (inputs.length !== 10) errors.push(`Потрібно рівно 10 скінів (зараз ${inputs.length}).`);
  if (new Set(inputs.map(i => i.rarity)).size > 1) errors.push("Усі скіни мають бути однієї рідкості.");
  if (inputs.some(i => i.rarity === "Covert")) errors.push("Таємні (Covert) скіни в контракт не кладуться.");
  if (new Set(inputs.map(i => !!i.stattrak)).size > 1) errors.push("Не можна змішувати StatTrak™ і звичайні скіни.");
  const cost = inputs.reduce((s, i) => s + (i.price || 0), 0);
  if (!inputs.length) return { errors, outcomes: [], cost: 0, expected: 0, profit: 0, chanceProfit: 0 };
  const rel = inputs.map(i => {
    const lo = i.minF ?? 0, hi = i.maxF ?? 1;
    return hi <= lo ? 0 : Math.min(Math.max((i.float - lo) / (hi - lo), 0), 1);
  });
  const avgRel = rel.reduce((a, b) => a + b, 0) / rel.length;
  const byCol = {};
  for (const i of inputs) byCol[i.collection] = (byCol[i.collection] || 0) + 1;
  const st = inputs.every(i => i.stattrak);
  const merged = new Map();
  for (const [col, count] of Object.entries(byCol)) {
    const pool = outcomesByCollection[col] || [];
    if (!pool.length) { errors.push(`У колекції «${col}» немає скінів рідкістю вище.`); continue; }
    for (const skin of pool) {
      const lo = skin.minF ?? 0, hi = skin.maxF ?? 1;
      const fl = lo + avgRel * (hi - lo);
      const wear = wearForFloat(fl);
      const name = (st ? "StatTrak™ " : "") + `${skin.base} (${wear})`;
      const chance = count / inputs.length / pool.length;
      if (merged.has(name)) merged.get(name).chance += chance;
      else merged.set(name, { name, base: skin.base, collection: col, float: fl, wear, chance, price: priceOf(name) });
    }
  }
  const outcomes = [...merged.values()].sort((a, b) => (b.price || 0) - (a.price || 0));
  const expected = outcomes.reduce((s, o) => s + (o.price || 0) * o.chance, 0);
  const chanceProfit = outcomes.filter(o => (o.price || 0) > cost).reduce((s, o) => s + o.chance, 0);
  return { errors, outcomes, cost, expected, profit: expected - cost, chanceProfit, avgRel };
}

// ---------------------------------------------------------------- угоди (FIFO)

export function fifoPnl(deals) {
  const lots = {}, months = {}, sells = {};
  let realized = 0;
  const sorted = [...deals].sort((a, b) => a.ts - b.ts || (a.kind === "buy" ? -1 : 1));
  for (const d of sorted) {
    const dt = new Date(d.ts * 1000);
    const month = `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}`;
    const m = months[month] ||= [0, 0, 0];
    const q = lots[d.name] ||= [];
    if (d.kind === "buy") { q.push([d.quantity, d.price]); m[0] += d.price * d.quantity; continue; }
    m[1] += d.price * d.quantity;
    let profit = 0, left = d.quantity;
    while (left > 0 && q.length) {
      const take = Math.min(left, q[0][0]);
      profit += (d.price - q[0][1]) * take;
      q[0][0] -= take; left -= take;
      if (q[0][0] <= 0) q.shift();
    }
    sells[d.id] = profit; m[2] += profit; realized += profit;
  }
  const open = {};
  for (const [name, q] of Object.entries(lots)) {
    const c = q.reduce((s, [n]) => s + n, 0);
    if (c > 0) open[name] = [c, q.reduce((s, [n, p]) => s + n * p, 0) / c];
  }
  return { months: Object.entries(months).map(([k, v]) => [k, ...v]).sort((a, b) => (a[0] < b[0] ? 1 : -1)), realized, open, sells };
}

export function watchStatus(price, target, direction = "below") {
  if (price == null || !target) return [false, null];
  return direction === "below" ? [price <= target, (price - target) * 100 / target] : [price >= target, (target - price) * 100 / target];
}
