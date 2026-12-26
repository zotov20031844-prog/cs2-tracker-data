// CS2 Tracker — сайт. Сторінки: Ринок, Топ рухів, Скін, Мої скіни, Бажане, Кейси, Порівняння, Калькулятори, Угоди.
import {
  S, loadAll, info, splitName, history, seriesPoints, wearVariants, kindVariants, loadShard, shardOf,
  MARKET_TITLES, MARKET_KIND, MARKET_LINKS, WEARS, WEAR_UA, WEAR_SHORT, WEAR_FLOATS, RARITY_UA, TYPE_UA,
  CUR, loadRate, money, pct, cls, store,
} from "./data.js";
import { seriesFor, resolvePeriod, change, priceAt, points, sumPoints, addDays, dayOf } from "./period.js";
import { lang, setLang, startI18n } from "./i18n.js";
import { DEFAULT_FEES, TRADE_SITES, sellOptions, dealVerdict, tradeup, nextRarity, RARITY_ORDER, fifoPnl, watchStatus } from "./calc.js";
import {
  esc, $, $$, itemHref, toast, photo, nameCell, chg, spark, lineChart, autocomplete, modal, sortableTable,
} from "./ui.js";

const app = $("#app");
const MAX_COMPARE = 3;
const accent = () => getComputedStyle(document.body).getPropertyValue("--accent").trim() || "#ff7a1a";
const SERIES_COLORS = { ref: "#ff7a1a", skinport: "#6ea8ff", csgomarket: "#c084fc", csfloat: "#3ddc97" };
const SERIES_TITLES = { ref: "Ринкова ціна", skinport: "Skinport", csgomarket: "Market.CSGO", csfloat: "CSFloat" };


// ================================================================== запуск (init() викликається в кінці файлу)

async function init() {
  setupSidebar();
  try {
    await loadAll(t => ($("#loader-text").textContent = t));
  } catch (e) {
    app.innerHTML = `<div class="empty"><b>Не вдалося завантажити ціни</b>Перевірте інтернет і оновіть сторінку.<br><small class="muted">${esc(e.message)}</small></div>`;
    $("#status").textContent = "Немає з'єднання";
    return;
  }
  loadRate();
  const d = new Date(S.ts * 1000);
  $("#status").innerHTML = `<span class="live"></span><div>Ціни оновлено <b>${d.toLocaleString("uk-UA", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</b><br>${S.rows.length.toLocaleString("uk-UA")} предметів · ${S.markets.length} маркетів</div>`;
  addEventListener("hashchange", route);
  route();
  checkWatch();
  steamSync();          // інвентар підтягується сам при кожному відкритті сайту
}

// ================================================================== вхід через Steam (OpenID)
// Сайт відправляє на офіційну сторінку входу Steam. Пароль бачить лише Steam, нам повертається тільки SteamID.
const STEAM_SVG = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2a10 10 0 0 0-9.96 9.04l5.35 2.21a2.83 2.83 0 0 1 1.6-.49l2.39-3.46v-.05a3.78 3.78 0 1 1 3.78 3.78h-.09l-3.4 2.43v.13a2.84 2.84 0 0 1-5.62.56L2.3 14.6A10 10 0 1 0 12 2zm-4.72 15.18-1.23-.5a2.13 2.13 0 1 0 1.17-2.9l1.27.52a1.57 1.57 0 1 1-1.2 2.9zm9.73-7.86a2.52 2.52 0 1 0-2.52 2.52 2.52 2.52 0 0 0 2.52-2.52zm-4.4 0a1.89 1.89 0 1 1 1.88 1.89 1.89 1.89 0 0 1-1.88-1.89z"/></svg>`;

// Сайт на Cloudflare має свій сервер (/auth, /api): вхід перевіряється там, інвентар вантажиться сам.
const SERVER = new URLSearchParams(location.search).has("server") ||
  !(location.hostname.endsWith("github.io") || ["localhost", "127.0.0.1", ""].includes(location.hostname));
const steamButton = (text = "Увійти через Steam") => `<a class="btn steam" href="/auth/steam">${STEAM_SVG}<span>${text}</span></a>`;
const loggedIn = () => store.get("steam_login", null);

async function steamProfile(id) {
  const cachedP = store.get("steam_profile", null);
  if (cachedP && cachedP.steamid === id && Date.now() / 1000 - (cachedP.t || 0) < 6 * 3600) return cachedP;
  if (!SERVER) return { steamid: id, name: "Steam " + id.slice(-5) };
  try {
    const p = await (await fetch(`/api/profile/${id}`)).json();
    if (p && p.name) { const v = { steamid: id, name: String(p.name).slice(0, 64), avatar: p.avatar, avatarSmall: p.avatarSmall, t: Date.now() / 1000 }; store.set("steam_profile", v); return v; }
  } catch { /* лишаємо без ніка */ }
  return cachedP && cachedP.steamid === id ? cachedP : { steamid: id, name: "Гравець Steam" };
}
// аватарка лише з серверів Steam
const safeAvatar = u => (typeof u === "string" && /^https:\/\/([\w-]+\.)*steamstatic\.com\/[\w./-]+$/.test(u) ? u : "");

const syncTime = t => new Date(t * 1000).toLocaleString("uk-UA", { ...(Date.now() / 1000 - t > 12 * 3600 ? { day: "2-digit", month: "2-digit" } : {}), hour: "2-digit", minute: "2-digit" });
function syncText() {
  const s = store.get("steam_sync", null);
  if ((SYNC.busy || SYNC.waiting) && !s?.ok) return "Підтягую інвентар зі Steam…";
  if ((SYNC.busy || SYNC.waiting) && s?.ok) return `Показую інвентар з ${syncTime(s.t)} · оновлюю у фоні…`;
  if (!s) return "Інвентар ще не завантажено";
  const t = syncTime(s.t);
  return s.ok ? `Інвентар оновлено о ${t}` : `Steam не відповів о ${t}, спробую ще`;
}

async function renderSteamBox() {
  const box = $("#userchip");
  const id = loggedIn();
  if (!id) { box.innerHTML = steamButton(); return; }
  const draw = p => {
    const s = store.get("steam_sync", null);
    const av = safeAvatar(p.avatarSmall || p.avatar);
    box.innerHTML = `<div class="user-chip" id="uchip" title="${esc(syncText())}">${av ? `<img class="avatar" src="${esc(av)}" alt="" data-retry="1">` : `<span class="ava"></span>`}
      <span class="nick">${esc(p.name)}</span><span class="sync ${SYNC.busy || SYNC.waiting ? "busy" : s && !s.ok ? "err" : ""}"></span><span class="chev">▾</span>
      <div class="user-menu"><div class="who">Ви ввійшли через Steam<br>${esc(syncText())}</div>
        <a href="#/my">${STEAM_SVG.replace("<svg", '<svg width="16" height="16"')} Мої скіни</a>
        <a href="https://steamcommunity.com/profiles/${id}" target="_blank" rel="noopener noreferrer">↗ Профіль у Steam</a>
        ${s?.app ? `<a id="um-app" title="Програма на ПК передає повний список">⇄ Відключити програму (список о ${syncTime(s.app)})</a>` : ""}
        <a class="out" id="um-out">⎋ Вийти</a></div></div>`;
    const chip = $("#uchip");
    chip.onclick = e => { if (!e.target.closest(".user-menu")) chip.classList.toggle("open"); };
    $("#um-app")?.addEventListener("click", disconnectApp);
    $("#um-out").onclick = () => {
      if (SERVER) fetch("/auth/logout", { method: "POST" }).catch(() => {});
      store.set("steam_login", null); store.set("steam_profile", null); store.set("steam_sync", null);
      store.set("my", store.get("my", []).filter(x => x.source !== "steam"));
      renderSteamBox(); route();
    };
  };
  const quick = store.get("steam_profile", null);
  draw(quick && quick.steamid === id ? quick : { steamid: id, name: "Steam…" });
  draw(await steamProfile(id));
}
document.addEventListener("click", e => { if (!e.target.closest("#uchip")) $("#uchip")?.classList.remove("open"); });

function setupSidebar() {
  renderSteamBox();
  // телефон: кнопка «Ще» в нижньому меню
  $("#nav-more").onclick = e => { e.stopPropagation(); document.body.classList.toggle("more-open"); };
  document.addEventListener("click", e => { if (!e.target.closest("#nav-more")) document.body.classList.remove("more-open"); });
  // підписи колонок для таблиць-карток на телефоні
  const label = root => $$("table.t", root).forEach(t => {
    const th = $$("thead th", t).map(h => h.textContent.replace(/[↓↑]/g, "").trim());
    if (!th.length) return;
    $$("tbody tr", t).forEach(tr => { let i = 0; for (const td of tr.children) { if (!td.hasAttribute("data-l")) td.setAttribute("data-l", th[i] || ""); i += td.colSpan || 1; } });
  });
  let lq = 0;
  new MutationObserver(() => { if (!lq) lq = requestAnimationFrame(() => { lq = 0; label(document); }); }).observe(document.body, { childList: true, subtree: true });
  startI18n();
  $$("#lang-seg button").forEach(b => {
    b.classList.toggle("on", b.dataset.lang === lang());
    b.onclick = () => { if (b.dataset.lang !== lang()) setLang(b.dataset.lang); };
  });
  $$("#currency-seg button").forEach(b => {
    b.classList.toggle("on", b.dataset.cur === CUR.code);
    b.onclick = () => {
      CUR.code = b.dataset.cur; localStorage.setItem("cur", CUR.code);
      $$("#currency-seg button").forEach(x => x.classList.toggle("on", x === b));
      route();
    };
  });
}

function pageLogin(id) {
  location.replace("#/my");
  if (!/^\d{17}$/.test(id)) return;
  if (loggedIn() !== id) {
    store.set("my", store.get("my", []).filter(x => x.source !== "steam"));
    store.set("steam_sync", null);
  }
  store.set("steam_login", id); store.set("steam_profile", null);
  renderSteamBox(); toast("Ви ввійшли через Steam");
  steamSync(true);
  const wait = store.get("connect_wait", null);              // підключення програми чекало на вхід
  if (wait && Date.now() / 1000 - wait.t < 900) location.replace("#/connect/" + wait.hash);
}

// ---------------------------------------------------------------- програма на ПК передає повний список
// Програма відкриває #/connect/<відбиток ключа>. Підтвердження прив'язує її до вашого SteamID (functions/_applink.js).
const APP_URL = "https://github.com/zotov20031844-prog/cs2-tracker-data/releases/latest";
function pageConnect(hash) {
  location.replace("#/my");
  if (!/^[0-9a-f]{64}$/.test(hash)) { toast("Неправильне посилання програми"); return; }
  if (!loggedIn()) {
    store.set("connect_wait", { hash, t: Date.now() / 1000 });
    modal(`<h3>Підключення програми</h3><p class="hint">Спершу увійдіть на сайті через Steam, тим самим акаунтом, що й у програмі.</p><div class="row">${steamButton()}<button class="btn ghost" data-close>Скасувати</button></div>`);
    return;
  }
  store.set("connect_wait", null);
  modal(`<h3>Підключити програму CS2 Skin Tracker?</h3>
    <p class="hint">Програма на вашому ПК надсилатиме сюди список скінів разом із тими, які Steam ховає від сайтів. Надсилаються лише назви, кількість і наліпки.</p>
    <p>Код має бути такий самий, як у програмі: <b class="linkcode">${hash.slice(0, 6).toUpperCase()}</b></p>
    <p class="hint">Якщо ви не натискали «Передавати на сайт» у програмі, скасуйте.</p>
    <div class="row"><button class="btn primary" id="cn-ok">Підключити</button><button class="btn ghost" data-close>Скасувати</button></div>`,
  (bg, close) => {
    $("#cn-ok", bg).onclick = async () => {
      $("#cn-ok", bg).disabled = true;
      let r = null;
      try { r = await (await fetch("/api/app-link", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ hash }) })).json(); } catch { /* нижче */ }
      close();
      if (r?.ok) {
        toast("Програму підключено");
        // програма надішле список за хвилину-дві — підтягуємо, щойно він з'явиться
        for (const s of [45, 90, 150, 240]) setTimeout(() => steamSync(true), s * 1000);
      } else if (r?.error === "auth") {
        store.set("connect_wait", { hash, t: Date.now() / 1000 });
        store.set("steam_login", null); renderSteamBox(); route();
        toast("Увійдіть через Steam ще раз, і підключення продовжиться");
      } else toast("Не вдалося підключити, спробуйте ще раз");
    };
  });
}
async function disconnectApp() {
  let r = null;
  try { r = await (await fetch("/api/app-link", { method: "DELETE" })).json(); } catch { /* нижче */ }
  toast(r?.ok ? "Програму відключено" : "Не вдалося відключити, спробуйте ще раз");
  if (r?.ok) steamSync(true);
}

// Посилання #/add/["назва","назва"] — додати кілька скінів одразу. Без підтвердження нічого не додається,
// а скіни, які вже є в списку, пропускаються.
function pageAddList(arg) {
  location.replace("#/my");
  let names = [];
  try { names = JSON.parse(arg); } catch { /* зіпсоване посилання */ }
  const have = new Set(store.get("my", []).map(x => x.name));
  names = [...new Set(Array.isArray(names) ? names : [])].filter(n => typeof n === "string" && S.byName.has(n)).slice(0, 50);
  const fresh = names.filter(n => !have.has(n));
  if (!fresh.length) { toast(names.length ? "Ці скіни вже є у вашому списку" : "У посиланні немає відомих скінів"); return; }
  modal(`<h3>Додати скіни: ${fresh.length} шт.</h3>
    <div class="addlist">${fresh.map((n, i) => `<label class="chk"><input type="checkbox" data-i="${i}" checked>${nameCell(n)}<b>${money(S.byName.get(n).ref ?? S.byName.get(n).best)}</b></label>`).join("")}</div>
    <div class="row"><button class="btn primary" id="al-ok">Додати вибрані</button><button class="btn ghost" data-close>Скасувати</button></div>`,
  (bg, close) => {
    $("#al-ok", bg).onclick = () => {
      const picked = $$("input:checked", bg).map(x => fresh[+x.dataset.i]);
      const my = store.get("my", []), now = Date.now() / 1000;
      for (const n of picked) if (!my.some(x => x.name === n)) my.push({ name: n, qty: 1, buy: null, added: now, addPrice: S.byName.get(n).ref ?? null, source: "manual" });
      store.set("my", my); close(); toast(`Додано: ${picked.length}`); route();
    };
  });
}

// ---------------------------------------------------------------- автоматичне підтягування інвентаря

const SYNC = { busy: false, waiting: false, timer: null, tries: 0 };
async function steamSync(force = false) {
  const id = loggedIn();
  if (!id || !SERVER || SYNC.busy) return;
  const last = store.get("steam_sync", null);
  if (!force && last?.ok && !last.stale && Date.now() / 1000 - (last.checked || last.t) < 600) return;      // частіше ніж раз на 10 хв не треба
  const wasWaiting = SYNC.waiting;
  SYNC.busy = true; renderSteamBox(); if (!wasWaiting) refreshMy();
  let res = null;
  try {
    const r = await fetch(`/api/inventory/${id}`, { headers: { accept: "application/json" } });
    res = await r.json();
  } catch { res = { error: "network" }; }
  SYNC.busy = false;
  if (res?.error === "auth") {                 // сесія закінчилась або вхід був на іншому пристрої — треба увійти знову
    store.set("steam_login", null); store.set("steam_sync", null);
    renderSteamBox(); refreshMy();
    toast("Увійдіть через Steam ще раз, щоб підтягнути інвентар");
    return;
  }
  if (res && res.items && typeof res.items === "object") {
    const m = mergeInventory(res.items, res.stickers && typeof res.stickers === "object" ? res.stickers : {});
    const nowS = Math.floor(Date.now() / 1000);
    // t — коли Steam справді віддав список (а не коли його показав браузер), checked — коли ми питали востаннє
    store.set("steam_sync", { t: Number(res.ts) || nowS, checked: nowS, ok: true, count: m.total, stale: !!res.stale,
      hidden: Math.max(0, parseInt(res.hidden) || 0), app: Number(res.app?.ts) || null });
    if (m.added && last?.ok) toast(`Нові предмети в інвентарі: ${m.added}`);
  }
  if (res?.pending) {
    // Steam заблокував сервер — інвентар завантажує запасний шлях (до хвилини). Тихо питаємо ще раз.
    SYNC.waiting = true;
    if (SYNC.tries++ < 20) { clearTimeout(SYNC.timer); SYNC.timer = setTimeout(() => steamSync(true), 8000); }
    else { SYNC.waiting = false; SYNC.tries = 0; }
    renderSteamBox(); if (!wasWaiting || res.items) refreshMy();
    return;
  } else if (res?.items) {
    SYNC.waiting = false; SYNC.tries = 0;
  } else {
    SYNC.waiting = false;
    store.set("steam_sync", { t: Math.floor(Date.now() / 1000), ok: false, error: res?.error === "private" ? "private" : "busy" });
    if (res?.error !== "private" && SYNC.tries < 6) {                          // тихо пробуємо ще: 30 с, 1 хв, 2 хв…
      clearTimeout(SYNC.timer);
      SYNC.timer = setTimeout(() => steamSync(true), 30000 * 2 ** SYNC.tries++);
    }
  }
  renderSteamBox(); refreshMy();
}
// сайт може бути відкритий годинами: перевіряємо інвентар кожні 15 хв і щойно ви повернулись на вкладку
setInterval(() => { if (!document.hidden && !SYNC.waiting) steamSync(); }, 15 * 60e3);
document.addEventListener("visibilitychange", () => { if (!document.hidden && S.ts && !SYNC.waiting) steamSync(); });
function refreshMy() { if ($(".modal-bg")) return;                       // не перемальовуємо сторінку під відкритим діалогом
  if (location.hash.startsWith("#/my")) route(); }

function mergeInventory(counts, stickers = {}) {
  const my = store.get("my", []);
  const now = Date.now() / 1000;
  let added = 0;
  const names = new Set(Object.keys(counts).filter(n => S.byName.has(n)));
  for (const n of names) {
    const q = Math.max(1, Math.min(10000, parseInt(counts[n]) || 1));
    const ex = my.find(x => x.name === n);
    const st = Array.isArray(stickers[n]) ? stickers[n].slice(0, 200).map(a => a.filter(x => typeof x === "string").slice(0, 8)) : [];
    if (ex) {
      // sq — скільки бачить Steam, pend — скільки ви додали самі, бо Steam їх поки ховає (захист обміну).
      // Коли Steam відкриває прихований скін, він переходить із pend у sq і не рахується двічі.
      const was = ex.source === "steam" ? ex.sq ?? ex.qty : 0;
      const pend = ex.source === "steam" ? ex.pend || 0 : ex.qty;
      const more = Math.max(0, q - was);
      Object.assign(ex, { sq: q, pend: Math.max(0, pend - more), stickers: st, source: "steam" });
      ex.qty = ex.sq + ex.pend; added += more;
    }
    else { my.push({ name: n, qty: q, sq: q, pend: 0, buy: null, added: now, addPrice: S.byName.get(n)?.ref ?? null, source: "steam", stickers: st }); added++; }
  }
  for (const x of my) if (x.source === "steam" && !names.has(x.name) && x.pend > 0) Object.assign(x, { source: "manual", qty: x.pend, sq: 0, pend: 0, stickers: [] });
  const kept = my.filter(x => x.source !== "steam" || names.has(x.name));   // продані предмети прибираємо
  store.set("my", kept);
  return { total: names.size, added, removed: my.length - kept.length };
}

// ================================================================== маршрути

const PAGES = { login: pageLogin, connect: pageConnect, add: pageAddList, market: pageMarket, movers: pageMovers, item: pageItem, my: pageMy, watch: pageWatch,
  cases: pageCases, compare: pageCompare, tools: pageTools, deals: pageDeals };

function route() {
  const lq = location.hash.match(/[?&]login=(\w+)/);
  if (lq) { toast(lq[1] === "cancel" ? "Вхід через Steam скасовано" : "Не вдалося перевірити вхід через Steam"); window.history.replaceState(null, "", location.pathname + location.search + "#/my"); }
  const [, page = "market", ...rest] = location.hash.split("?")[0].split("/");
  const fn = PAGES[page] || pageMarket;
  $$("#nav a").forEach(a => a.classList.toggle("on", a.dataset.page === (PAGES[page] ? page : "market")));
  const keepScroll = ROUTE.last === location.hash;
  ROUTE.last = location.hash;
  app.innerHTML = "";
  let arg = "";
  try { arg = decodeURIComponent(rest.join("/")); } catch { arg = ""; }
  fn(arg);
  if (page !== "item" && !keepScroll) scrollTo(0, 0);
}
const ROUTE = { last: null };

const head = (title, sub = "", right = "") =>
  `<div class="page-head"><div class="ttl"><h1>${title}</h1>${sub ? `<div class="sub">${sub}</div>` : ""}</div><div class="grow"></div>${right ? `<div class="tools">${right}</div>` : ""}</div>`;
const foot = () => `<footer class="foot">Ціни з ${S.markets.length} маркетів оновлюються щогодини. Це не фінансова порада.</footer>`;
const priceCell = (v, m) => `<div class="pricecell"><b>${money(v)}</b><small>${m ? esc(MARKET_TITLES[m] || m) : ""}</small></div>`;
const marketsCount = r => r.p.filter(Boolean).length;
const kpi = (cap, val, note, c = "") => `<div class="card kpi"><div class="cap">${cap}</div><div class="val ${c}">${val}</div><div class="note">${note}</div></div>`;
const select = (id, opts, value) => `<select class="input" id="${id}">${opts.map(([k, t]) => `<option value="${esc(k)}" ${k === value ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>`;

// ---------------------------------------------------------------- за якою ціною рахувати
// buy:<market> — скільки коштує купити там; sell:<market> — скільки реально отримаєте, продавши в ордер на купівлю.
// Продаж показуємо лише там, де маркет публікує справжні ціни викупу (ордери), без вигаданих відсотків.
const fees = () => ({ ...DEFAULT_FEES, ...store.get("fees", {}) });
const orderOf = (r, m) => { const k = S.orderMarkets.indexOf(m); return k >= 0 ? r.o[k] : null; };
const GENERAL_SRC = [["ref", "Ринкова ціна", "медіана 6 маркетів"], ["best", "Найдешевше купити", "серед усіх маркетів"], ["sell", "Найвигідніше продати", "найвищий ордер на купівлю"]];
function srcTitle(src) {
  const g = GENERAL_SRC.find(x => x[0] === src);
  if (g) return g[1];
  const [kind, m] = String(src).split(":");
  return `${MARKET_TITLES[m] || m} · ${kind === "sell" ? "продати" : "купити"}`;
}
function sellNet(r, m) {
  const order = orderOf(r, m);
  if (!order) return null;
  return Math.round(order * (1 - (fees()[m] ?? .05)) * 100) / 100;
}
function valueOf(r, src) {
  if (!r) return null;
  if (src === "ref") return r.ref ?? r.best;
  if (src === "best") return r.best ?? r.ref;
  if (src === "sell") return r.sell;
  const [kind, m] = String(src).split(":");
  if (kind === "sell") return sellNet(r, m);
  const i = S.markets.indexOf(m);
  return i >= 0 ? r.p[i] : r.ref;
}
/** Вибір ціни: список маркетів, у кожного — «Купити» і «Продати». total(src) — сума для підказки. */
function srcPicker(host, value, onPick, total = null) {
  const fmt = src => (total ? money(total(src)) : "");
  const markets = S.markets.filter(m => !TRADE_SITES.includes(m));
  host.innerHTML = `<div class="picker"><button class="input picker-btn" type="button"><span class="pk-l">Рахувати за</span><b>${esc(srcTitle(value))}</b><i>▾</i></button>
    <div class="picker-menu">
      ${GENERAL_SRC.map(([k, t, n]) => `<a class="pk-opt ${k === value ? "on" : ""}" data-src="${k}"><span><b>${t}</b><small>${n}</small></span><em>${fmt(k)}</em></a>`).join("")}
      <div class="pk-sep">Маркет</div>
      ${markets.map(m => {
        const canSell = S.orderMarkets.includes(m);
        const open = value.endsWith(":" + m);
        return `<div class="pk-m ${open ? "open" : ""}"><a class="pk-name" data-m="${m}"><b>${MARKET_TITLES[m]}</b><i>▸</i></a>
          <div class="pk-sub"><a class="pk-opt ${value === "buy:" + m ? "on" : ""}" data-src="buy:${m}"><span>Купити</span><em>${fmt("buy:" + m)}</em></a>
          ${canSell ? `<a class="pk-opt ${value === "sell:" + m ? "on" : ""}" data-src="sell:${m}"><span>Продати <small>на руки, в ордер</small></span><em>${fmt("sell:" + m)}</em></a>`
            : `<span class="pk-na">Продати: маркет не публікує ціни викупу</span>`}</div></div>`;
      }).join("")}
    </div></div>`;
  const root = $(".picker", host);
  $(".picker-btn", root).onclick = e => { e.stopPropagation(); root.classList.toggle("open"); };
  $$(".pk-name", root).forEach(a => (a.onclick = e => { e.stopPropagation(); a.parentElement.classList.toggle("open"); }));
  $$(".pk-opt", root).forEach(a => (a.onclick = () => { root.classList.remove("open"); onPick(a.dataset.src); }));
}
document.addEventListener("click", e => { $$(".picker.open").forEach(p => { if (!p.contains(e.target)) p.classList.remove("open"); }); });

// ================================================================== Ринок

const SORTS = [
  ["best:desc", "Ціна: від дорогих до дешевих"], ["best:asc", "Ціна: від дешевих до дорогих"],
  ["c24:desc", "Найбільше виросли за 24 год"], ["c24:asc", "Найбільше впали за 24 год"],
  ["c7:desc", "Найбільше виросли за 7 днів"], ["c7:asc", "Найбільше впали за 7 днів"],
  ["name:asc", "За назвою (А–Я)"],
];

function pageMarket() {
  const types = [...new Set(S.tables.types || [])];
  const rarities = [...new Set((S.tables.rarities || []).map(r => r.split("|")[0]))];
  const st = store.get("market_filters", {});
  const sort = SORTS.some(s => s[0] === st.sort) ? st.sort : "best:desc";
  app.innerHTML = head("Ринок", `${S.rows.length.toLocaleString("uk-UA")} предметів · найдешевше купити й найдорожче продати на ${S.markets.length} маркетах`,
    `<label class="row" style="gap:8px"><span class="muted">Сортувати</span>${select("sort", SORTS, sort)}</label>`) + `
    <div class="card"><div class="filters">
      <input class="input search" id="q" placeholder="Пошук: AK-47 Redline, Butterfly, Kilowatt…" autocomplete="off">
      <select class="input" id="type"><option value="">Усі типи</option>${types.map(t => `<option value="${esc(t)}">${esc(TYPE_UA[t] || t)}</option>`).join("")}</select>
      <select class="input" id="rar"><option value="">Будь-яка рідкість</option>${rarities.map(r => `<option value="${esc(r)}">${esc(RARITY_UA[r] || r)}</option>`).join("")}</select>
      <select class="input" id="wear"><option value="">Будь-яка якість</option>${WEARS.map(w => `<option value="${w}">${WEAR_UA[w]}</option>`).join("")}</select>
      <input class="input" id="pmin" type="number" min="0" step="0.5" placeholder="Ціна від, $">
      <input class="input" id="pmax" type="number" min="0" step="0.5" placeholder="до, $">
      <label class="chk"><input type="checkbox" id="liq" checked> лише ліквідні</label>
    </div></div>
    <div class="card flush mt" id="tbl"></div>` + foot();
  for (const id of ["q", "type", "rar", "wear", "pmin", "pmax"]) if (st[id] != null) $("#" + id).value = st[id];
  if (st.liq === false) $("#liq").checked = false;
  const cols = [
    { key: "name", title: "Скін", l: true, sort: r => r.n, html: r => nameCell(r.n) },
    { key: "best", title: "Купити від", sort: r => r.best ?? r.ref, html: r => priceCell(r.best, r.bestM) },
    { key: "sell", title: "Продати одразу", sort: r => r.sell, html: r => priceCell(r.sell, r.sellM) },
    { key: "c24", title: "24 год", sort: r => r.c24, html: r => chg(r.c24) },
    { key: "c7", title: "7 днів", sort: r => r.c7, html: r => chg(r.c7) },
    { key: "c30", title: "30 днів", sort: r => r.c30, html: r => chg(r.c30) },
    { key: "spark", title: "Тренд", html: r => spark(r.sp) },
  ];
  const [sk, sd] = sort.split(":");
  const table = sortableTable($("#tbl"), [], cols, { sortKey: sk, desc: sd === "desc", rowHref: r => itemHref(r.n) });
  const save = extra => store.set("market_filters", { ...store.get("market_filters", {}), ...extra });
  $("#sort").onchange = () => { const [k, d] = $("#sort").value.split(":"); save({ sort: $("#sort").value }); table.setSort(k, d === "desc"); };
  const apply = () => {
    const f = { q: $("#q").value.trim().toLowerCase(), type: $("#type").value, rar: $("#rar").value, wear: $("#wear").value,
      pmin: parseFloat($("#pmin").value), pmax: parseFloat($("#pmax").value), liq: $("#liq").checked };
    save({ ...f, q: $("#q").value });
    const words = f.q.split(/\s+/).filter(Boolean);
    const out = [];
    for (const r of S.rows) {
      const price = r.best ?? r.ref;
      if (price == null) continue;
      if (words.length && !words.every(w => r.low.includes(w))) continue;
      if (!isNaN(f.pmin) && price < f.pmin) continue;
      if (!isNaN(f.pmax) && price > f.pmax) continue;
      if (f.liq && (marketsCount(r) < 4 || price < .1)) continue;
      if (f.type || f.rar || f.wear) {
        const i = info(r.n);
        if (f.type && i.type !== f.type) continue;
        if (f.rar && i.rarity !== f.rar) continue;
        if (f.wear && i.wear !== f.wear) continue;
      }
      out.push(r);
    }
    table.setRows(out);
  };
  let timer;
  $$("#q, #pmin, #pmax").forEach(el => el.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(apply, 180); }));
  $$("#type, #rar, #wear, #liq").forEach(el => el.addEventListener("change", apply));
  apply();
}

// ================================================================== Топ рухів

function pageMovers() {
  const st = store.get("movers", { period: "c24" });
  const MIN_PRICE = 1;     // дешевші за $1 дають випадкові стрибки
  app.innerHTML = head("Топ рухів", "Лише ліквідні скіни від $1, які є на 5+ маркетах і регулярно продаються",
    `<div class="seg" id="per"><button data-p="c24">24 год</button><button data-p="c7">7 днів</button><button data-p="c30">30 днів</button></div>`) +
    `<div class="grid two"><div class="card flush"><h3>Найбільше виросли</h3><div id="up"></div></div>
     <div class="card flush"><h3>Найбільше впали</h3><div id="down"></div></div></div>` + foot();
  const draw = () => {
    const key = st.period;
    $$("#per button").forEach(b => b.classList.toggle("on", b.dataset.p === key));
    const list = S.rows.filter(r => {
      const p = r.best ?? r.ref;
      if (r[key] == null || p == null || p < MIN_PRICE || marketsCount(r) < 5) return false;
      if (key === "c24" && r.v24 < 3 && (r.st?.[1] || 0) < 15) return false;
      if (key === "c7" && r.st?.[1] != null && r.st[1] < 5 && S.days < 8) return false;
      if (key === "c30" && r.st?.[3] != null && r.st[3] < 5 && S.days < 31) return false;
      return Math.abs(r[key]) < 300;
    });
    const cols = [
      { key: "name", title: "Скін", l: true, html: r => nameCell(r.n) },
      { key: "price", title: "Ціна", html: r => `<b>${money(r.best ?? r.ref)}</b>` },
      { key: "spark", title: "Тренд", html: r => spark(r.sp, 96, 30) },
      { key: "ch", title: "Зміна", html: r => chg(r[key]) },
    ];
    sortableTable($("#up"), list.filter(r => r[key] > 0).sort((a, b) => b[key] - a[key]).slice(0, 60), cols, { pageSize: 30, rowHref: r => itemHref(r.n) });
    sortableTable($("#down"), list.filter(r => r[key] < 0).sort((a, b) => a[key] - b[key]).slice(0, 60), cols, { pageSize: 30, rowHref: r => itemHref(r.n) });
  };
  $$("#per button").forEach(b => (b.onclick = () => { st.period = b.dataset.p; store.set("movers", st); draw(); }));
  draw();
}

// ================================================================== Сторінка скіна

const WEAR_COLORS = { "Factory New": "#3d8bfd", "Minimal Wear": "#34d399", "Field-Tested": "#e8d36a", "Well-Worn": "#f59e4a", "Battle-Scarred": "#ff6363" };
const daysSince = t => Math.max(0, Math.floor((Date.now() / 1000 - t) / 86400));
const daysWord = n => (n % 10 === 1 && n % 100 !== 11 ? "день" : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? "дні" : "днів");

async function pageItem(name) {
  const r = S.byName.get(name);
  if (!r) { app.innerHTML = `<div class="empty"><b>Предмет не знайдено</b>${esc(name)}<br><a class="btn" href="#/market">← До ринку</a></div>`; return; }
  const i = info(name);
  const wears = i.wear ? wearVariants(name) : [];
  const kinds = kindVariants(name);
  const title = i.wear ? name.slice(0, -(i.wear.length + 3)) : name;
  const my = store.get("my", []).find(x => x.name === name);
  const watched = store.get("watch", []).some(x => x.name === name);
  const links = Object.entries(MARKET_LINKS).map(([m, f]) => `<a class="btn sm" target="_blank" rel="noopener noreferrer" href="${esc(f(name))}">${MARKET_TITLES[m]} ↗</a>`).join("");
  const kindCls = k => (k.label.startsWith("StatTrak") ? "st" : k.label === "Souvenir" ? "sv" : "");
  const facts = [
    i.typeUa && ["Тип", esc(i.typeUa) + (i.weapon ? ` · ${esc(i.weapon)}` : "")],
    i.rarityUa && ["Рідкість", `<span class="dot" style="background:${i.color}"></span>${esc(i.rarityUa)}`],
    i.wear && ["Якість", esc(i.wearUa)],
    i.collection && ["Колекція", esc(i.collection)],
    my && ["У вас", `${my.qty} шт. · ${daysSince(my.added)} ${daysWord(daysSince(my.added))}`],
  ].filter(Boolean);
  const floatBar = i.minF != null && i.maxF != null ? `<div class="wide"><div class="k">Float цього скіна: ${i.minF.toFixed(2)} – ${i.maxF.toFixed(2)}</div>
      <div class="floatbar">${WEARS.map(w => { const [a, b] = WEAR_FLOATS[w]; return `<span style="width:${(b - a) * 100}%;background:${WEAR_COLORS[w]}"></span>`; }).join("")}
      <div class="rng" style="left:${i.minF * 100}%;width:${(i.maxF - i.minF) * 100}%"></div></div></div>` : "";

  app.innerHTML = `
    <div class="item-head">
      <div class="ttl"><h1>${esc(title)}</h1>
        <div class="meta">${i.stattrak ? `<span class="tag st">StatTrak™</span>` : ""}${i.souvenir ? `<span class="tag sv">Souvenir</span>` : ""}
          ${i.rarityUa ? `<span class="tag" style="color:${i.color}"><span class="dot" style="background:${i.color}"></span>${esc(i.rarityUa)}</span>` : ""}
          <span>${[i.wearUa, i.typeUa].filter(Boolean).map(esc).join(" · ")}</span></div></div>
      <div class="row">
        <button class="btn ${watched ? "on" : ""}" id="b-watch">${watched ? "★ У бажаному" : "☆ У бажане"}</button>
        <div class="more-menu" id="b-more"><button class="btn" type="button">Ще ▾</button><div class="mm">
          <a id="b-my">${my ? "✓ У моїх скінах — змінити" : "＋ Додати до моїх скінів"}</a>
          <a id="b-cmp">⇄ Порівняти з іншим</a>
          <a id="b-deal">✎ Записати угоду</a>
          <a id="b-copy">⧉ Копіювати назву</a></div></div>
      </div>
    </div>
    <div class="grid hero">
      <div class="card photo-card">${photo(name, { size: "512fx384f", big: true })}
        ${kinds.length ? `<div class="kinds">${kinds.map(k => `<a class="${kindCls(k)} ${k.current ? "on" : ""}" href="${itemHref(k.name)}"><span class="k1">${k.label}</span><span class="k2">${k.row?.best ?? k.row?.ref ? `від <b>${money(k.row.best ?? k.row.ref)}</b>` : "немає пропозицій"}</span></a>`).join("")}</div>` : ""}
      </div>
      <div class="side-stack">
        <div class="card">
          <div class="prices">
            <div><span class="lbl">Купити від</span><span class="big">${money(r.best)}</span><span class="where">${esc(MARKET_TITLES[r.bestM] || "—")}</span></div>
            <div><span class="lbl">Продати одразу</span><span class="mid up">${money(r.sell)}</span><span class="where">${esc(MARKET_TITLES[r.sellM] || "немає ордерів")}</span></div>
            <div><span class="lbl">Ринкова ціна</span><span class="mid">${money(r.ref)}</span><span class="where">медіана 6 маркетів</span></div>
          </div>
          <div class="changes"><div><span>24 год</span>${chg(r.c24)}</div><div><span>7 днів</span>${chg(r.c7)}</div><div><span>30 днів</span>${chg(r.c30)}</div></div>
          <div class="links mt">${links}</div>
        </div>
        <div class="card"><div class="facts">${facts.map(([k, v]) => `<div><div class="k">${k}</div><div class="v">${v}</div></div>`).join("")}${floatBar}</div></div>
      </div>
    </div>
    ${wears.length ? `<div class="card wears">${wears.map(w => `<div class="wear ${w.current ? "on" : ""} ${w.row ? "" : "na"}" data-n="${esc(w.name)}">
        <div class="w1">${WEAR_UA[w.wear]} <span class="muted">${WEAR_SHORT[w.wear]}</span></div>
        <div class="w2">${w.row ? `від <b style="color:var(--text)">${money(w.row.best ?? w.row.ref)}</b>` : "немає пропозицій"}</div></div>`).join("")}</div>` : ""}
    <div class="grid two mt">
      <div class="card" id="verdict"><h3>Чи вигідно купувати зараз?</h3><div class="muted">Рахую…</div></div>
      <div class="card flush" id="sellbox"></div>
    </div>
    <div class="grid chart-card mt">
      <div class="card">
        <div class="chart-top"><h3 style="margin:0">Історія ціни</h3><div class="grow"></div><div class="seg" id="per">
          <button data-d="3">3 дні</button><button data-d="7">7 днів</button><button data-d="30">30 днів</button><button data-d="90">90 днів</button><button data-d="365">1 рік</button><button data-d="99999">Усе</button></div></div>
        <div class="legend" id="legend"></div>
        <div class="chart-box" id="chart"></div>
      </div>
      <div class="card flush"><h3>Ціни на всіх маркетах</h3><div id="mk"></div></div>
    </div>` + foot();

  $$(".wear[data-n]").forEach(el => el.addEventListener("click", () => { if (!el.classList.contains("na")) location.hash = itemHref(el.dataset.n); }));
  $("#b-more button").onclick = e => { e.stopPropagation(); $("#b-more").classList.toggle("open"); };
  document.addEventListener("click", function off(e) { const m = $("#b-more"); if (!m) return document.removeEventListener("click", off); if (!m.contains(e.target)) m.classList.remove("open"); });
  $("#b-copy").onclick = () => { navigator.clipboard?.writeText(name); toast("Назву скопійовано"); };
  $("#b-watch").onclick = () => watchDialog(name, () => route());
  $("#b-cmp").onclick = () => { compareAdd(name); location.hash = "#/compare"; };
  $("#b-my").onclick = () => myDialog(name, () => route());
  $("#b-deal").onclick = () => dealDialog(name);

  // маркети
  const rows = S.markets.map((m, idx) => ({ m, price: r.p[idx], order: orderOf(r, m) })).filter(x => x.price || x.order);
  const maxOrder = Math.max(...rows.map(x => x.order || 0));
  sortableTable($("#mk"), rows, [
    { key: "m", title: "Маркет", l: true, html: x => `<b>${MARKET_TITLES[x.m]}</b> <span class="muted">${MARKET_KIND[x.m] || "P2P"}</span>` },
    { key: "price", title: "Купити", sort: x => x.price, html: x => `<span class="${x.price === r.best ? "best-buy" : ""}">${money(x.price)}</span>` },
    { key: "order", title: "Продати одразу", sort: x => x.order, html: x => `<span class="${x.order && x.order === maxOrder ? "best-sell" : ""}">${money(x.order)}</span>` },
  ], { sortKey: "price", desc: false, pageSize: 20 });

  // скільки отримаю на руки
  const opts = sellOptions(rows.map(x => ({ market: x.m, price: x.price, buy_order: x.order })), fees(), MARKET_TITLES).slice(0, 6);
  $("#sellbox").innerHTML = `<h3>Скільки отримаю на руки <small>після комісії маркету</small></h3>
    <div class="table-wrap"><table class="t"><thead><tr><th class="l">Маркет</th><th>Виставити на продаж</th><th>Продати одразу</th></tr></thead><tbody>
    ${opts.map(o => `<tr><td class="l"><b>${esc(o.title)}</b> <span class="muted">комісія ${(o.fee * 100).toFixed(1).replace(".0", "")}%</span></td>
      <td><div class="net"><span class="from">${money(o.list)} →</span><b>${money(o.listNet)}</b></div></td>
      <td>${o.instant ? `<div class="net"><span class="from">${money(o.instant)} →</span><b>${money(o.instantNet)}</b></div>` : `<span class="muted">немає ордерів</span>`}</td></tr>`).join("")}
    </tbody></table></div><div class="hint" style="padding:12px 16px 16px">«Виставити» — ставите трохи дешевше за найдешевшу пропозицію й чекаєте покупця. «Одразу» — продаєте в ордер на купівлю. Комісії можна змінити в «Калькуляторах».</div>`;

  // історія
  let h;
  try { h = await history(name); } catch { h = { days: [], daily: {}, hours: [], hourly: {} }; }
  if (!document.body.contains($("#chart"))) return;
  const refDaily = seriesPoints(h, "ref", 90);
  const avg = arr => (arr.length ? arr.reduce((s, p) => s + p[1], 0) / arr.length : null);
  const since = d => refDaily.filter(p => p[0] >= Date.now() - d * 86400e3);
  let avg30 = S.days >= 20 ? avg(since(30)) : null, avg90 = S.days >= 60 ? avg(since(90)) : null;
  let lo = null, hi = null, src = "наша історія";
  if (avg30 == null && r.st?.[2]) { avg30 = r.st[2]; avg90 = r.st[4]; src = "медіани продажів Skinport"; }
  const vals = since(90).map(p => p[1]).concat(r.st?.[4] ? [r.st[4]] : []).concat(r.st?.[2] ? [r.st[2]] : []).concat(r.st?.[0] ? [r.st[0]] : []);
  if (vals.length) { lo = Math.min(...vals, r.ref || Infinity); hi = Math.max(...vals, r.ref || -Infinity); }
  const v = dealVerdict(r.ref, avg30, avg90, lo, hi);
  $("#verdict").innerHTML = `<h3>Чи вигідно купувати зараз?</h3><div class="verdict ${v.tone || ""}">${v.label}</div><div class="muted">${esc(v.text)} ${v.tone ? `Дані: ${src}.` : ""}</div>
    ${v.position != null && v.tone ? `<div class="range"><div class="knob" style="left:${v.position * 100}%"></div></div><div class="range-l"><span>мін. ${money(lo)}</span><span>середня 30 дн. ${money(avg30)}</span><span>макс. ${money(hi)}</span></div>` : ""}`;

  const enabled = new Set(store.get("chart_series", ["ref", "skinport", "csgomarket", "csfloat"]));
  let days = store.get("chart_days", 30);
  const draw = () => {
    $$("#per button").forEach(b => b.classList.toggle("on", +b.dataset.d === days));
    $("#legend").innerHTML = Object.keys(SERIES_COLORS).map(k => `<span data-k="${k}" class="${enabled.has(k) ? "" : "off"}"><i style="background:${SERIES_COLORS[k]}"></i>${SERIES_TITLES[k]}</span>`).join("");
    $$("#legend span").forEach(s => (s.onclick = () => { enabled.has(s.dataset.k) ? enabled.delete(s.dataset.k) : enabled.add(s.dataset.k); store.set("chart_series", [...enabled]); draw(); }));
    lineChart($("#chart"), Object.keys(SERIES_COLORS).filter(k => enabled.has(k)).map(k => ({
      label: SERIES_TITLES[k], color: SERIES_COLORS[k], fill: k === "ref", points: seriesPoints(h, k, days) })));
  };
  $$("#per button").forEach(b => (b.onclick = () => { days = +b.dataset.d; store.set("chart_days", days); draw(); }));
  draw();
}

// ================================================================== діалоги

function watchDialog(name, done) {
  const list = store.get("watch", []);
  const cur = list.find(x => x.name === name);
  const r = S.byName.get(name);
  modal(`<h3>Бажане: ${esc(name)}</h3>
    <div class="form">
      <span class="muted">Зараз</span><b>${money(r?.best)}</b>
      <span class="muted">Сповістити, коли</span><select class="input" id="w-dir"><option value="below">ціна впаде до</option><option value="above">ціна зросте до</option></select>
      <span class="muted">Ціль, $</span><input class="input" id="w-t" type="number" step="0.01" min="0" value="${cur?.target ?? (r?.best ? (r.best * .9).toFixed(2) : "")}">
    </div>
    <div class="row"><button class="btn primary" id="w-ok">Зберегти</button>${cur ? `<button class="btn" id="w-del">Прибрати з бажаного</button>` : ""}<button class="btn ghost" data-close>Скасувати</button></div>`,
  (bg, close) => {
    if (cur) $("#w-dir", bg).value = cur.dir;
    $("#w-ok", bg).onclick = () => {
      const target = parseFloat($("#w-t", bg).value);
      const next = list.filter(x => x.name !== name);
      next.push({ name, target: isNaN(target) ? null : target, dir: $("#w-dir", bg).value, added: Date.now() / 1000 });
      store.set("watch", next); close(); toast("Додано в бажане"); done?.();
    };
    $("#w-del", bg)?.addEventListener("click", () => { store.set("watch", list.filter(x => x.name !== name)); close(); done?.(); });
  });
}

function myDialog(name, done) {
  const list = store.get("my", []);
  const cur = list.find(x => x.name === name);
  const dateVal = t => new Date((t || Date.now() / 1000) * 1000).toISOString().slice(0, 10);
  modal(`<h3>${cur ? "Змінити" : "Додати"}: ${esc(name || "новий предмет")}</h3>
    <div class="form">
      ${name ? "" : `<span class="muted">Предмет</span><input class="input" id="m-name" placeholder="Почніть вводити назву…">`}
      <span class="muted">Кількість</span><input class="input" id="m-q" type="number" min="1" max="10000" step="1" value="${cur?.qty ?? 1}">
      <span class="muted">Ціна купівлі за 1 шт., $</span><input class="input" id="m-b" type="number" min="0" step="0.01" value="${cur?.buy ?? ""}" placeholder="необов'язково">
      <span class="muted">Коли отримали</span><input class="input" id="m-d" type="date" max="${dateVal()}" value="${dateVal(cur?.added)}">
    </div>
    ${cur?.source === "steam" ? `<p class="hint" style="margin-top:-8px">Предмет з інвентаря Steam: кількість оновлюється сама. Якщо Steam ховає ще такі самі, впишіть загальну кількість.</p>` : ""}
    <div class="row"><button class="btn primary" id="m-ok">Зберегти</button>${cur ? `<button class="btn" id="m-del">Прибрати</button>` : ""}<button class="btn ghost" data-close>Скасувати</button></div>`,
  (bg, close) => {
    let chosen = name;
    if (!name) autocomplete($("#m-name", bg), n => (chosen = n));
    $("#m-ok", bg).onclick = () => {
      if (!chosen || !S.byName.has(chosen)) { toast("Виберіть предмет зі списку"); return; }
      const qty = Math.max(1, Math.min(10000, parseInt($("#m-q", bg).value) || 1)), buy = parseFloat($("#m-b", bg).value);
      const d = new Date($("#m-d", bg).value + "T12:00:00").getTime() / 1000;
      const added = isNaN(d) ? (cur?.added ?? Date.now() / 1000) : Math.min(d, Date.now() / 1000);
      const dateChanged = !cur || Math.abs(added - (cur.added || 0)) > 86400;
      const all = store.get("my", []), next = all.filter(x => x.name !== chosen);
      const same = name ? null : all.find(x => x.name === chosen);              // такий скін уже є — додаємо ще штуки, а не затираємо
      if (same) next.push({ ...same, qty: same.qty + qty, ...(same.source === "steam" ? { sq: same.sq ?? same.qty, pend: (same.pend || 0) + qty } : {}), buy: same.buy ?? (isNaN(buy) || buy < 0 ? null : buy) });
      else {
        const sq = cur?.sq ?? cur?.qty ?? 0, steam = cur?.source === "steam";
        next.push({ ...cur, name: chosen, qty: steam ? Math.max(sq, qty) : qty, ...(steam ? { sq, pend: Math.max(0, qty - sq) } : {}),
          buy: isNaN(buy) || buy < 0 ? null : buy, added, addPrice: dateChanged ? null : cur.addPrice ?? null, source: cur?.source || "manual" });
      }
      store.set("my", next); close(); toast("Збережено"); done?.();
    };
    $("#m-del", bg)?.addEventListener("click", () => { store.set("my", store.get("my", []).filter(x => x.name !== name)); close(); done?.(); });
  });
}

function dealDialog(name, done) {
  const r = name ? S.byName.get(name) : null;
  const today = new Date().toISOString().slice(0, 10);
  modal(`<h3>Нова угода</h3>
    <div class="form">
      <span class="muted">Предмет</span><input class="input" id="d-name" value="${esc(name || "")}" placeholder="Почніть вводити назву…">
      <span class="muted">Що зробили</span><div class="seg" id="d-kind"><button data-k="buy" class="on">Купив</button><button data-k="sell">Продав</button></div>
      <span class="muted">Ціна за 1 шт., $</span><input class="input" id="d-p" type="number" min="0" step="0.01" value="${r?.best ?? ""}">
      <span class="muted">Кількість</span><input class="input" id="d-q" type="number" min="1" step="1" value="1">
      <span class="muted">Дата</span><input class="input" id="d-date" type="date" value="${today}">
      <span class="muted">Маркет</span><select class="input" id="d-m"><option value="">—</option>${Object.entries(MARKET_TITLES).map(([k, t]) => `<option value="${k}">${t}</option>`).join("")}</select>
    </div>
    <div class="row"><button class="btn primary" id="d-ok">Записати</button><button class="btn ghost" data-close>Скасувати</button></div>`,
  (bg, close) => {
    let chosen = name, kind = "buy";
    autocomplete($("#d-name", bg), n => { chosen = n; const rr = S.byName.get(n); if (rr) $("#d-p", bg).value = rr.best ?? ""; });
    $$("#d-kind button", bg).forEach(b => (b.onclick = () => { kind = b.dataset.k; $$("#d-kind button", bg).forEach(x => x.classList.toggle("on", x === b)); }));
    $("#d-ok", bg).onclick = () => {
      chosen = chosen || $("#d-name", bg).value.trim();
      const price = parseFloat($("#d-p", bg).value), quantity = Math.max(1, parseInt($("#d-q", bg).value) || 1);
      if (!chosen || isNaN(price)) { toast("Вкажіть предмет і ціну"); return; }
      const ts = Math.floor(new Date($("#d-date", bg).value + "T12:00:00").getTime() / 1000) || Math.floor(Date.now() / 1000);
      const deals = store.get("deals", []);
      deals.push({ id: Date.now(), name: chosen, kind, price, quantity, ts, market: $("#d-m", bg).value });
      store.set("deals", deals); close(); toast("Угоду записано"); done?.();
    };
  });
}

// ================================================================== Мої скіни

const MY_SORTS = [
  ["value:desc", "Вартість: від дорогих до дешевих"], ["value:asc", "Вартість: від дешевих до дорогих"],
  ["since:desc", "Найбільше виросли, відколи у вас"], ["since:asc", "Найбільше впали, відколи у вас"],
  ["held:desc", "Найдовше у вас"], ["held:asc", "Найновіші"],
  ["per:desc", "Найбільше виросли за період"], ["per:asc", "Найбільше впали за період"], ["name:asc", "За назвою (А–Я)"],
];

function myNotice() {
  if (!SERVER) return "";
  if (!loggedIn()) return `<div class="note-bar">${STEAM_SVG.replace("<svg", '<svg width="20" height="20"')}<div class="grow" style="flex:1">Увійдіть через Steam — інвентар підтягнеться сам і оновлюватиметься щоразу, коли відкриваєте сайт.</div>${steamButton()}</div>`;
  const s = store.get("steam_sync", null);
  if ((SYNC.busy || SYNC.waiting) && s?.ok) return "";                          // список уже є — оновлюємо тихо, без банера
  if (SYNC.busy || SYNC.waiting) return `<div class="note-bar"><div class="spinner"></div>Підтягую інвентар зі Steam… ${SYNC.waiting ? "Перший раз це займає до хвилини, далі — одразу." : ""}</div>`;
  if (s && !s.ok && s.error === "private") return `<div class="note-bar warn"><b>Інвентар прихований.</b>&nbsp;Відкрийте Steam → Профіль → Редагувати профіль → Приватність → «Інвентар: Публічний». Сайт перевірить ще раз сам.<div style="flex:1"></div><a class="btn sm" target="_blank" rel="noopener noreferrer" href="https://steamcommunity.com/my/edit/settings">Налаштування Steam ↗</a></div>`;
  if (s && !s.ok) return `<div class="note-bar warn">Steam зараз не відповідає. Показую збережений список, а інвентар підтягнеться сам, щойно Steam відповість.</div>`;
  // скільки прихованих ще не додано вручну
  const known = store.get("my", []).reduce((t, x) => t + (x.source === "steam" ? x.pend || 0 : x.qty), 0);
  const left = (s?.hidden || 0) - known;
  if (left > 0) return `<div class="note-bar"><div class="grow" style="flex:1"><b>Steam ховає від сайтів ще ${left} шт. з вашого інвентаря.</b> <span>${s.app ? "Програма на ПК надішле їх, щойно оновить інвентар." : `Програма для Windows бачить їх сама: у ній відкрийте «Мої скіни» → «Передавати на сайт».`}</span> ${s.app ? "" : `<a href="${APP_URL}" target="_blank" rel="noopener noreferrer">Завантажити програму ↗</a>`}</div><button class="btn sm" id="b-hidden">+ Додати прихований</button></div>`;
  return "";
}

// наліпки під назвою скіна: фото + ціна кожної й сума
function stickerStrip(x, sum) {
  const all = (x.stickers || []).flat();
  if (!all.length) return "";
  const first = x.stickers[0];
  const price = n => S.byName.get(n)?.best ?? S.byName.get(n)?.ref;
  return `<div class="stk">${first.map(n => `<span class="stk-i" title="${esc(n.replace(/^(Sticker|Charm|Patch) \| /, ""))} — ${money(price(n))}">${photo(n, { size: "96fx96f" })}</span>`).join("")}
    <span class="stk-sum">${x.stickers.length > 1 ? `${x.stickers.length} шт. з наліпками · ` : ""}наліпки ${money(sum)}</span></div>`;
}

async function pageMy() {
  const list = store.get("my", []);
  let src = store.get("my_src", "ref");
  if (!(GENERAL_SRC.some(g => g[0] === src) || /^(buy|sell):\w+$/.test(src))) src = "ref";
  const sort = MY_SORTS.some(s => s[0] === store.get("my_sort")) ? store.get("my_sort") : "value:desc";
  const s = store.get("steam_sync", null);
  const sub = loggedIn() && s?.ok ? `Інвентар Steam підтягується сам · ${syncText().toLowerCase()}` : "Зберігаються лише у вашому браузері";
  app.innerHTML = head("Мої скіни", sub,
    `<div id="my-src"></div>
     ${select("my-sort", MY_SORTS, sort)}
     <button class="btn" id="b-add">+ Додати вручну</button>`) +
    myNotice() +
    `${list.length ? `<div class="period" id="period"></div>` : ""}
     <div class="grid kpis" id="kpis"></div>
     <div class="grid chart-card"><div class="card"><h3>Вартість портфеля <small id="pchart-sub"></small></h3><div class="chart-box" id="pchart" style="height:270px"></div></div>
     <div class="card" id="sellpanel"></div></div>
     <div class="card flush mt mytbl" id="tbl"></div>
     ${loggedIn() ? `<p class="hint mt"><span>Скіни під захистом обміну (7 днів) Steam показує лише власнику. Коли захист закінчиться, скін з’явиться тут сам, але Steam інколи відкриває його із запізненням. Щоб не чекати, підключіть програму для Windows або додайте скін кнопкою «+ Додати вручну».</span></p>` : ""}` + foot();
  $("#b-add").onclick = () => myDialog(null, route);
  $("#b-hidden")?.addEventListener("click", () => myDialog(null, route));
  const pickSrc = v => { store.set("my_src", v); route(); };
  if (!list.length) {
    $("#kpis").innerHTML = "";
    $("#tbl").innerHTML = `<div class="empty"><b>Тут поки порожньо</b>${loggedIn() ? "Чекаю на інвентар зі Steam або додайте скіни вручну." : "Увійдіть через Steam або додайте скіни вручну — вартість і прибуток порахуються автоматично."}</div>`;
    $("#pchart").innerHTML = `<div class="empty">Графік з'явиться, коли будуть скіни.</div>`;
    $("#sellpanel").innerHTML = `<h3>Де продати дорожче</h3><div class="muted">Поки немає скінів.</div>`;
    srcPicker($("#my-src"), src, pickSrc);
    return;
  }
  const tblEl = $("#tbl");
  const val = r => valueOf(r, src);
  const items = list.map(x => ({ ...x, r: S.byName.get(x.name) })).filter(x => x.r);
  const qtyAll = items.reduce((t, x) => t + x.qty, 0);
  srcPicker($("#my-src"), src, pickSrc, k => items.reduce((t, x) => t + (valueOf(x.r, k) || 0) * x.qty, 0));
  // наліпки й брелоки на ваших скінах
  const stickerSum = x => (x.stickers || []).reduce((t, a) => t + a.reduce((u, n) => u + (S.byName.get(n)?.best ?? S.byName.get(n)?.ref ?? 0), 0), 0);
  const stickersAll = items.reduce((t, x) => t + stickerSum(x), 0);
  const sum = f => items.reduce((t, x) => t + (f(x) || 0) * x.qty, 0);
  const total = sum(x => val(x.r));
  const sellAll = sum(x => x.r.sell);
  const withBuy = items.filter(x => x.buy != null);
  const invested = withBuy.reduce((t, x) => t + x.buy * x.qty, 0);
  const nowBought = withBuy.reduce((t, x) => t + (val(x.r) ?? 0) * x.qty, 0);

  // «було → стало» рахуємо в тій самій ціні, що вибрана в «Рахувати за» (якщо для неї є історія, інакше — ринкова ціна)
  const key = seriesFor(src);
  const nowOf = x => (key === "ref" ? x.r.ref : x.r.p[S.markets.indexOf(key)]) ?? null;
  const today = dayOf(S.ts * 1000);
  let period = null, firstDay = null, loaded = false;
  const calc = () => {
    period = resolvePeriod(store.get("my_period", { kind: "24h" }), today, firstDay);
    for (const x of items) {
      x.per = x.h ? change(x.h, key, period, nowOf(x), S.ts) : null;
      const was = x.h ? priceAt(x.h, key, Math.max(x.added, Date.parse(firstDay + "T23:00:00Z") / 1000)) : null, is = nowOf(x);
      x.since = was && is != null ? { was, is, diff: is - was, pct: (is / was - 1) * 100 } : null;
    }
  };
  const total2 = f => {                                   // підсумок «було → стало» для всіх скінів, де є обидві ціни
    const l = items.filter(f); if (!l.length) return null;
    const was = l.reduce((t, x) => t + f(x).was * x.qty, 0), is = l.reduce((t, x) => t + f(x).is * x.qty, 0);
    return { was, is, diff: is - was, pct: (is / was - 1) * 100, n: l.length };
  };
  const signed = v => (v > 0 ? "+" : "") + money(v);
  const wasNow = c => (c ? `<div class="wasnow"><span class="wn1"><span>${money(c.was)}</span> <i>→</i> <b>${money(c.is)}</b></span><span class="wn2 ${cls(c.pct)}">${signed(c.diff)} · ${pct(c.pct)}</span></div>`
    : `<span class="muted" title="${loaded ? "Для цих дат немає ціни" : "Завантажую історію цін…"}">${loaded ? "—" : "…"}</span>`);
  const dm = d => d.slice(8, 10) + "." + d.slice(5, 7);
  const perName = () => (period.hours24 ? "24 год" : `${dm(period.from)} – ${period.live ? "зараз" : dm(period.to)}`);
  const drawKpis = () => {
    const per = total2(x => x.per), since = total2(x => x.since);
    const kChange = (cap, c) => kpi(cap, c ? signed(c.diff) : loaded ? "—" : "…", c ? `${money(c.was)} → ${money(c.is)} · ${pct(c.pct)}` : loaded ? "немає цін для цих дат" : "Завантажую історію цін…", c ? cls(c.pct) : "muted");
    $("#kpis").innerHTML =
    kpi("Вартість", money(total), `${qtyAll} предметів · ${esc(srcTitle(src).toLowerCase())}${stickersAll ? ` · наліпки окремо ${money(stickersAll)}` : ""}`) +
    kChange(`За період: ${perName()}`, per) +
    kpi("Продати все одразу", money(sellAll), "найвищі ордери на купівлю, до комісії") +
    (withBuy.length
      ? kpi("Прибуток від покупки", (nowBought - invested >= 0 ? "+" : "") + money(nowBought - invested), `${pct(invested ? (nowBought / invested - 1) * 100 : null)} від вкладених ${money(invested)}`, cls(nowBought - invested))
      : kChange("Відколи у вас", since));
  };
  const top = [...items].sort((a, b) => (b.r.ref || 0) - (a.r.ref || 0))[0];
  const offers = S.markets.filter(m => !TRADE_SITES.includes(m)).map(m => [m, sellNet(top.r, m)]).filter(([, v]) => v).sort((a, b) => b[1] - a[1]).slice(0, 6);
  const maxO = offers[0]?.[1] || 1;
  $("#sellpanel").innerHTML = `<h3>Де продати дорожче <small>на руки, в ордер на купівлю</small></h3><div class="name" style="margin-bottom:16px;min-width:0">${photo(top.name)}<div><div class="nm">${esc(top.name)}</div><div class="sub2">найдорожчий у вас</div></div></div>
    <div class="bars">${offers.map(([m, v], k) => `<div class="b"><span>${MARKET_TITLES[m]}</span><div class="track"><div class="fill" style="width:${v / maxO * 100}%;${k ? "opacity:.45" : ""}"></div></div><span class="${k ? "" : "up"}">${money(v)}</span></div>`).join("") || `<div class="muted">Пропозицій немає</div>`}</div>`;

  const cols = [
    { key: "name", title: "Скін", l: true, sort: x => x.name, html: x => nameCell(x.name) + stickerStrip(x, stickerSum(x)) },
    { key: "qty", title: "К-сть", sort: x => x.qty, html: x => x.qty },
    { key: "held", title: "У вас", sort: x => -x.added, html: x => `<span title="з ${new Date(x.added * 1000).toLocaleDateString("uk-UA")}">${daysSince(x.added)} ${daysWord(daysSince(x.added))}</span>${x.source === "manual" ? ` <span class="muted" title="додано вручну">✎</span>` : ""}` },
    { key: "price", title: "Ціна", sort: x => val(x.r), html: x => `<b>${money(val(x.r))}</b>` },
    { key: "per", title: "", sort: x => x.per?.pct ?? null, html: x => wasNow(x.per) },
    { key: "since", title: "Відколи у вас", sort: x => x.since?.pct ?? null, html: x => wasNow(x.since) },
    { key: "spark", title: "Тренд", html: x => spark(x.r.sp) },
    { key: "value", title: "Вартість", sort: x => (val(x.r) || 0) * x.qty, html: x => `<b>${money((val(x.r) || 0) * x.qty)}</b>` },
    { key: "pnl", title: "Прибуток", sort: x => (x.buy != null ? ((val(x.r) || 0) - x.buy) * x.qty : null),
      html: x => (x.buy != null ? `<span class="${cls((val(x.r) || 0) - x.buy)}">${money(((val(x.r) || 0) - x.buy) * x.qty)}</span>` : `<span class="muted">—</span>`) },
    { key: "x", title: "", html: () => `<span class="x" data-act="edit" title="Ціна купівлі, дата, кількість">✎</span>` },
  ];
  const drawTable = () => {
    cols.find(c => c.key === "per").title = `Зміна: ${perName()}`;
    const [sk, sd] = $("#my-sort").value.split(":");
    sortableTable($("#tbl"), items, cols, { sortKey: sk, desc: sd === "desc", pageSize: 200, onRow: x => (location.hash = itemHref(x.name)) });
  };
  $("#tbl").onclick = e => { const el = e.target.closest("[data-act=edit]"); if (el) myDialog(items[+el.closest("tr").dataset.i].name, route); };
  $("#my-sort").onchange = () => { store.set("my_sort", $("#my-sort").value); drawTable(); };

  const drawChart = () => {
    if (!loaded) return;
    $("#pchart-sub").textContent = `${SERIES_TITLES[key]} · ${perName()}`;
    lineChart($("#pchart"), [{ label: "Портфель", color: accent(), fill: true,
      points: sumPoints(items.filter(x => x.h).map(x => ({ qty: x.qty, pts: points(x.h, key, period, nowOf(x), S.ts) }))) }]);
  };

  // вибір періоду
  const drawPeriod = () => {
    const sel = store.get("my_period", { kind: "24h" });
    const id = sel.kind === "days" ? "d" + sel.n : sel.kind;
    const set = v => { store.set("my_period", v); update(); };
    const opts = [["24h", "24 год"], ["yesterday", "Вчора"], ["d7", "7 днів"], ["d10", "10 днів"], ["d30", "30 днів"], ["custom", "Свої дати"]];
    const notes = [];
    if (loaded && period.clamped) notes.push(`Історія цін збирається з ${dm(firstDay)}, тому рахую з цього дня.`);
    if (key === "ref" && src !== "ref") notes.push("Для цього варіанта ціни історії немає, тому зміну рахую за ринковою ціною.");
    if (!period.hours24) notes.push(`Ціна на кінець дня ${dm(period.from)} → ${period.live ? "ціна зараз" : `на кінець дня ${dm(period.to)}`}. Рахую скіни, які у вас є зараз.`);
    const lim = `${firstDay ? `min="${firstDay}"` : ""} max="${today}"`;
    $("#period").innerHTML = `<span class="cap">Зміна за</span><div class="seg" id="per-seg">${opts.map(([k, t]) => `<button data-k="${k}" class="${k === id ? "on" : ""}">${t}</button>`).join("")}</div>
      ${id === "custom" ? `<div class="dates"><label>з <input class="input" type="date" id="per-from" ${lim} value="${sel.from}"></label><label>до <input class="input" type="date" id="per-to" ${lim} value="${sel.to}"></label></div>` : ""}
      ${notes.length ? `<div class="hint">${notes.map(n => `<span>${n}</span>`).join(" ")}</div>` : ""}`;
    $$("#per-seg button").forEach(b => (b.onclick = () => {
      const k = b.dataset.k;
      set(k === "custom" ? { kind: "custom", from: period.from, to: period.to } : k[0] === "d" ? { kind: "days", n: +k.slice(1) } : { kind: k });
    }));
    const pick = () => { const from = $("#per-from").value, to = $("#per-to").value; if (from && to) set({ kind: "custom", from, to }); };
    if (id === "custom") { $("#per-from").onchange = pick; $("#per-to").onchange = pick; }
  };
  const update = () => { calc(); drawPeriod(); drawKpis(); drawTable(); drawChart(); };
  update();

  // історія цін потрібних скінів (після першого разу береться з пам'яті сторінки)
  const results = await Promise.allSettled(items.map(x => history(x.name)));
  if (!document.body.contains(tblEl)) return;
  results.forEach((r, k) => { if (r.status === "fulfilled") { items[k].h = r.value; firstDay ??= r.value.days[0]; } });
  if (!firstDay) { $("#pchart").innerHTML = `<div class="empty">Не вдалося завантажити історію.</div>`; loaded = true; firstDay = today; update(); return; }
  loaded = true;
  update();
}

// ================================================================== Бажане

function checkWatch() {
  const hits = store.get("watch", []).filter(w => { const r = S.byName.get(w.name); return watchStatus(r?.best, w.target, w.dir)[0]; });
  if (!hits.length) return;
  toast(`Ціль досягнута: ${hits.map(h => h.name).slice(0, 2).join(", ")}${hits.length > 2 ? "…" : ""}`);
  if ("Notification" in window && Notification.permission === "granted") {
    for (const h of hits.slice(0, 3)) new Notification("CS2 Tracker: ціль досягнута", { body: `${h.name} — ${money(S.byName.get(h.name)?.best)}`, icon: "icon.svg" });
  }
}

function pageWatch() {
  const list = store.get("watch", []);
  app.innerHTML = head("Бажане", "Скіни, які хочете купити, і цільові ціни",
    `${"Notification" in window && Notification.permission !== "granted" ? `<button class="btn" id="b-notif">🔔 Увімкнути сповіщення</button>` : ""}`) +
    `<div class="card"><div class="row"><input class="input search" id="w-add" placeholder="Додати скін у бажане…"></div></div>
     <div class="card flush mt" id="tbl"></div>
     <p class="hint mt">Сайт перевіряє цілі щоразу, коли ви його відкриваєте. Для сповіщень 24/7 — програма для Windows/Mac.</p>` + foot();
  autocomplete($("#w-add"), n => watchDialog(n, route));
  $("#b-notif")?.addEventListener("click", () => Notification.requestPermission().then(() => route()));
  if (!list.length) { $("#tbl").innerHTML = `<div class="empty"><b>Список порожній</b>Знайдіть скін вище або натисніть «☆ У бажане» на сторінці скіна.</div>`; return; }
  const rows = list.map(w => ({ ...w, r: S.byName.get(w.name) })).filter(w => w.r);
  sortableTable($("#tbl"), rows, [
    { key: "name", title: "Скін", l: true, html: w => nameCell(w.name) },
    { key: "price", title: "Зараз", sort: w => w.r.best, html: w => priceCell(w.r.best, w.r.bestM) },
    { key: "target", title: "Ціль", sort: w => w.target, html: w => `${w.dir === "below" ? "≤" : "≥"} ${money(w.target)}` },
    { key: "left", title: "Залишилось", sort: w => watchStatus(w.r.best, w.target, w.dir)[1],
      html: w => { const [ok, left] = watchStatus(w.r.best, w.target, w.dir); return ok ? `<b class="up">✓ Ціль досягнута</b>` : left == null ? "—" : `${Math.abs(left).toFixed(1)}%`; } },
    { key: "c7", title: "7 днів", sort: w => w.r.c7, html: w => chg(w.r.c7) },
    { key: "spark", title: "Тренд", html: w => spark(w.r.sp) },
    { key: "x", title: "", html: () => `<span class="x" data-act="del">✕ Прибрати</span>` },
  ], { sortKey: "left", desc: false, onRow: (w, e) => {
    if (e.target.closest("[data-act=del]")) { store.set("watch", store.get("watch", []).filter(x => x.name !== w.name)); route(); }
    else location.hash = itemHref(w.name);
  } });
  $$("#tbl [data-act=del]").forEach(el => el.addEventListener("click", e => {
    const w = rows[+e.target.closest("tr").dataset.i]; store.set("watch", store.get("watch", []).filter(x => x.name !== w.name)); route();
  }));
}

// ================================================================== Кейси й наліпки

const tile = (name, href, { top = "", price, change, color } = {}) =>
  `<a class="card tile" href="${href}">${photo(name, { size: "360fx270f", color })}<div class="tb">${top ? `<div class="tw">${top}</div>` : ""}<div class="tn">${esc(name)}</div><div class="tp"><span>${price}</span>${change ?? ""}</div></div></a>`;

function pageCases(sub) {
  const view = sub === "stickers" ? "stickers" : "cases";
  app.innerHTML = head("Кейси й наліпки", "Що випадає з кейсів і скільки це коштує",
    `<div class="seg"><a class="${view === "cases" ? "on" : ""}" href="#/cases">Кейси</a><a class="${view === "stickers" ? "on" : ""}" href="#/cases/stickers">Наліпки</a></div>`) +
    `<div id="body"></div>` + foot();
  const body = $("#body");
  if (view === "stickers") {
    body.innerHTML = `<div class="card"><div class="row"><input class="input search" id="q" placeholder="Пошук наліпки: Katowice 2014, Holo, Crown…">${select("s-sort", SORTS.filter(s => !s[0].startsWith("c24")), store.get("st_sort", "best:desc"))}</div></div><div class="card flush mt" id="tbl"></div>`;
    const all = S.rows.filter(r => r.n.startsWith("Sticker |") && (r.best ?? r.ref));
    const [k0, d0] = store.get("st_sort", "best:desc").split(":");
    const t = sortableTable($("#tbl"), all, [
      { key: "name", title: "Наліпка", l: true, sort: r => r.n, html: r => nameCell(r.n) },
      { key: "best", title: "Купити від", sort: r => r.best, html: r => priceCell(r.best, r.bestM) },
      { key: "c7", title: "7 днів", sort: r => r.c7, html: r => chg(r.c7) },
      { key: "c30", title: "30 днів", sort: r => r.c30, html: r => chg(r.c30) },
      { key: "spark", title: "Тренд", html: r => spark(r.sp) },
    ], { sortKey: k0, desc: d0 === "desc", rowHref: r => itemHref(r.n) });
    $("#s-sort").onchange = () => { const v = $("#s-sort").value, [k, d] = v.split(":"); store.set("st_sort", v); t.setSort(k, d === "desc"); };
    $("#q").oninput = () => { const w = $("#q").value.toLowerCase().split(/\s+/).filter(Boolean); t.setRows(all.filter(r => w.every(x => r.low.includes(x)))); };
    return;
  }
  const cases = Object.entries(S.crates).map(([n, [items, rare]]) => ({ n, items, rare, r: S.byName.get(n) }))
    .filter(c => c.r).sort((a, b) => (b.n.endsWith(" Case") - a.n.endsWith(" Case")) || (b.r.best || 0) - (a.r.best || 0));
  let open = "";
  try { open = decodeURIComponent(location.hash.split("?c=")[1] || ""); } catch { open = ""; }
  const sel = cases.find(c => c.n === open) || null;
  if (!sel) {
    body.innerHTML = `<div class="card" style="margin-bottom:16px"><input class="input search" id="cq" placeholder="Пошук кейса: Kilowatt, Recoil, Revolution…" style="width:100%"></div><div class="tiles" id="ctiles"></div>`;
    const draw = q => {
      const w = q.toLowerCase().split(/\s+/).filter(Boolean);
      $("#ctiles").innerHTML = cases.filter(c => w.every(x => c.n.toLowerCase().includes(x))).map(c =>
        tile(c.n, `#/cases?c=${encodeURIComponent(c.n)}`, { top: `${c.items.length} скінів${c.rare.length ? " + ножі / рукавиці" : ""}`, price: money(c.r.best ?? c.r.ref), change: chg(c.r.c7), color: "#ff7a1a" })).join("");
    };
    $("#cq").oninput = () => draw($("#cq").value); draw("");
    return;
  }
  const minPrice = base => {
    let best = null;
    for (const w of WEARS) { const r = S.byName.get(`${base} (${w})`); if (r?.best && (best == null || r.best < best)) best = r.best; }
    const plain = S.byName.get(base); if (plain?.best && (best == null || plain.best < best)) best = plain.best;
    return best;
  };
  const anyName = base => WEARS.map(w => `${base} (${w})`).find(n => S.byName.has(n)) || base;
  const tableR = S.tables.rarities || [];
  const groups = {};
  for (const [base, ri] of sel.items) (groups[ri] ||= []).push(base);
  const order = Object.keys(groups).sort((a, b) => b - a);
  body.innerHTML = `<div class="row" style="margin-bottom:16px"><a class="btn" href="#/cases">← Усі кейси</a><a class="btn" href="${itemHref(sel.n)}">Графік ціни кейса</a></div>
    <div class="grid hero case" style="margin-bottom:8px"><div class="card photo-card">${photo(sel.n, { size: "512fx384f", big: true, color: "#ff7a1a" })}</div>
      <div class="card"><h2 style="margin:0 0 16px;font-size:24px">${esc(sel.n)}</h2>
        <div class="prices"><div><span class="lbl">Купити від</span><span class="big">${money(sel.r.best)}</span><span class="where">${esc(MARKET_TITLES[sel.r.bestM] || "")}</span></div>
          <div><span class="lbl">7 днів</span><span class="mid">${chg(sel.r.c7)}</span></div><div><span class="lbl">30 днів</span><span class="mid">${chg(sel.r.c30)}</span></div></div>
        <div class="facts mt"><div><div class="k">Скінів у кейсі</div><div class="v">${sel.items.length}</div></div><div><div class="k">Рідкісні (★)</div><div class="v">${sel.rare.length || "—"}</div></div></div></div></div>
    ${order.map(ri => {
      const [rn, color] = (tableR[ri] || "|#888").split("|");
      return `<h3 class="mt" style="display:flex;gap:10px;align-items:center;margin:26px 0 12px"><span class="dot" style="background:${color};width:9px;height:9px"></span>${esc(RARITY_UA[rn] || rn)} <small class="muted" style="font-weight:500">${groups[ri].length}</small></h3>
        <div class="tiles">${groups[ri].map(base => { const p = minPrice(base); return tile(base, itemHref(anyName(base)), { price: p ? "від " + money(p) : "—", color }); }).join("")}</div>`;
    }).join("")}
    ${sel.rare.length ? `<h3 style="margin:26px 0 12px">★ Рідкісні предмети <small class="muted" style="font-weight:500">${sel.rare.length}</small></h3><div class="tiles">${sel.rare.slice(0, 80).map(([base]) => { const p = minPrice(base);
      return tile(base, itemHref(anyName(base)), { price: p ? "від " + money(p) : "—", color: "#e4ae39" }); }).join("")}</div>` : ""}`;
}

function compareAdd(name) {
  const list = store.get("compare", []).filter(n => n !== name);
  list.push(name);
  store.set("compare", list.slice(-MAX_COMPARE));
}

async function pageCompare() {
  const list = store.get("compare", []).filter(n => S.byName.has(n));
  app.innerHTML = head("Порівняння скінів", `Поставте до ${MAX_COMPARE} скінів поруч: ціни, зміни й графік в одному місці`) +
    `<div class="card"><div class="row"><input class="input search" id="c-add" placeholder="${list.length >= MAX_COMPARE ? "Уже 3 скіни — новий замінить найстаріший" : "Додати скін до порівняння…"}">
      ${list.length ? `<button class="btn ghost" id="c-clear">Очистити</button>` : ""}</div></div>
     <div id="cmp" class="mt"></div>` + foot();
  autocomplete($("#c-add"), n => { compareAdd(n); route(); });
  $("#c-clear")?.addEventListener("click", () => { store.set("compare", []); route(); });
  if (!list.length) {
    $("#cmp").innerHTML = `<div class="steps">
        <div class="step"><span class="n">1</span><div><b>Знайдіть скін</b><span>Почніть вводити назву в полі вище або натисніть «⇄ Порівняти» на сторінці скіна.</span></div></div>
        <div class="step"><span class="n">2</span><div><b>Додайте ще 1–2</b><span>Наприклад, AK-47 Redline і M4A1-S Printstream, або один скін у різній якості.</span></div></div>
        <div class="step"><span class="n">3</span><div><b>Дивіться різницю</b><span>Зелене — краще значення: дешевше купити, дорожче продати, сильніше росте.</span></div></div></div>
      <div class="card empty"><b>Нічого порівнювати</b>Додайте перший скін через пошук.</div>`;
    return;
  }
  const colors = [accent(), "#34d399", "#6ea8ff"];
  const R = list.map(n => ({ n, r: S.byName.get(n), i: info(n) }));
  const metrics = [
    ["Купити від", x => x.r.best, "min", money],
    ["Продати одразу", x => x.r.sell, "max", money],
    ["Ринкова ціна", x => x.r.ref, null, money],
    ["Зміна за 24 год", x => x.r.c24, "max", v => chg(v)],
    ["Зміна за 7 днів", x => x.r.c7, "max", v => chg(v)],
    ["Зміна за 30 днів", x => x.r.c30, "max", v => chg(v)],
    ["Різниця купівлі й продажу", x => (x.r.best && x.r.sell ? (x.r.best / x.r.sell - 1) * 100 : null), "min", v => (v == null ? "—" : `${v.toFixed(1)}%`)],
    ["Маркетів із пропозиціями", x => marketsCount(x.r), "max", v => v],
    ["Рідкість", x => x.i.rarityUa, null, v => esc(v || "—")],
  ];
  const winner = (get, mode) => {
    if (!mode || R.length < 2) return -1;
    const vals = R.map(get);
    if (vals.some(v => v == null)) return -1;
    const best = mode === "min" ? Math.min(...vals) : Math.max(...vals);
    return vals.filter(v => v === best).length === 1 ? vals.indexOf(best) : -1;
  };
  $("#cmp").innerHTML = `<div class="grid" style="grid-template-columns:repeat(${R.length},1fr)">${R.map((x, k) => `
      <div class="card" style="border-top:3px solid ${colors[k]}"><div class="row" style="margin-bottom:10px"><span class="muted">Скін ${k + 1}</span><div style="flex:1"></div><button class="btn ghost sm" data-del="${esc(x.n)}">✕ Прибрати</button></div>
        <a class="cmp-photo" href="${itemHref(x.n)}">${photo(x.n, { size: "512fx384f", big: true })}</a>
        <h3 class="mt" style="margin-bottom:4px">${esc(x.n)}</h3><div class="muted">${[x.i.wearUa, x.i.typeUa].filter(Boolean).map(esc).join(" · ")}</div></div>`).join("")}</div>
    <div class="card flush mt"><h3>Що краще <small>зеленим — краще значення</small></h3><div class="table-wrap"><table class="t cmp-table"><thead><tr><th class="l"></th>${R.map((x, k) => `<th><span class="dot" style="background:${colors[k]}"></span> Скін ${k + 1}</th>`).join("")}</tr></thead><tbody>
      ${metrics.map(([t, get, mode, fmt]) => { const w = winner(get, mode); return `<tr><td class="l">${t}</td>${R.map((x, k) => `<td class="${k === w ? "win" : ""}"><b>${fmt(get(x))}</b>${k === w ? " ✓" : ""}</td>`).join("")}</tr>`; }).join("")}
    </tbody></table></div></div>
    <div class="card mt"><div class="chart-top"><h3 style="margin:0">Як змінювалась ціна, %</h3><div class="grow"></div>
       <div class="seg" id="per"><button data-d="3">3 дні</button><button data-d="30">30 днів</button><button data-d="90">90 днів</button><button data-d="99999">Усе</button></div></div>
       <div class="chart-box" id="chart"></div><div class="hint">Усі лінії починаються з 0%, щоб було видно, який скін росте швидше, навіть якщо ціни дуже різні.</div></div>`;
  $$("[data-del]").forEach(el => (el.onclick = () => { store.set("compare", store.get("compare", []).filter(n => n !== el.dataset.del)); route(); }));
  const hs = await Promise.all(list.map(n => history(n).catch(() => null)));
  let days = store.get("cmp_days", 30);
  const draw = () => {
    $$("#per button").forEach(b => b.classList.toggle("on", +b.dataset.d === days));
    lineChart($("#chart"), list.map((n, k) => {
      const pts = hs[k] ? seriesPoints(hs[k], "ref", days) : [];
      const base = pts[0]?.[1];
      return { label: n, color: colors[k], points: base ? pts.map(([t, v]) => [t, (v / base - 1) * 100]) : [] };
    }), { percent: true });
  };
  $$("#per button").forEach(b => (b.onclick = () => { days = +b.dataset.d; store.set("cmp_days", days); draw(); }));
  if (document.body.contains($("#chart"))) draw();
}

// ================================================================== Калькулятори

function pageTools(sub) {
  const view = sub === "tradeup" ? "tradeup" : "sell";
  app.innerHTML = head("Калькулятори", view === "sell" ? "Де продати вигідніше і скільки реально отримаєте після комісії" : "Що може випасти з контракту обміну і чи вийде в плюс",
    `<div class="seg"><a class="${view === "sell" ? "on" : ""}" href="#/tools/sell">Продаж після комісій</a><a class="${view === "tradeup" ? "on" : ""}" href="#/tools/tradeup">Трейд-ап (контракт)</a></div>`) + `<div id="body"></div>` + foot();
  if (view === "tradeup") return tradeupTool($("#body"));
  const F = fees();
  $("#body").innerHTML = `<div class="steps">
      <div class="step"><span class="n">1</span><div><b>Виберіть скін</b><span>або введіть свою ціну, якщо хочете порахувати будь-яку суму.</span></div></div>
      <div class="step"><span class="n">2</span><div><b>Порівняйте маркети</b><span>Сайт віднімає комісію кожного маркету й сортує від найвигіднішого.</span></div></div>
      <div class="step"><span class="n">3</span><div><b>Виберіть спосіб</b><span>«Виставити» — дорожче, але треба чекати. «Одразу» — гроші зараз.</span></div></div></div>
    <div class="grid chart-card"><div class="card"><h3>Скільки отримаю на руки</h3>
      <div class="row"><input class="input search" id="s-item" placeholder="Виберіть скін…"><span class="muted">або</span><input class="input" id="s-price" type="number" min="0" step="0.01" placeholder="своя ціна, $" style="width:150px"></div>
      <div id="s-pick" class="mt"></div><div id="s-out" class="mt"></div></div>
    <div class="card"><h3>Комісії маркетів <small>для продавця, можна змінити</small></h3>
      <table class="t fees"><tbody>${Object.keys(DEFAULT_FEES).map(m => `<tr><td class="l">${MARKET_TITLES[m]}</td><td><input class="input" data-fee="${m}" type="number" min="0" max="50" step="0.5" style="width:90px;height:34px;text-align:right" value="${(F[m] * 100).toFixed(1)}"> %</td></tr>`).join("")}</tbody></table>
      <div class="row mt"><button class="btn ghost" id="f-reset">Скинути до стандартних</button></div></div></div>`;
  // одразу показуємо приклад: найдорожчий ваш скін або AK-47 | Redline
  const mine = store.get("my", []).map(x => S.byName.get(x.name)).filter(r => r?.ref).sort((a, b) => b.ref - a.ref)[0];
  let item = mine?.n || (S.byName.has("AK-47 | Redline (Field-Tested)") ? "AK-47 | Redline (Field-Tested)" : null);
  if (item) $("#s-item").value = item;
  const calc = () => {
    const own = parseFloat($("#s-price").value);
    let rows;
    if (!isNaN(own) && own > 0) { rows = Object.keys(DEFAULT_FEES).map(m => ({ market: m, price: own + .01, buy_order: null })); $("#s-pick").innerHTML = ""; }
    else if (item) {
      const r = S.byName.get(item);
      rows = S.markets.map((m, i) => ({ market: m, price: r.p[i], buy_order: orderOf(r, m) })).filter(x => x.price || x.buy_order);
      $("#s-pick").innerHTML = `<div class="name" style="min-width:0">${photo(item)}<div><div class="nm">${esc(item)}</div><div class="sub2">купити від ${money(r.best)} · ринкова ${money(r.ref)}</div></div></div>`;
    } else {
      $("#s-pick").innerHTML = ""; $("#s-out").innerHTML = `<div class="empty" style="padding:30px 10px"><b>Виберіть скін або введіть ціну</b>Результат з'явиться тут.</div>`; return;
    }
    const opts = sellOptions(rows, F, MARKET_TITLES);
    const best = opts[0];
    $("#s-out").innerHTML = (best ? `<div class="note-bar" style="border-color:rgba(52,211,153,.3);background:rgba(52,211,153,.06)"><span>🏆 Найвигідніше: <b>${esc(best.title)}</b> — отримаєте <b class="up">${money(best.best)}</b></span></div>` : "") +
      `<div class="table-wrap"><table class="t"><thead><tr><th class="l">Маркет</th><th>Комісія</th><th>Виставити → на руки</th><th>Одразу в ордер → на руки</th></tr></thead><tbody>
      ${opts.map((o, k) => `<tr><td class="l"><b>${esc(o.title)}</b></td><td class="muted">${(o.fee * 100).toFixed(1)}%</td>
        <td><div class="net"><span class="from">${money(o.list)} →</span><b>${money(o.listNet)}</b></div></td>
        <td>${o.instant ? `<div class="net"><span class="from">${money(o.instant)} →</span><b>${money(o.instantNet)}</b></div>` : `<span class="muted">немає ордерів</span>`}</td></tr>`).join("")}</tbody></table></div>`;
  };
  autocomplete($("#s-item"), n => { item = n; $("#s-price").value = ""; calc(); });
  $("#s-price").oninput = calc;
  $$("[data-fee]").forEach(inp => (inp.oninput = () => {
    const v = Math.min(50, Math.max(0, parseFloat(inp.value) || 0));
    F[inp.dataset.fee] = v / 100;
    store.set("fees", Object.fromEntries(Object.entries(F).filter(([k, x]) => x !== DEFAULT_FEES[k])));
    calc();
  }));
  $("#f-reset").onclick = () => { store.set("fees", {}); route(); };
  calc();
}

let POOL = null;
function tradeupPool() {
  if (POOL) return POOL;
  POOL = {};                        // колекція → рідкість → Map(base → {base, minF, maxF})
  const rar = S.tables.rarities || [], cols = S.tables.collections || [];
  for (const [name, m] of Object.entries(S.meta)) {
    if (!m || m[5] == null || m[5] < 0) continue;
    const { prefix, base } = splitName(name);
    if (prefix) continue;
    const rarity = (rar[m[0]] || "").split("|")[0], col = cols[m[5]];
    if (!RARITY_ORDER.includes(rarity) || !col) continue;
    ((POOL[col] ||= {})[rarity] ||= new Map()).set(base, { base, minF: m[3], maxF: m[4] });
  }
  return POOL;
}

function tradeupTool(body) {
  const slots = store.get("tradeup", []).filter(s => s && S.byName.has(s.name)).slice(0, 10);
  body.innerHTML = `<div class="steps">
      <div class="step"><span class="n">1</span><div><b>Додайте 10 скінів</b><span>Однієї рідкості, без ножів. Можна один скін і кнопку «×10».</span></div></div>
      <div class="step"><span class="n">2</span><div><b>Вкажіть float</b><span>Число зношеності кожного скіна (є в інспекті гри). Ми підставили середнє.</span></div></div>
      <div class="step"><span class="n">3</span><div><b>Дивіться результат</b><span>Що може випасти, з яким шансом, і чи окупиться контракт.</span></div></div></div>
    <div class="card"><div class="row"><h3 style="margin:0">Контракт <small id="t-count"></small></h3><div style="flex:1"></div>
      <div class="ac" style="max-width:460px"><input class="input search" id="t-add" placeholder="Додати скін (з якістю)…"></div><button class="btn ghost" id="t-clear">Очистити</button></div>
      <div class="slot-grid mt" id="t-slots"></div></div>
    <div class="card mt" id="t-out"></div>`;
  autocomplete($("#t-add"), n => {
    if (slots.length >= 10) { toast("Уже 10 скінів"); return; }
    const i = info(n), [a, b] = WEAR_FLOATS[i.wear] || [i.minF ?? 0, i.maxF ?? 1];
    const lo = Math.max(a, i.minF ?? 0), hi = Math.min(b, i.maxF ?? 1);
    slots.push({ name: n, float: +((lo + hi) / 2).toFixed(4) }); save(); $("#t-add").value = "";
  });
  const save = () => { store.set("tradeup", slots); render(); };
  $("#t-clear").onclick = () => { slots.length = 0; save(); };
  function render() {
    $("#t-count").textContent = `${slots.length} з 10`;
    $("#t-slots").innerHTML = Array.from({ length: 10 }, (_, k) => {
      const s = slots[k];
      if (!s) return `<div class="slot">Слот ${k + 1}<br>порожній</div>`;
      return `<div class="slot full"><span class="rm" data-rm="${k}" title="Прибрати">✕</span>${photo(s.name)}<div class="sn">${esc(s.name)}</div>
        <input class="input" data-f="${k}" type="number" min="0" max="1" step="0.001" value="${s.float}" title="Float">
        <span class="muted" style="font-size:12px">${money(S.byName.get(s.name)?.best)}${slots.length < 10 ? ` · <a data-dup="${k}" style="color:var(--accent);cursor:pointer">×10</a>` : ""}</span></div>`;
    }).join("");
    $$("[data-f]").forEach(inp => (inp.onchange = () => { slots[+inp.dataset.f].float = Math.min(1, Math.max(0, parseFloat(inp.value) || 0)); save(); }));
    $$("[data-rm]").forEach(el => (el.onclick = () => { slots.splice(+el.dataset.rm, 1); save(); }));
    $$("[data-dup]").forEach(el => (el.onclick = () => { const s = slots[+el.dataset.dup]; while (slots.length < 10) slots.push({ ...s }); save(); }));
    if (!slots.length) { $("#t-out").innerHTML = `<div class="empty" style="padding:30px 10px"><b>Результат з'явиться тут</b>Додайте скіни в контракт через пошук.</div>`; return; }
    const pool = tradeupPool();
    const inputs = slots.map(s => { const i = info(s.name); return { base: i.base, collection: i.collection, rarity: i.rarity, float: s.float, minF: i.minF, maxF: i.maxF, price: S.byName.get(s.name)?.best, stattrak: i.stattrak }; });
    const outcomesBy = {};
    for (const inp of inputs) {
      const nr = nextRarity(inp.rarity);
      if (nr && pool[inp.collection]?.[nr]) outcomesBy[inp.collection] = [...pool[inp.collection][nr].values()];
    }
    const res = tradeup(inputs, outcomesBy, n => S.byName.get(n)?.best ?? null);
    $("#t-out").innerHTML = `<h3>Результат</h3>${res.errors.map(e => `<div class="note-bar warn">${esc(e)}</div>`).join("")}
      <div class="grid kpis" style="grid-template-columns:repeat(4,1fr)">
        <div><div class="kpi"><div class="cap">Вартість входу</div><div class="val">${money(res.cost)}</div><div class="note">10 скінів за найнижчою ціною</div></div></div>
        <div><div class="kpi"><div class="cap">Очікуваний результат</div><div class="val">${money(res.expected)}</div><div class="note">середнє з урахуванням шансів</div></div></div>
        <div><div class="kpi"><div class="cap">Середній прибуток</div><div class="val ${cls(res.profit)}">${money(res.profit)}</div><div class="note">результат мінус вхід</div></div></div>
        <div><div class="kpi"><div class="cap">Шанс на прибуток</div><div class="val ${cls(res.profit)}">${(res.chanceProfit * 100 || 0).toFixed(0)}%</div><div class="note">випаде дорожче за вхід</div></div></div></div>
      ${res.outcomes.length ? `<div class="table-wrap"><table class="t"><thead><tr><th class="l">Може випасти</th><th>Float</th><th>Шанс</th><th>Ціна</th></tr></thead><tbody>
      ${res.outcomes.map(o => `<tr class="click" data-href="${esc(itemHref(o.name))}"><td class="l">${nameCell(o.name)}</td><td>${o.float.toFixed(4)}</td><td><b>${(o.chance * 100).toFixed(1)}%</b></td><td class="${(o.price || 0) > res.cost ? "up" : ""}"><b>${money(o.price)}</b></td></tr>`).join("")}</tbody></table></div>` : ""}
      <div class="hint mt">Правило з жовтня 2023: float результату залежить від середнього «відносного» float входів. Ціни — найдешевша пропозиція на маркетах.</div>`;
    $$("#t-out tr[data-href]").forEach(tr => tr.addEventListener("click", () => (location.hash = tr.dataset.href)));
  }
  render();
}

// ================================================================== Угоди

function pageDeals() {
  const deals = store.get("deals", []);
  app.innerHTML = head("Угоди", "Покупки й продажі та прибуток по місяцях (метод FIFO)", `<button class="btn primary" id="b-add">+ Нова угода</button>`) +
    `<div class="grid kpis" id="kpis"></div><div class="grid chart-card"><div class="card flush" id="tbl"></div><div class="card" id="months"></div></div>` + foot();
  $("#b-add").onclick = () => dealDialog(null, route);
  if (!deals.length) { $("#tbl").innerHTML = `<div class="empty"><b>Угод ще немає</b>Записуйте покупки й продажі — сайт порахує реальний прибуток.</div>`; $("#months").innerHTML = `<h3>По місяцях</h3><div class="muted">Порожньо.</div>`; return; }
  const res = fifoPnl(deals);
  const openVal = Object.entries(res.open).reduce((s, [n, [q]]) => s + (S.byName.get(n)?.ref || 0) * q, 0);
  const openCost = Object.values(res.open).reduce((s, [q, p]) => s + q * p, 0);
  const spent = deals.filter(d => d.kind === "buy").reduce((s, d) => s + d.price * d.quantity, 0);
  const kpi = (cap, val, note, c = "") => `<div class="card kpi"><div class="cap">${cap}</div><div class="val ${c}">${val}</div><div class="note">${note}</div></div>`;
  $("#kpis").innerHTML = kpi("Зароблено (продано)", money(res.realized), "реалізований прибуток", cls(res.realized)) +
    kpi("Відкриті позиції", money(openVal), `куплено за ${money(openCost)} · ${pct(openCost ? (openVal / openCost - 1) * 100 : null)}`, cls(openVal - openCost)) +
    kpi("Усього витрачено", money(spent), `${deals.length} угод`);
  sortableTable($("#tbl"), [...deals].sort((a, b) => b.ts - a.ts), [
    { key: "ts", title: "Дата", l: true, sort: d => d.ts, html: d => new Date(d.ts * 1000).toLocaleDateString("uk-UA") },
    { key: "name", title: "Скін", l: true, html: d => nameCell(d.name) },
    { key: "kind", title: "Тип", html: d => (d.kind === "buy" ? "Купівля" : `<span class="up">Продаж</span>`) },
    { key: "q", title: "К-сть", html: d => d.quantity },
    { key: "price", title: "Ціна", sort: d => d.price, html: d => money(d.price) },
    { key: "pnl", title: "Прибуток", html: d => (d.kind === "sell" ? `<span class="${cls(res.sells[d.id])}">${money(res.sells[d.id])}</span>` : "") },
    { key: "x", title: "", html: () => `<span class="x" data-act="del">✕</span>` },
  ], { sortKey: "ts", onRow: (d, e) => { if (e.target.closest("[data-act=del]")) { store.set("deals", store.get("deals", []).filter(x => x.id !== d.id)); route(); } } });
  $$("#tbl [data-act=del]").forEach(el => el.addEventListener("click", e => {
    const tr = e.target.closest("tr"); const sorted = [...deals].sort((a, b) => b.ts - a.ts); const d = sorted[+tr.dataset.i];
    store.set("deals", store.get("deals", []).filter(x => x.id !== d.id)); route();
  }));
  const maxAbs = Math.max(...res.months.map(m => Math.abs(m[3])), 1);
  $("#months").innerHTML = `<h3>Прибуток по місяцях</h3><div class="bars">${res.months.map(([m, , , p]) => `<div class="b"><span>${new Date(m + "-15").toLocaleDateString("uk-UA", { month: "long", year: "numeric" })}</span><div class="track"><div class="fill" style="width:${Math.abs(p) / maxAbs * 100}%;${p < 0 ? "background:var(--red)" : ""}"></div></div><span class="${cls(p)}">${money(p)}</span></div>`).join("")}</div>`;
}

init();
