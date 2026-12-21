// Спільний код для Cloudflare Pages Functions (вхід через Steam і інвентар). Той самий, що в worker/index.js.
const STEAM_OPENID = "https://steamcommunity.com/openid/login";
const UA = "Mozilla/5.0 (compatible; CS2Tracker/1.0)";

export function json(data, status = 200, extra = {}) {
  return new Response(JSON.stringify(data), {
    status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...extra },
  });
}

// ---------------------------------------------------------------- вхід через Steam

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
  // return_to має вказувати саме на нас — інакше це підробка
  if (!(q.get("openid.return_to") || "").startsWith(`${url.origin}/auth/steam/callback`)) return fail("bad");
  const claimed = (q.get("openid.claimed_id") || "").match(/^https:\/\/steamcommunity\.com\/openid\/id\/(\d{17})$/);
  if (!claimed) return fail("bad");
  // Перевіряємо підпис безпосередньо в Steam
  const body = new URLSearchParams();
  for (const [k, v] of q) if (k.startsWith("openid.")) body.set(k, v);
  body.set("openid.mode", "check_authentication");
  const r = await fetch(STEAM_OPENID, {
    method: "POST", body, headers: { "content-type": "application/x-www-form-urlencoded", "user-agent": UA },
  });
  const text = await r.text();
  if (!/is_valid\s*:\s*true/.test(text)) return fail("bad");
  return Response.redirect(`${url.origin}/#/login/${claimed[1]}`, 302);
}

// ---------------------------------------------------------------- інвентар

export async function inventory(steamid, ctx) {
  const cache = caches.default;
  const key = new Request(`https://cache.cs2tracker/inventory/${steamid}`);
  const hit = await cache.match(key);
  if (hit) return hit;

  const counts = {};
  let start = null, total = 0;
  for (let page = 0; page < 10; page++) {
    const api = `https://steamcommunity.com/inventory/${steamid}/730/2?l=english&count=2000` + (start ? `&start_assetid=${start}` : "");
    let r;
    for (let attempt = 0; attempt < 3; attempt++) {      // Steam іноді просить зачекати (429) — пробуємо ще
      r = await fetch(api, { headers: { "user-agent": UA, accept: "application/json" } });
      if (r.status !== 429) break;
      await new Promise(ok => setTimeout(ok, 1500 * (attempt + 1)));
    }
    if (r.status === 403 || r.status === 401) return json({ error: "private" }, 200);
    if (r.status === 429) return json({ error: "rate_limit" }, 200);
    if (!r.ok) return json({ error: "steam", status: r.status }, 200);
    const data = await r.json().catch(() => null);
    if (!data) return json({ error: "private" }, 200);
    if (!data.assets || !data.descriptions) break;     // порожній інвентар
    const desc = new Map(data.descriptions.map(d => [`${d.classid}_${d.instanceid}`, d]));
    for (const a of data.assets) {
      const d = desc.get(`${a.classid}_${a.instanceid}`);
      total += 1;
      if (!d || !d.marketable) continue;
      counts[d.market_hash_name] = (counts[d.market_hash_name] || 0) + Number(a.amount || 1);
    }
    if (!data.more_items || !data.last_assetid) break;
    start = data.last_assetid;
  }
  const res = json({ steamid, total, items: counts, ts: Math.floor(Date.now() / 1000) }, 200,
    { "cache-control": "public, max-age=300" });
  ctx.waitUntil(cache.put(key, res.clone()));
  return res;
}
