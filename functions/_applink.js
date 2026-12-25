// Зв'язок із програмою CS2 Skin Tracker на ПК власника.
// Навіщо: Steam показує стороннім не всі предмети, а програма, де власник увійшов у Steam, бачить усі.
// Програма передає сюди ЛИШЕ назви й кількість. Вхід у Steam (cookie) не залишає ПК.
//
// Як підключається: програма створює випадковий ключ і відкриває сайт із його відбитком (sha256).
// Власник, який увійшов на сайті через Steam, підтверджує — і відбиток прив'язується до його SteamID.
// Сам ключ на сайті не зберігається; ним можна тільки надіслати список, прочитати нічого не можна.
import { json, validId, sessionId, inventory, cleanItems, cleanStickers } from "./_steam.js";

const LINK_TTL = 400 * 86400;
const LIST_TTL = 30 * 86400;
const MAX_BODY = 600_000;
export const validHash = h => /^[0-9a-f]{64}$/.test(String(h || ""));

async function hashOf(text) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");
}

/** Хто надсилає: ключ програми → {hash, steamid} або null. */
async function appOwner(request, env) {
  const m = (request.headers.get("authorization") || "").match(/^Bearer ([\w-]{43,86})$/);
  if (!m) return null;
  const hash = await hashOf(m[1]);
  const steamid = await env.INV.get(`link:${hash}`);
  return validId(steamid) ? { hash, steamid } : null;
}

/** /api/app-link: POST — підтвердити на сайті, DELETE — відключити (сайт або програма), GET — програма питає, чи підключено. */
export async function appLink(request, env) {
  if (!env.INV || !env.SESSION_SECRET) return json({ error: "off" }, 503);
  if (request.method === "GET") {
    const who = await appOwner(request, env);
    return who ? json({ ok: true, steamid: who.steamid }) : json({ error: "not_linked" }, 401);
  }
  if (request.method === "DELETE" && request.headers.has("authorization")) {
    const who = await appOwner(request, env);
    if (!who) return json({ error: "not_linked" }, 401);
    return unlink(env, who.steamid);
  }
  if (request.method !== "POST" && request.method !== "DELETE") return json({ error: "method" }, 405);
  // далі — лише зі сторінки сайту і лише тому, хто увійшов
  if (request.headers.get("origin") !== new URL(request.url).origin) return json({ error: "origin" }, 403);
  const steamid = await sessionId(request, env);
  if (!validId(steamid)) return json({ error: "auth" }, 401);
  if (request.method === "DELETE") return unlink(env, steamid);
  const body = await request.json().catch(() => null);
  if (!validHash(body?.hash)) return json({ error: "bad" }, 400);
  const old = await env.INV.get(`applink:${steamid}`);
  if (old && old !== body.hash) await env.INV.delete(`link:${old}`);      // одна програма на акаунт
  await env.INV.put(`link:${body.hash}`, steamid, { expirationTtl: LINK_TTL });
  await env.INV.put(`applink:${steamid}`, body.hash, { expirationTtl: LINK_TTL });
  return json({ ok: true });
}

async function unlink(env, steamid) {
  const old = await env.INV.get(`applink:${steamid}`);
  if (old) await env.INV.delete(`link:${old}`);
  await env.INV.delete(`applink:${steamid}`);
  await env.INV.delete(`app:${steamid}`);
  return json({ ok: true });
}

/** POST /api/app-inventory {steamid, items:{назва:кількість}, stickers} — повний список від програми. */
export async function appInventory(request, env) {
  if (request.method !== "POST") return json({ error: "method" }, 405);
  if (!env.INV) return json({ error: "off" }, 503);
  if (Number(request.headers.get("content-length") || 0) > MAX_BODY) return json({ error: "too_big" }, 413);
  const who = await appOwner(request, env);
  if (!who) return json({ error: "not_linked" }, 401);
  const text = await request.text();
  if (text.length > MAX_BODY) return json({ error: "too_big" }, 413);
  let body = null;
  try { body = JSON.parse(text); } catch { /* нижче */ }
  if (!body || !body.items || typeof body.items !== "object" || Array.isArray(body.items)) return json({ error: "bad" }, 400);
  if (body.steamid !== who.steamid) return json({ error: "other_account" }, 409);
  const items = cleanItems(body.items);
  const pub = await env.INV.get(`inv:${who.steamid}`, "json").catch(() => null);
  const rec = { items, stickers: cleanStickers(body.stickers, items), base: pub?.items || {}, ts: Math.floor(Date.now() / 1000) };
  await env.INV.put(`app:${who.steamid}`, JSON.stringify(rec), { expirationTtl: LIST_TTL });
  return json({ ok: true, count: Object.keys(items).length });
}

/**
 * Об'єднати публічний список Steam (pub) зі списком програми (app).
 * app.base — що було видно публічно, коли програма надіслала список; решта — приховане.
 * Коли Steam відкриває прихований скін, публічна кількість росте, і приховану на стільки ж зменшуємо —
 * тому двічі нічого не рахується, а проданий публічний скін зникає, навіть якщо програма вимкнена.
 */
export function mergeLists(pub, app) {
  if (!app?.items) return pub;
  if (!pub?.items) return { items: { ...app.items }, stickers: app.stickers || {}, hidden: 0, ts: app.ts, app: { ts: app.ts } };
  const items = { ...pub.items }, stickers = { ...(pub.stickers || {}) };
  let left = pub.hidden || 0;
  // Steam каже, що прихованого вже немає, і це новіше за список програми — беремо лише публічний
  if (!(left === 0 && pub.ts > app.ts)) {
    for (const [name, total] of Object.entries(app.items)) {
      const before = app.base?.[name] || 0, now = pub.items[name] || 0;
      const extra = Math.max(0, total - before) - Math.max(0, now - before);
      if (extra <= 0) continue;
      items[name] = now + extra;
      left -= extra;
      if (app.stickers?.[name]) stickers[name] = app.stickers[name];
    }
  }
  return { ...pub, items, stickers, hidden: Math.max(0, left), app: { ts: app.ts } };
}

/** Інвентар для сайту: публічний список Steam + приховане від програми. */
export async function inventoryFull(steamid, ctx, env) {
  const res = await inventory(steamid, ctx, env);
  const app = env.INV ? await env.INV.get(`app:${steamid}`, "json").catch(() => null) : null;
  if (!app) return res;
  const pub = await res.json();
  if (pub.items) return json(mergeLists(pub, app));
  return json({ steamid, ...mergeLists(null, app), ...(pub.pending ? { pending: true } : {}) });
}
