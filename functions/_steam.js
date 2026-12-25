// Спільний серверний код (Cloudflare Pages Functions і worker/index.js):
// вхід через Steam (OpenID з перевіркою в Steam), профіль (нік + аватарка) і публічний CS2-інвентар.
// Жодних паролів і ключів: Steam сам показує сторінку входу, нам повертається лише SteamID.

const STEAM_OPENID = "https://steamcommunity.com/openid/login";
const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36";
const sleep = ms => new Promise(ok => setTimeout(ok, ms));

export const SECURITY_HEADERS = {
  "x-content-type-options": "nosniff",
  "referrer-policy": "strict-origin-when-cross-origin",
  "x-frame-options": "DENY",
  "cross-origin-resource-policy": "same-origin",
};

export function json(data, status = 200, extra = {}) {
  return new Response(JSON.stringify(data), {
    status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...SECURITY_HEADERS, ...extra },
  });
}

// SteamID64 звичайного акаунта: 7656119xxxxxxxxxx
export const validId = id => /^7656119\d{10}$/.test(String(id || ""));

// ---------------------------------------------------------------- сесія (підписане HttpOnly-cookie)
// Інвентар і профіль віддаємо лише тому, хто справді ввійшов через Steam у цьому браузері.
const COOKIE = "cs2t_sess";
const SESSION_DAYS = 30;
const enc = new TextEncoder();
async function hmac(secret, text) {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = new Uint8Array(await crypto.subtle.sign("HMAC", key, enc.encode(text)));
  return btoa(String.fromCharCode(...sig)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
function safeEqual(a, b) {
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}
export async function makeSession(env, steamid) {
  if (!env?.SESSION_SECRET) return null;
  const exp = Math.floor(Date.now() / 1000) + SESSION_DAYS * 86400;
  const body = `${steamid}.${exp}`;
  return `${COOKIE}=${body}.${await hmac(env.SESSION_SECRET, body)}; Path=/; Max-Age=${SESSION_DAYS * 86400}; HttpOnly; Secure; SameSite=Lax`;
}
export const clearSession = () => `${COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax`;
/** Повертає SteamID з cookie, null — немає/підроблене; "open" — секрет не налаштований (режим без сесій). */
export async function sessionId(request, env) {
  if (!env?.SESSION_SECRET) return "open";
  const m = (request.headers.get("cookie") || "").match(new RegExp(`(?:^|;\\s*)${COOKIE}=(\\d{17})\\.(\\d{9,11})\\.([\\w-]{43})`));
  if (!m || +m[2] < Date.now() / 1000) return null;
  return safeEqual(await hmac(env.SESSION_SECRET, `${m[1]}.${m[2]}`), m[3]) ? m[1] : null;
}
export async function allowed(request, env, id) {
  const who = await sessionId(request, env);
  return who === "open" || who === id;
}

// ---------------------------------------------------------------- вхід

export function steamRedirect(url) {
  const p = new URLSearchParams({
    "openid.ns": "http://specs.openid.net/auth/2.0",
    "openid.mode": "checkid_setup",
    "openid.return_to": `${url.origin}/auth/steam/callback`,
    "openid.realm": `${url.origin}/`,
    "openid.identity": "http://specs.openid.net/auth/2.0/identifier_select",
    "openid.claimed_id": "http://specs.openid.net/auth/2.0/identifier_select",
  });
  return Response.redirect(`${STEAM_OPENID}?${p}`, 302);
}

export async function steamCallback(url, env) {
  const q = url.searchParams;
  const fail = reason => Response.redirect(`${url.origin}/#/my?login=${reason}`, 302);
  if (q.get("openid.mode") !== "id_res") return fail("cancel");
  if (q.get("openid.return_to") !== `${url.origin}/auth/steam/callback`) return fail("bad");
  if (q.get("openid.op_endpoint") !== STEAM_OPENID) return fail("bad");
  const claimed = (q.get("openid.claimed_id") || "").match(/^https:\/\/steamcommunity\.com\/openid\/id\/(7656119\d{10})$/);
  if (!claimed || q.get("openid.identity") !== q.get("openid.claimed_id")) return fail("bad");
  const signed = (q.get("openid.signed") || "").split(",");
  for (const f of ["op_endpoint", "claimed_id", "identity", "return_to", "response_nonce", "assoc_handle"]) if (!signed.includes(f)) return fail("bad");
  const body = new URLSearchParams();
  for (const [k, v] of q) if (k.startsWith("openid.")) body.set(k, v);
  body.set("openid.mode", "check_authentication");
  const r = await fetch(STEAM_OPENID, { method: "POST", body, headers: { "content-type": "application/x-www-form-urlencoded", "user-agent": UA } });
  if (!/(^|\n)is_valid\s*:\s*true/.test(await r.text())) return fail("bad");
  const headers = new Headers({ location: `${url.origin}/#/login/${claimed[1]}`, "cache-control": "no-store", ...SECURITY_HEADERS });
  const cookie = await makeSession(env, claimed[1]);
  if (cookie) headers.append("set-cookie", cookie);
  return new Response(null, { status: 302, headers });
}

// ---------------------------------------------------------------- кеш

async function cached(key, ttl, ctx, make) {
  const cache = caches.default;
  const req = new Request(`https://cache.cs2tracker/${key}`);
  const hit = await cache.match(req);
  if (hit) return hit.json();
  const data = await make();
  if (data && !data.error) {
    const res = new Response(JSON.stringify(data), { headers: { "content-type": "application/json", "cache-control": `public, max-age=${ttl}` } });
    ctx.waitUntil(cache.put(req, res));
  }
  return data;
}

async function steamGet(url, tries = 4) {
  let r;
  for (let i = 0; i < tries; i++) {
    r = await fetch(url, { headers: { "user-agent": UA, accept: "application/json, text/xml, */*", "accept-language": "en-US,en;q=0.9" } });
    if (r.status !== 429 && r.status < 500) return r;
    await sleep(900 * (i + 1));
  }
  return r;
}

// ---------------------------------------------------------------- профіль (нік + аватарка)

export async function profile(steamid, ctx) {
  const data = await cached(`profile/${steamid}`, 6 * 3600, ctx, async () => {
    const r = await steamGet(`https://steamcommunity.com/profiles/${steamid}/?xml=1`, 3);
    if (!r.ok) return { error: "steam", status: r.status };
    const xml = await r.text();
    const tag = t => { const m = xml.match(new RegExp(`<${t}>(?:<!\\[CDATA\\[)?([\\s\\S]*?)(?:\\]\\]>)?</${t}>`)); return m ? m[1].trim() : null; };
    const name = tag("steamID");
    if (!name) return { error: "not_found" };
    return { steamid, name, avatar: tag("avatarFull") || tag("avatarMedium"), avatarSmall: tag("avatarMedium") || tag("avatarIcon") };
  });
  return json(data, 200, { "cache-control": "public, max-age=600" });
}

// ---------------------------------------------------------------- інвентар

// Наліпки й брелоки на предметі: Steam кладе їх в опис як <img title="Sticker: …">
export function extras(d) {
  const out = [];
  for (const x of d.descriptions || []) {
    const v = String(x.value || "");
    if (!/sticker_info|keychain_info|title="(Sticker|Charm|Patch): /.test(v + (x.name || ""))) continue;
    for (const m of v.matchAll(/title="(Sticker|Charm|Patch): ([^"]{1,120})"/g)) out.push(`${m[1]} | ${m[2].replace(/&amp;/g, "&").replace(/&#39;/g, "'")}`);
  }
  return out.slice(0, 8);
}
// Медалі, монети тощо (ні продати, ні обміняти) пропускаємо. Скін, який уже можна обміняти, лишаємо,
// навіть якщо Steam ще не дозволяє його продати.
export const sellable = d => !!(d.marketable || d.tradable);
function countNew(data, counts, stick = {}) {
  const desc = new Map(data.descriptions.map(d => [`${d.classid}_${d.instanceid}`, d]));
  for (const a of data.assets) {
    const d = desc.get(`${a.classid}_${a.instanceid}`);
    if (!d || !sellable(d)) continue;
    counts[d.market_hash_name] = (counts[d.market_hash_name] || 0) + Number(a.amount || 1);
    const e = extras(d);
    if (e.length) (stick[d.market_hash_name] ||= []).push(e);
  }
}

async function inventoryNew(steamid, tries = 4) {
  const counts = {}, stick = {};
  let start = null, total = 0, seen = 0;
  for (let page = 0; page < 10; page++) {
    const r = await steamGet(`https://steamcommunity.com/inventory/${steamid}/730/2?l=english&count=1000` + (start ? `&start_assetid=${start}` : ""), tries);
    if (r.status === 403 || r.status === 401) return { error: "private" };
    if (!r.ok) return { error: r.status === 429 ? "rate_limit" : "steam", status: r.status };
    const data = await r.json().catch(() => null);
    if (!data) return { error: "private" };
    total = Math.max(total, Number(data.total_inventory_count) || 0);
    seen += (data.assets || []).length;
    if (data.assets && data.descriptions) countNew(data, counts, stick);
    if (!data.more_items || !data.last_assetid) break;
    start = data.last_assetid;
  }
  // Steam рахує й приховані предмети (захист обміну), але в списку їх не віддає
  return { items: counts, stickers: stick, hidden: Math.max(0, total - seen) };
}

async function inventoryLegacy(steamid) {
  // стара адреса Steam — інколи відповідає, коли нова каже «зачекайте»
  const r = await steamGet(`https://steamcommunity.com/profiles/${steamid}/inventory/json/730/2?l=english`, 2);
  if (!r.ok) return { error: r.status === 429 ? "rate_limit" : "steam", status: r.status };
  const data = await r.json().catch(() => null);
  if (!data || data.success === false) return { error: "private" };
  const counts = {}, stick = {};
  const desc = data.rgDescriptions || {};
  for (const a of Object.values(data.rgInventory || {})) {
    const d = desc[`${a.classid}_${a.instanceid}`];
    if (!d || !sellable(d)) continue;
    counts[d.market_hash_name] = (counts[d.market_hash_name] || 0) + Number(a.amount || 1);
    const e = extras(d);
    if (e.length) (stick[d.market_hash_name] ||= []).push(e);
  }
  return { items: counts, stickers: stick };
}

// ---------------------------------------------------------------- запасний шлях через GitHub
// Steam часто блокує сервери Cloudflare («забагато запитів»). Тоді сервер просить завдання GitHub
// (.github/workflows/inventory.yml) завантажити публічний інвентар і передати його сюди (/api/inventory-push).
// SteamID у запиті зашифрований, щоб його не було видно в публічному журналі GitHub.
const REPO = "zotov20031844-prog/cs2-tracker-data";
const b64u = buf => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
async function encKey(secret) {
  const raw = await crypto.subtle.digest("SHA-256", enc.encode(secret + ":enc"));
  return crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["encrypt"]);
}
async function dispatch(env, steamid) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await encKey(env.PUSH_SECRET), enc.encode(JSON.stringify({ id: steamid, t: Math.floor(Date.now() / 1000) })));
  const req = b64u(iv) + "." + b64u(ct);
  const r = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/inventory.yml/dispatches`, {
    method: "POST",
    headers: { authorization: `Bearer ${env.GH_TOKEN}`, accept: "application/vnd.github+json", "user-agent": "cs2tracker", "x-github-api-version": "2022-11-28" },
    body: JSON.stringify({ ref: "main", inputs: { req } }),
  });
  return r.status === 204;
}
const relayReady = env => !!(env.INV && env.GH_TOKEN && env.PUSH_SECRET);

/** Лише розумні назви й кількості (дані приходять ззовні). */
export function cleanItems(raw) {
  const items = {};
  for (const [n, q] of Object.entries(raw).slice(0, 5000)) {
    if (typeof n === "string" && n.length <= 200 && n !== "__proto__") items[n] = Math.max(1, Math.min(100000, parseInt(q) || 1));
  }
  return items;
}
export function cleanStickers(st, items) {
  const out = {};
  if (!st || typeof st !== "object") return out;
  for (const [n, list] of Object.entries(st)) {
    if (!items[n] || !Array.isArray(list)) continue;
    out[n] = list.slice(0, 200).map(a => (Array.isArray(a) ? a.filter(x => typeof x === "string" && x.length <= 140).slice(0, 8) : [])).filter(a => a.length);
  }
  return out;
}

/** Приймає інвентар від завдання GitHub. */
export async function inventoryPush(request, env) {
  if (!env.INV || !env.PUSH_SECRET) return json({ error: "off" }, 503);
  if (!safeEqual(request.headers.get("x-push-key") || "", env.PUSH_SECRET)) return json({ error: "auth" }, 401);
  const body = await request.json().catch(() => null);
  if (!body || !validId(body.id)) return json({ error: "bad" }, 400);
  let rec;
  if (body.error === "private") rec = { error: "private", ts: Math.floor(Date.now() / 1000) };
  else {
    if (!body.items || typeof body.items !== "object") return json({ error: "bad" }, 400);
    const items = cleanItems(body.items);
    rec = { items, stickers: cleanStickers(body.stickers, items), hidden: Math.max(0, Math.min(100000, parseInt(body.hidden) || 0)), ts: Math.floor(Date.now() / 1000) };
  }
  await env.INV.put(`inv:${body.id}`, JSON.stringify(rec), { expirationTtl: 30 * 86400 });
  await env.INV.delete(`disp:${body.id}`);
  return json({ ok: true });
}

export async function inventory(steamid, ctx, env = {}) {
  const now = Math.floor(Date.now() / 1000);
  const saved = env.INV ? await env.INV.get(`inv:${steamid}`, "json").catch(() => null) : null;
  if (saved && now - saved.ts < 600) {                                   // свіже (до 10 хв) — віддаємо одразу
    return saved.items ? json({ steamid, items: saved.items, stickers: saved.stickers || {}, hidden: saved.hidden || 0, ts: saved.ts }) : json({ error: saved.error || "private" });
  }
  // є збережений список і працює запасний шлях — віддаємо його одразу, а свіжий підтягуємо у фоні
  if (saved?.items && relayReady(env)) {
    if (!(await env.INV.get(`disp:${steamid}`))) {
      const ok = await dispatch(env, steamid).catch(() => false);
      if (ok) await env.INV.put(`disp:${steamid}`, "1", { expirationTtl: 120 });
      else return json({ steamid, items: saved.items, stickers: saved.stickers || {}, hidden: saved.hidden || 0, ts: saved.ts, stale: true });
    }
    return json({ steamid, items: saved.items, stickers: saved.stickers || {}, hidden: saved.hidden || 0, ts: saved.ts, stale: true, pending: true });
  }
  const fresh = await cached(`inventory/${steamid}`, 300, ctx, async () => {
    let res = await inventoryNew(steamid, relayReady(env) ? 1 : 4);
    if (res.error && res.error !== "private" && !relayReady(env)) {
      const legacy = await inventoryLegacy(steamid);
      if (!legacy.error) res = legacy;
    }
    if (!res.error) res = { steamid, ...res, ts: now };
    return res;
  });
  if (fresh.items) {
    if (env.INV) ctx.waitUntil(env.INV.put(`inv:${steamid}`, JSON.stringify({ items: fresh.items, stickers: fresh.stickers || {}, hidden: fresh.hidden || 0, ts: fresh.ts }), { expirationTtl: 30 * 86400 }));
    return json({ steamid: fresh.steamid, items: fresh.items, stickers: fresh.stickers || {}, hidden: fresh.hidden || 0, ts: fresh.ts });
  }
  if (fresh.error === "private") return json({ error: "private" });
  if (relayReady(env)) {
    // просимо GitHub (не частіше ніж раз на 2 хв для одного акаунта)
    if (!(await env.INV.get(`disp:${steamid}`))) {
      const ok = await dispatch(env, steamid).catch(() => false);
      if (ok) await env.INV.put(`disp:${steamid}`, "1", { expirationTtl: 120 });
      else return saved?.items ? json({ steamid, items: saved.items, stickers: saved.stickers || {}, hidden: saved.hidden || 0, ts: saved.ts, stale: true }) : json({ error: "relay" });
    }
    return saved?.items ? json({ steamid, items: saved.items, stickers: saved.stickers || {}, hidden: saved.hidden || 0, ts: saved.ts, stale: true, pending: true }) : json({ pending: true });
  }
  if (saved?.items) return json({ steamid, items: saved.items, stickers: saved.stickers || {}, hidden: saved.hidden || 0, ts: saved.ts, stale: true });
  return json(fresh);
}
