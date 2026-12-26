// Дані: ціни, опис предметів, історія. Усе береться з безкоштовного збирача на GitHub
// (гілка data репозиторію cs2-tracker-data), який оновлюється щогодини.

import { TRADE_SITES } from "./calc.js";

const params = new URLSearchParams(location.search);
// ?data=./шлях/ — лише відносний шлях (для локальних тестів), чужі адреси ігноруються.
export const DATA = (/^\.\/[\w./-]*$/.test(params.get("data") || "") && params.get("data")) ||
  "https://raw.githubusercontent.com/zotov20031844-prog/cs2-tracker-data/data/";

export const MARKET_TITLES = {
  skinport: "Skinport", csgomarket: "Market.CSGO", buff163: "BUFF163", csfloat: "CSFloat",
  c5game: "C5Game", youpin: "YouPin898", csgoempire: "CSGOEmpire", csmoney: "CS.MONEY",
  waxpeer: "Waxpeer", lisskins: "LIS-SKINS", lootfarm: "LOOT.FARM",
  dmarket: "DMarket", whitemarket: "White.Market", cstrade: "CS.TRADE",
};
export const MARKET_KIND = { csmoney: "обмінник", lootfarm: "обмінник", cstrade: "обмінник", lisskins: "магазин", csgoempire: "P2P" };
export const MARKET_LINKS = {
  skinport: n => `https://skinport.com/market?search=${encodeURIComponent(n)}`,
  csgomarket: n => `https://market.csgo.com/en/?search=${encodeURIComponent(n)}`,
  csfloat: n => `https://csfloat.com/search?market_hash_name=${encodeURIComponent(n)}`,
  buff163: n => `https://buff.163.com/market/csgo#tab=selling&page_num=1&search=${encodeURIComponent(n)}`,
  dmarket: n => `https://dmarket.com/ingame-items/item-list/csgo-skins?title=${encodeURIComponent(n)}`,
  whitemarket: n => `https://white.market/item?appId=730&nameHash=${encodeURIComponent(n)}`,
};
export const WEARS = ["Factory New", "Minimal Wear", "Field-Tested", "Well-Worn", "Battle-Scarred"];
export const WEAR_UA = { "Factory New": "Прямо з заводу", "Minimal Wear": "Після мін. використання",
  "Field-Tested": "Після польових", "Well-Worn": "Поношене", "Battle-Scarred": "Закалене в боях" };
export const WEAR_SHORT = { "Factory New": "FN", "Minimal Wear": "MW", "Field-Tested": "FT", "Well-Worn": "WW", "Battle-Scarred": "BS" };
export const WEAR_FLOATS = { "Factory New": [0, .07], "Minimal Wear": [.07, .15], "Field-Tested": [.15, .38],
  "Well-Worn": [.38, .45], "Battle-Scarred": [.45, 1] };
export const RARITY_UA = { "Consumer Grade": "Ширвжиток", "Industrial Grade": "Промислова", "Mil-Spec Grade": "Армійська",
  "Restricted": "Заборонена", "Classified": "Засекречена", "Covert": "Таємна", "Contraband": "Контрабанда",
  "Extraordinary": "Надзвичайна", "Base Grade": "Базова", "High Grade": "Висока", "Remarkable": "Чудова",
  "Exotic": "Екзотична", "Default": "Звичайна", "Distinguished": "Відзначена", "Exceptional": "Виняткова",
  "Superior": "Чудова", "Master": "Майстерна" };
export const TYPE_UA = { "Pistols": "Пістолет", "Rifles": "Гвинтівка", "SMGs": "Пістолет-кулемет", "Heavy": "Важка зброя",
  "Knives": "Ніж", "Gloves": "Рукавички", "Sticker": "Наліпка", "Container": "Кейс / капсула", "Agent": "Агент",
  "Charm": "Брелок", "Graffiti": "Графіті", "Collectible": "Колекційний", "Music Kit": "Набір музики",
  "Patch": "Нашивка", "Key": "Ключ", "Souvenir Highlight": "Хайлайт", "Equipment": "Спорядження" };

const WEAR_RE = / \((Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)\)$/;

export const S = {          // увесь стан даних
  ts: 0, rows: [], byName: new Map(), markets: [], orderMarkets: [],
  images: {}, imgBase: "", meta: {}, tables: {}, crates: {}, days: 0,
};

async function getGz(path) {
  const r = await fetch(DATA + path, { cache: "default" });
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  const buf = await r.arrayBuffer();
  const bytes = new Uint8Array(buf);
  // файл може прийти вже розпакованим (якщо сервер сам розпакував gzip)
  if (bytes[0] !== 0x1f || bytes[1] !== 0x8b) return JSON.parse(new TextDecoder().decode(bytes));
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  return JSON.parse(await new Response(stream).text());
}

export async function loadAll(onStep) {
  onStep?.("Завантажую ціни з маркетів…");
  const [items, images] = await Promise.all([getGz("web/items.json.gz"), getGz("images.json.gz").catch(() => null)]);
  onStep?.("Готую таблиці…");
  S.ts = items.ts; S.markets = items.markets; S.orderMarkets = items.order_markets; S.days = items.days || 0;
  if (images) {
    S.images = images.items || {}; S.imgBase = images.base || "https://community.akamai.steamstatic.com/economy/image/";
    S.meta = images.meta || {}; S.crates = images.crates || {};
    S.tables = { rarities: images.rarities || [], types: images.types || [], weapons: images.weapons || [], collections: images.collections || [] };
  }
  const tradeIdx = TRADE_SITES.map(m => S.markets.indexOf(m));
  for (const r of items.rows) {
    const [n, ref, prices, orders, c24, c7, c30, st, sp, v24] = r;
    let best = null, bestM = null;
    prices.forEach((p, i) => { if (p && !tradeIdx.includes(i) && (best === null || p < best)) { best = p; bestM = S.markets[i]; } });
    let sell = null, sellM = null;
    orders.forEach((p, i) => { if (p && (sell === null || p > sell)) { sell = p; sellM = S.orderMarkets[i]; } });
    const row = { n, ref, p: prices, o: orders, c24, c7, c30, st, sp, v24: v24 || 0, best, bestM, sell, sellM, low: n.toLowerCase() };
    S.rows.push(row); S.byName.set(n, row);
  }
}

// ---------------------------------------------------------------- опис предмета

export function splitName(name) {
  let prefix = "", rest = name;
  for (const p of ["StatTrak™ ", "Souvenir "]) if (rest.startsWith(p)) { prefix = p; rest = rest.slice(p.length); }
  if (rest.startsWith("★ StatTrak™ ")) { prefix = "StatTrak™ "; rest = "★ " + rest.slice(12); }
  const m = rest.match(WEAR_RE);
  return { prefix, base: m ? rest.slice(0, -m[0].length) : rest, wear: m ? m[1] : null };
}

function table(kind, idx) { const t = S.tables[kind]; return t && idx != null && idx >= 0 ? t[idx] : null; }

function metaRow(name) {
  if (S.meta[name]) return S.meta[name];
  const { prefix, base, wear } = splitName(name);
  const cands = [];
  if (wear) cands.push(`${base} (${wear})`);
  cands.push(base);
  if (prefix === "StatTrak™ " && base.startsWith("★ ")) cands.push(`★ StatTrak™ ${base.slice(2)}` + (wear ? ` (${wear})` : ""));
  for (const w of WEARS) cands.push(`${base} (${w})`);
  for (const c of cands) if (S.meta[c]) return S.meta[c];
  return null;
}

export function info(name) {
  const { prefix, base, wear } = splitName(name);
  const m = metaRow(name);
  const out = { name, base, wear, wearUa: WEAR_UA[wear] || null, stattrak: prefix === "StatTrak™ ", souvenir: prefix === "Souvenir ",
    rarity: null, rarityUa: null, color: null, type: null, typeUa: null, weapon: null, minF: null, maxF: null, collection: null };
  if (m) {
    const r = table("rarities", m[0]);
    if (r && r.includes("|")) { [out.rarity, out.color] = r.split("|"); out.rarityUa = RARITY_UA[out.rarity] || out.rarity; }
    out.type = table("types", m[1]); out.typeUa = TYPE_UA[out.type] || out.type;
    out.weapon = table("weapons", m[2]); out.minF = m[3]; out.maxF = m[4];
    out.collection = table("collections", m[5]);
  }
  if (!out.type) {
    if (name.startsWith("Sticker |")) { out.type = "Sticker"; out.typeUa = "Наліпка"; }
    else if (/ Case$|Capsule|Package/.test(name)) { out.type = "Container"; out.typeUa = "Кейс / капсула"; }
  }
  return out;
}

export function imageUrl(name, size = "128fx96f") {
  let hash = S.images[name];
  if (!hash) {
    const { prefix, base, wear } = splitName(name);
    hash = S.images[`${base}${wear ? ` (${wear})` : ""}`] || S.images[base];
    if (!hash) for (const w of WEARS) if ((hash = S.images[`${base} (${w})`])) break;
    if (!hash && prefix) hash = S.images[name.replace(prefix, "")];
  }
  if (!hash) return null;
  if (hash.startsWith("http")) return hash;
  return `${S.imgBase}${hash}/${size}`;
}

// ---------------------------------------------------------------- історія (одна частина з 256)

export function shardOf(name) {
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(name)) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0; }
  return h % 256;
}
const shardCache = new Map();
export function loadShard(i) {
  if (!shardCache.has(i)) shardCache.set(i, getGz(`web/hist/${i.toString(16).padStart(2, "0")}.json.gz`).catch(e => { shardCache.delete(i); throw e; }));
  return shardCache.get(i);
}
/** Історія предмета: {days:[дата], daily:{ref,skinport,...:[ціна]}, hours:[ts], hourly:{...}} */
export async function history(name) {
  const part = await loadShard(shardOf(name));
  return { days: part.days, daily: part.items[name] || {}, hours: part.hours || [], hourly: (part.hourly || {})[name] || {} };
}

/** Точки [ts(мс), ціна] для серії за період днів (≤3 — погодинно). */
export function seriesPoints(h, key, days) {
  const pts = [];
  if (days <= 3) {
    (h.hourly[key] || []).forEach((v, i) => { if (v != null) pts.push([h.hours[i] * 1000, v]); });
    return pts;
  }
  const arr = h.daily[key] || [];
  const border = Date.now() - days * 86400e3;
  arr.forEach((v, i) => {
    const t = Date.parse(h.days[i] + "T12:00:00Z");
    if (v != null && (days > 5000 || t >= border)) pts.push([t, v]);
  });
  // поки денних точок мало — доповнюємо погодинними за останні 3 дні
  if (pts.length < 8) {
    const hp = []; (h.hourly[key] || []).forEach((v, i) => { if (v != null) hp.push([h.hours[i] * 1000, v]); });
    const first = hp.length ? hp[0][0] : Infinity;
    return pts.filter(p => p[0] < first).concat(hp);
  }
  return pts;
}

// ---------------------------------------------------------------- варіанти якості

export function wearVariants(name) {
  const { prefix, base } = splitName(name);
  return WEARS.map(w => {
    const full = `${prefix}${base} (${w})`;
    const r = S.byName.get(full);
    return { wear: w, name: full, row: r || null, current: full === name };
  });
}
export function kindVariants(name) {
  const { prefix, base, wear } = splitName(name);
  const tail = wear ? ` (${wear})` : "";
  const knife = base.startsWith("★ ");
  const list = [
    { label: "Звичайний", name: base + tail },
    { label: "StatTrak™", name: knife ? `★ StatTrak™ ${base.slice(2)}${tail}` : `StatTrak™ ${base}${tail}` },
    { label: "Souvenir", name: `Souvenir ${base}${tail}` },
  ].filter(v => S.byName.has(v.name) || v.name === name);
  return list.length > 1 ? list.map(v => ({ ...v, row: S.byName.get(v.name), current: v.name === name })) : [];
}

// ---------------------------------------------------------------- валюта

export const CUR = { code: localStorage.getItem("cur") || "USD", rate: Number(localStorage.getItem("uah_rate")) || 41.5 };
export async function loadRate() {
  try {
    const r = await fetch("https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?valcode=USD&json");
    const j = await r.json();
    if (j?.[0]?.rate) { CUR.rate = j[0].rate; localStorage.setItem("uah_rate", String(CUR.rate)); }
  } catch { /* лишаємо збережений курс */ }
}
export function money(v, digits = 2) {
  if (v == null || isNaN(v)) return "—";
  if (CUR.code === "UAH") return (v * CUR.rate).toLocaleString("uk-UA", { maximumFractionDigits: v * CUR.rate >= 1000 ? 0 : 2, minimumFractionDigits: v * CUR.rate >= 1000 ? 0 : 2 }) + " ₴";
  const s = Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return (v < 0 ? "−$" : "$") + s;
}
export function pct(v, digits = 1) {
  if (v == null || isNaN(v)) return "—";
  return (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(digits) + "%";
}
export const cls = v => (v == null ? "muted" : v > 0.05 ? "up" : v < -0.05 ? "down" : "muted");

// ---------------------------------------------------------------- збереження в браузері

export const store = {
  get(key, def) { try { const v = JSON.parse(localStorage.getItem("cs2t_" + key)); return v ?? def; } catch { return def; } },
  set(key, val) { localStorage.setItem("cs2t_" + key, JSON.stringify(val)); },
};
