// Спільний серверний код (Cloudflare Pages Functions і worker/index.js):
// вхід через Steam (OpenID з перевіркою в Steam), профіль (нік + аватарка) і публічний CS2-інвентар.
// Жодних паролів і ключів: Steam сам показує сторінку входу, нам повертається лише SteamID.

const STEAM_OPENID = "https://steamcommunity.com/openid/login";
const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36";
const sleep = ms => new Promise(ok => setTimeout(ok, ms));

export function json(data, status = 200, extra = {}) {
  return new Response(JSON.stringify(data), {
    status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...extra },
  });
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

export async function steamCallback(url) {
  const q = url.searchParams;
  const fail = reason => Response.redirect(`${url.origin}/#/my?login=${reason}`, 302);
  if (q.get("openid.mode") !== "id_res") return fail("cancel");
  if (!(q.get("openid.return_to") || "").startsWith(`${url.origin}/auth/steam/callback`)) return fail("bad");
  const claimed = (q.get("openid.claimed_id") || "").match(/^https:\/\/steamcommunity\.com\/openid\/id\/(\d{17})$/);
  if (!claimed) return fail("bad");
  const body = new URLSearchParams();
  for (const [k, v] of q) if (k.startsWith("openid.")) body.set(k, v);
  body.set("openid.mode", "check_authentication");
  const r = await fetch(STEAM_OPENID, { method: "POST", body, headers: { "content-type": "application/x-www-form-urlencoded", "user-agent": UA } });
  if (!/is_valid\s*:\s*true/.test(await r.text())) return fail("bad");
  return Response.redirect(`${url.origin}/#/login/${claimed[1]}`, 302);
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

function countNew(data, counts) {
  const desc = new Map(data.descriptions.map(d => [`${d.classid}_${d.instanceid}`, d]));
  for (const a of data.assets) {
    const d = desc.get(`${a.classid}_${a.instanceid}`);
    if (d && d.marketable) counts[d.market_hash_name] = (counts[d.market_hash_name] || 0) + Number(a.amount || 1);
  }
}

async function inventoryNew(steamid) {
  const counts = {};
  let start = null;
  for (let page = 0; page < 10; page++) {
    const r = await steamGet(`https://steamcommunity.com/inventory/${steamid}/730/2?l=english&count=1000` + (start ? `&start_assetid=${start}` : ""));
    if (r.status === 403 || r.status === 401) return { error: "private" };
    if (!r.ok) return { error: r.status === 429 ? "rate_limit" : "steam", status: r.status };
    const data = await r.json().catch(() => null);
    if (!data) return { error: "private" };
    if (data.assets && data.descriptions) countNew(data, counts);
    if (!data.more_items || !data.last_assetid) break;
    start = data.last_assetid;
  }
  return { items: counts };
}

async function inventoryLegacy(steamid) {
  // стара адреса Steam — інколи відповідає, коли нова каже «зачекайте»
  const r = await steamGet(`https://steamcommunity.com/profiles/${steamid}/inventory/json/730/2?l=english`, 2);
  if (!r.ok) return { error: r.status === 429 ? "rate_limit" : "steam", status: r.status };
  const data = await r.json().catch(() => null);
  if (!data || data.success === false) return { error: "private" };
  const counts = {};
  const desc = data.rgDescriptions || {};
  for (const a of Object.values(data.rgInventory || {})) {
    const d = desc[`${a.classid}_${a.instanceid}`];
    if (d && d.marketable) counts[d.market_hash_name] = (counts[d.market_hash_name] || 0) + Number(a.amount || 1);
  }
  return { items: counts };
}

export async function inventory(steamid, ctx) {
  const fresh = await cached(`inventory/${steamid}`, 300, ctx, async () => {
    let res = await inventoryNew(steamid);
    if (res.error && res.error !== "private") {
      const legacy = await inventoryLegacy(steamid);
      if (!legacy.error) res = legacy;
    }
    if (!res.error) res = { steamid, ...res, ts: Math.floor(Date.now() / 1000) };
    return res;
  });
  // запасна копія останнього вдалого інвентаря (на добу), якщо Steam тимчасово не відповідає
  const cache = caches.default, backup = new Request(`https://cache.cs2tracker/inventory-last/${steamid}`);
  if (fresh.items) {
    ctx.waitUntil(cache.put(backup, new Response(JSON.stringify(fresh), { headers: { "cache-control": "public, max-age=86400" } })));
    return json(fresh);
  }
  const old = await cache.match(backup);
  if (old && fresh.error !== "private") return json({ ...(await old.json()), stale: true });
  return json(fresh);
}
