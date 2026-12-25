// Завантажує публічний CS2-інвентар Steam для сайту, коли Steam блокує сервер Cloudflare.
// Запит зашифрований (AES-GCM), щоб SteamID не з'являвся в публічному журналі. Нічого не друкуємо.
import { createHash, createDecipheriv } from "node:crypto";

const token = process.env.CF_TOKEN || "";
if (!token) { console.log("Немає ключа — пропускаю"); process.exit(0); }
const push = createHash("sha256").update(`${token}:cs2t-push-v1`).digest("hex");
const key = createHash("sha256").update(`${push}:enc`).digest();
const fromB64u = s => Buffer.from(s.replace(/-/g, "+").replace(/_/g, "/"), "base64");

let req;
try {
  const [iv, data] = String(process.env.REQ || "").split(".").map(fromB64u);
  const d = createDecipheriv("aes-256-gcm", key, iv);
  d.setAuthTag(data.subarray(data.length - 16));
  req = JSON.parse(Buffer.concat([d.update(data.subarray(0, data.length - 16)), d.final()]).toString());
} catch { console.log("Неправильний запит"); process.exit(0); }
if (!/^7656119\d{10}$/.test(req.id) || Date.now() / 1000 - req.t > 600) { console.log("Запит застарів"); process.exit(0); }

const sleep = ms => new Promise(r => setTimeout(r, ms));
const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36";
async function get(url) {
  let r;
  for (let i = 0; i < 5; i++) {
    r = await fetch(url, { headers: { "user-agent": UA, accept: "application/json", "accept-language": "en-US,en;q=0.9" } });
    if (r.status !== 429 && r.status < 500) return r;
    await sleep(4000 * (i + 1));
  }
  return r;
}

let result = { id: req.id };
const counts = {}, stick = {};
function extras(d) {
  const out = [];
  for (const x of d.descriptions || []) {
    const v = String(x.value || "");
    for (const m of v.matchAll(/title="(Sticker|Charm|Patch): ([^"]{1,120})"/g)) out.push(`${m[1]} | ${m[2].replace(/&amp;/g, "&").replace(/&#39;/g, "'")}`);
  }
  return out.slice(0, 8);
}
// Медалі, монети тощо (назавжди не для продажу) пропускаємо. А от скін, який Steam ще тримає «немаркетабельним»
// після трейд-бану чи покупки, лишаємо: його можна обміняти або він має тимчасове обмеження продажу.
const sellable = d => !!(d.marketable || d.tradable || Number(d.market_marketable_restriction) > 0);
let start = null, ok = true, total = 0, seen = 0;
for (let page = 0; page < 10; page++) {
  const r = await get(`https://steamcommunity.com/inventory/${req.id}/730/2?l=english&count=2000` + (start ? `&start_assetid=${start}` : ""));
  if (r.status === 403 || r.status === 401) { result.error = "private"; ok = false; break; }
  if (!r.ok) { ok = false; break; }
  const data = await r.json().catch(() => null);
  if (!data) { result.error = "private"; ok = false; break; }
  total = Math.max(total, Number(data.total_inventory_count) || 0);
  seen += (data.assets || []).length;
  if (data.assets && data.descriptions) {
    const desc = new Map(data.descriptions.map(d => [`${d.classid}_${d.instanceid}`, d]));
    for (const a of data.assets) {
      const d = desc.get(`${a.classid}_${a.instanceid}`);
      if (!d || !sellable(d)) continue;
      counts[d.market_hash_name] = (counts[d.market_hash_name] || 0) + Number(a.amount || 1);
      const e = extras(d);
      if (e.length) (stick[d.market_hash_name] ||= []).push(e);
    }
  }
  if (!data.more_items || !data.last_assetid) break;
  start = data.last_assetid;
}
if (ok) { result.items = counts; result.stickers = stick; result.hidden = Math.max(0, total - seen); }
if (!ok && !result.error) { console.log("Steam не відповів"); process.exit(1); }

const r = await fetch("https://cs2tracker.pages.dev/api/inventory-push", {
  method: "POST", headers: { "content-type": "application/json", "x-push-key": push }, body: JSON.stringify(result),
});
console.log(r.ok ? "Передано на сайт" : `Сайт відповів ${r.status}`);
if (!r.ok) process.exit(1);
