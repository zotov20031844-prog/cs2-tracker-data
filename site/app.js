// CS2 Tracker — сайт. Сторінки: Ринок, Топ рухів, Скін, Мої скіни, Бажане, Кейси, Порівняння, Калькулятори, Угоди.
import {
  S, loadAll, info, splitName, imageUrl, history, seriesPoints, wearVariants, kindVariants, loadShard, shardOf,
  MARKET_TITLES, MARKET_KIND, MARKET_LINKS, WEARS, WEAR_UA, WEAR_SHORT, WEAR_FLOATS, RARITY_UA, TYPE_UA,
  CUR, loadRate, money, pct, cls, store,
} from "./data.js";
import { DEFAULT_FEES, sellOptions, dealVerdict, tradeup, nextRarity, RARITY_ORDER, fifoPnl, watchStatus } from "./calc.js";
import {
  esc, $, $$, itemHref, toast, photo, nameCell, chg, spark, lineChart, autocomplete, modal, startSnow, setSnow, snowMode,
  capAll, sortableTable,
} from "./ui.js";

const app = $("#app");
const MAX_COMPARE = 3;
const accent = () => getComputedStyle(document.body).getPropertyValue("--accent").trim() || "#ff7a1a";
const SERIES_COLORS = { ref: "#ff7a1a", skinport: "#6ea8ff", csgomarket: "#c084fc", csfloat: "#3ddc97" };
const SERIES_TITLES = { ref: "Ринкова ціна", skinport: "Skinport", csgomarket: "Market.CSGO", csfloat: "CSFloat" };

// ================================================================== запуск (init() викликається в кінці файлу)

async function init() {
  setupSidebar();
  startSnow();
  try {
    await loadAll(t => ($("#loader-text").textContent = t));
  } catch (e) {
    app.innerHTML = `<div class="empty"><b>Не вдалося завантажити ціни</b>Перевірте інтернет і оновіть сторінку.<br><small class="muted">${esc(e.message)}</small></div>`;
    $("#status").textContent = "Немає з'єднання";
    return;
  }
  loadRate();
  const d = new Date(S.ts * 1000);
  $("#status").innerHTML = `<span class="live"></span><div>Ціни оновлено<br><b>${d.toLocaleString("uk-UA", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</b><br>${S.rows.length.toLocaleString("uk-UA")} предметів</div>`;
  addEventListener("hashchange", route);
  route();
  checkWatch();
}

// ================================================================== вхід через Steam (OpenID)
// Сайт відправляє на офіційну сторінку входу Steam. Пароль бачить лише Steam, нам повертається тільки SteamID.
const STEAM_SVG = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2a10 10 0 0 0-9.96 9.04l5.35 2.21a2.83 2.83 0 0 1 1.6-.49l2.39-3.46v-.05a3.78 3.78 0 1 1 3.78 3.78h-.09l-3.4 2.43v.13a2.84 2.84 0 0 1-5.62.56L2.3 14.6A10 10 0 1 0 12 2zm-4.72 15.18-1.23-.5a2.13 2.13 0 1 0 1.17-2.9l1.27.52a1.57 1.57 0 1 1-1.2 2.9zm9.73-7.86a2.52 2.52 0 1 0-2.52 2.52 2.52 2.52 0 0 0 2.52-2.52zm-4.4 0a1.89 1.89 0 1 1 1.88 1.89 1.89 1.89 0 0 1-1.88-1.89z"/></svg>`;

function steamLoginUrl() {
  const back = location.origin + location.pathname;
  const p = new URLSearchParams({
    "openid.ns": "http://specs.openid.net/auth/2.0", "openid.mode": "checkid_setup",
    "openid.return_to": back + "?login=steam", "openid.realm": location.origin + "/",
    "openid.identity": "http://specs.openid.net/auth/2.0/identifier_select",
    "openid.claimed_id": "http://specs.openid.net/auth/2.0/identifier_select",
  });
  return "https://steamcommunity.com/openid/login?" + p;
}
function steamLoginReturn() {
  const q = new URLSearchParams(location.search);
  if (q.get("login") !== "steam") return;
  const id = (q.get("openid.claimed_id") || "").match(/\/openid\/id\/(\d{17})$/);
  history.replaceState(null, "", location.pathname + (q.get("data") ? "?data=" + q.get("data") : "") + "#/my");
  if (id && q.get("openid.mode") === "id_res") { store.set("steam_login", id[1]); store.set("steam_id", "https://steamcommunity.com/profiles/" + id[1]); toast("Ви ввійшли через Steam"); }
  else toast("Вхід через Steam скасовано");
}
// На Cloudflare є свій сервер (/auth, /api) — вхід перевіряється і інвентар вантажиться сам.
const SERVER = new URLSearchParams(location.search).has("server") ||
  !(location.hostname.endsWith("github.io") || ["localhost", "127.0.0.1", ""].includes(location.hostname));
const loginHref = () => (SERVER ? "/auth/steam" : steamLoginUrl());
export const steamButton = (text = "Увійти через Steam") => `<a class="btn steam" href="${loginHref()}">${STEAM_SVG}<span>${text}</span></a>`;
async function steamProfile(id) {
  const cachedP = store.get("steam_profile", null);
  if (cachedP && cachedP.steamid === id && Date.now() / 1000 - (cachedP.t || 0) < 6 * 3600) return cachedP;
  if (!SERVER) return { steamid: id, name: "Steam " + id.slice(-5) };
  try {
    const p = await (await fetch(`/api/profile/${id}`)).json();
    if (p && p.name) { const v = { ...p, t: Date.now() / 1000 }; store.set("steam_profile", v); return v; }
  } catch { /* лишаємо без ніка */ }
  return cachedP && cachedP.steamid === id ? cachedP : { steamid: id, name: "Гравець Steam" };
}

async function renderSteamBox() {
  const box = $("#userchip");
  const id = store.get("steam_login", null);
  if (!id) { box.innerHTML = steamButton(); return; }
  const draw = p => {
    box.innerHTML = `<div class="user-chip" id="uchip">${p.avatarSmall || p.avatar ? `<img src="${esc(p.avatarSmall || p.avatar)}" alt="">` : `<span class="ava"></span>`}
      <span class="nick">${esc(p.name)}</span><span class="chev">▾</span>
      <div class="user-menu"><div class="who">Ви ввійшли через Steam</div>
        <a href="#/my">${STEAM_SVG.replace("<svg", '<svg width="16" height="16"')} Мої скіни</a>
        <a id="um-sync">⟳ Оновити інвентар</a>
        <a href="https://steamcommunity.com/profiles/${id}" target="_blank" rel="noopener">↗ Профіль у Steam</a>
        <a class="out" id="um-out">⎋ Вийти</a></div></div>`;
    const chip = $("#uchip");
    chip.onclick = e => { if (!e.target.closest(".user-menu")) chip.classList.toggle("open"); };
    document.addEventListener("click", e => { if (!e.target.closest("#uchip")) chip.classList.remove("open"); });
    $("#um-sync").onclick = () => { chip.classList.remove("open"); steamImport(); };
    $("#um-out").onclick = () => { store.set("steam_login", null); store.set("steam_profile", null); renderSteamBox(); route(); };
  };
  const quick = store.get("steam_profile", null);
  draw(quick && quick.steamid === id ? quick : { steamid: id, name: "Steam…" });
  draw(await steamProfile(id));
}

function setupSidebar() {
  document.body.dataset.bg = new URLSearchParams(location.search).get("bg") || localStorage.getItem("bg") || "tactical";
  steamLoginReturn();
  renderSteamBox();
  $$("#currency-seg button").forEach(b => {
    b.classList.toggle("on", b.dataset.cur === CUR.code);
    b.onclick = () => {
      CUR.code = b.dataset.cur; localStorage.setItem("cur", CUR.code);
      $$("#currency-seg button").forEach(x => x.classList.toggle("on", x === b));
      route();
    };
  });
  $$("#snow-seg button").forEach(b => {
    b.classList.toggle("on", b.dataset.snow === snowMode());
    b.onclick = () => { setSnow(b.dataset.snow); $$("#snow-seg button").forEach(x => x.classList.toggle("on", x === b)); };
  });
}

function pageLogin(id) {
  if (/^\d{17}$/.test(id)) {
    store.set("steam_login", id); store.set("steam_id", "https://steamcommunity.com/profiles/" + id);
    store.set("steam_profile", null);
    renderSteamBox(); toast("Ви ввійшли через Steam");
    location.replace("#/my");
    steamImport();
    return;
  }
  location.replace("#/my");
}

const PAGES = { login: pageLogin, market: pageMarket, movers: pageMovers, item: pageItem, my: pageMy, watch: pageWatch,
  cases: pageCases, compare: pageCompare, tools: pageTools, deals: pageDeals };

function route() {
  const lq = location.hash.match(/[?&]login=(\w+)/);
  if (lq) { toast(lq[1] === "cancel" ? "Вхід через Steam скасовано" : "Не вдалося перевірити вхід через Steam"); history.replaceState(null, "", location.pathname + location.search + "#/my"); }
  const [, page = "market", ...rest] = location.hash.split("?")[0].split("/");
  const fn = PAGES[page] || pageMarket;
  $$("#nav a").forEach(a => a.classList.toggle("on", a.dataset.page === (PAGES[page] ? page : "market")));
  app.innerHTML = "";
  fn(decodeURIComponent(rest.join("/")));
  if (page !== "item") scrollTo(0, 0);
  capAll(app);
}

const head = (title, sub = "", right = "") =>
  `<div class="page-head"><h1>${title}</h1><div class="sub">${sub}</div><div class="grow"></div>${right}</div>`;
const foot = () => `<footer class="foot">Ціни з 11 маркетів оновлюються щогодини безкоштовним збирачем на GitHub. Це не фінансова порада.</footer>`;
const priceCell = (v, m) => `<div class="pricecell"><b>${money(v)}</b><small>${m ? esc(MARKET_TITLES[m] || m) : ""}</small></div>`;
const marketsCount = r => r.p.filter(Boolean).length;

// За якою ціною рахувати «Мої скіни»
function valueSources() {
  return [["ref", "Ринкова ціна (медіана)"], ["best", "Найдешевше купити"], ["sell", "Продати одразу (ордер)"],
    ...S.markets.map(m => [m, MARKET_TITLES[m] || m])];
}
function valueOf(r, src) {
  if (!r) return null;
  if (src === "ref") return r.ref ?? r.best;
  if (src === "best") return r.best ?? r.ref;
  if (src === "sell") return r.sell;
  const i = S.markets.indexOf(src);
  return i >= 0 ? r.p[i] : r.ref;
}

// ================================================================== Ринок

function pageMarket() {
  const types = [...new Set(S.tables.types || [])];
  const rarities = [...new Set((S.tables.rarities || []).map(r => r.split("|")[0]))];
  app.innerHTML = head("Ринок", `${S.rows.length.toLocaleString("uk-UA")} предметів · найдешевше купити й найдорожче продати на 11 маркетах`) + `
    <div class="card"><div class="row">
      <input class="input search" id="q" placeholder="Пошук: AK-47 Redline, Butterfly, Kilowatt…" autocomplete="off">
      <select class="input" id="type"><option value="">Усі типи</option>${types.map(t => `<option value="${esc(t)}">${esc(TYPE_UA[t] || t)}</option>`).join("")}</select>
      <select class="input" id="rar"><option value="">Будь-яка рідкість</option>${rarities.map(r => `<option value="${esc(r)}">${esc(RARITY_UA[r] || r)}</option>`).join("")}</select>
      <select class="input" id="wear"><option value="">Будь-яка якість</option>${WEARS.map(w => `<option value="${w}">${WEAR_UA[w]}</option>`).join("")}</select>
      <input class="input" id="pmin" type="number" min="0" step="0.5" placeholder="Ціна від" style="width:110px">
      <input class="input" id="pmax" type="number" min="0" step="0.5" placeholder="до" style="width:90px">
      <label class="chk"><input type="checkbox" id="liq" checked> лише ліквідні</label>
    </div></div>
    <div class="card mt" style="padding:6px 6px 0" id="tbl"></div>` + foot();
  const st = store.get("market_filters", {});
  for (const id of ["q", "type", "rar", "wear", "pmin", "pmax"]) if (st[id] != null) $("#" + id).value = st[id];
  if (st.liq === false) $("#liq").checked = false;
  const cols = [
    { key: "name", title: "Скін", l: true, sort: r => r.n, html: r => nameCell(r.n) },
    { key: "best", title: "Купити від", sort: r => r.best, html: r => priceCell(r.best, r.bestM) },
    { key: "sell", title: "Продати одразу", sort: r => r.sell, html: r => priceCell(r.sell, r.sellM) },
    { key: "c24", title: "24 год", sort: r => r.c24, html: r => chg(r.c24) },
    { key: "c7", title: "7 днів", sort: r => r.c7, html: r => chg(r.c7) },
    { key: "c30", title: "30 днів", sort: r => r.c30, html: r => chg(r.c30) },
    { key: "spark", title: "Тренд", html: r => spark(r.sp) },
    { key: "mk", title: "Маркетів", sort: marketsCount, html: r => `<span class="muted">${marketsCount(r)}</span>` },
  ];
  const table = sortableTable($("#tbl"), [], cols, { sortKey: "best", rowHref: r => itemHref(r.n) });
  const apply = () => {
    const f = { q: $("#q").value.trim().toLowerCase(), type: $("#type").value, rar: $("#rar").value, wear: $("#wear").value,
      pmin: parseFloat($("#pmin").value), pmax: parseFloat($("#pmax").value), liq: $("#liq").checked };
    store.set("market_filters", { ...f, q: $("#q").value });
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
  const st = store.get("movers", { period: "c24", min: 1 });
  app.innerHTML = head("Топ рухів", "Лише ліквідні предмети (є на 5+ маркетах і регулярно продаються), щоб не було фейкових стрибків",
    `<div class="seg" id="per"><button data-p="c24">24 год</button><button data-p="c7">7 днів</button><button data-p="c30">30 днів</button></div>
     <input class="input" id="min" type="number" min="0" step="0.5" style="width:120px" title="Мінімальна ціна, $" placeholder="Від $">`) +
    `<div class="grid two"><div class="card" style="padding:6px 6px 0"><h3 style="padding:12px 14px 0">Найбільше виросли</h3><div id="up"></div></div>
     <div class="card" style="padding:6px 6px 0"><h3 style="padding:12px 14px 0">Найбільше впали</h3><div id="down"></div></div></div>
     <p class="hint mt">Зміни за 7 і 30 днів поки рахуються з медіан продажів Skinport (продажів ≥ 5). Коли наш збирач накопичить власну історію, вони рахуватимуться з неї.</p>` + foot();
  $("#min").value = st.min;
  const draw = () => {
    const key = st.period;
    $$("#per button").forEach(b => b.classList.toggle("on", b.dataset.p === key));
    const list = S.rows.filter(r => {
      const p = r.best ?? r.ref;
      if (r[key] == null || p == null || p < st.min || marketsCount(r) < 5) return false;
      if (key === "c24" && r.v24 < 3 && (r.st?.[1] || 0) < 15) return false;   // мало продажів — стрибок може бути випадковим
      if (key === "c7" && r.st?.[1] != null && r.st[1] < 5 && S.days < 8) return false;
      if (key === "c30" && r.st?.[3] != null && r.st[3] < 5 && S.days < 31) return false;
      return Math.abs(r[key]) < 300;
    });
    const cols = [
      { key: "name", title: "Скін", l: true, html: r => nameCell(r.n) },
      { key: "price", title: "Ціна", html: r => `<b>${money(r.best ?? r.ref)}</b>` },
      { key: "spark", title: "Тренд", html: r => spark(r.sp, 92, 28) },
      { key: "ch", title: "Зміна", html: r => chg(r[key]) },
    ];
    sortableTable($("#up"), list.filter(r => r[key] > 0).sort((a, b) => b[key] - a[key]).slice(0, 60), cols, { pageSize: 30, rowHref: r => itemHref(r.n) });
    sortableTable($("#down"), list.filter(r => r[key] < 0).sort((a, b) => a[key] - b[key]).slice(0, 60), cols, { pageSize: 30, rowHref: r => itemHref(r.n) });
  };
  $$("#per button").forEach(b => (b.onclick = () => { st.period = b.dataset.p; store.set("movers", st); draw(); }));
  $("#min").oninput = () => { st.min = parseFloat($("#min").value) || 0; store.set("movers", st); draw(); };
  draw();
}

// ================================================================== Сторінка скіна

async function pageItem(name) {
  const r = S.byName.get(name);
  if (!r) { app.innerHTML = `<div class="empty"><b>Предмет не знайдено</b>${esc(name)}</div>`; return; }
  const i = info(name);
  const wears = wearVariants(name).filter(w => i.wear);
  const kinds = kindVariants(name);
  const title = i.wear ? name.slice(0, -(i.wear.length + 3)) : name;
  const my = store.get("my", []).find(x => x.name === name);
  const watched = store.get("watch", []).some(x => x.name === name);
  const links = Object.entries(MARKET_LINKS).map(([m, f]) => `<a class="btn sm" target="_blank" rel="noopener" href="${f(name)}">${MARKET_TITLES[m]} ↗</a>`).join("");
  const floatBar = (i.minF != null && i.maxF != null) ? `
    <div class="k">Float</div><div class="v"><div class="floatbar">${WEARS.map(w => { const [a, b] = WEAR_FLOATS[w]; return `<span style="width:${(b - a) * 100}%;background:${{ "Factory New": "#3d8bfd", "Minimal Wear": "#3ddc97", "Field-Tested": "#e8d36a", "Well-Worn": "#f59e4a", "Battle-Scarred": "#ff6b6b" }[w]}"></span>`; }).join("")}
      <div class="rng" style="left:${i.minF * 100}%;width:${(i.maxF - i.minF) * 100}%"></div></div>
      <div class="hint" style="margin-top:4px">цей скін буває: ${i.minF.toFixed(2)} – ${i.maxF.toFixed(2)}</div></div>` : "";
  app.innerHTML = `
    <div class="item-head">
      <h1>${esc(title)}<small>${[i.wearUa, i.typeUa, i.collection].filter(Boolean).map(esc).join(" · ")}</small></h1>
      <div class="row">
        <button class="btn ${watched ? "on" : ""}" id="b-watch">${watched ? "★ У бажаному" : "☆ У бажане"}</button>
        <button class="btn" id="b-cmp">⇄ Порівняти</button>
        <button class="btn" id="b-my">${my ? "✓ У моїх скінах" : "+ До моїх скінів"}</button>
        <button class="btn" id="b-deal">+ Угода</button>
        <button class="btn ghost" id="b-copy">Копіювати назву</button>
      </div>
    </div>
    <div class="grid hero">
      <div class="card">${photo(name, { size: "512fx384f", big: true })}
        <div class="badges">${i.rarityUa ? `<span class="badge" style="color:${i.color};border-color:${i.color}55">${esc(i.rarityUa)}</span>` : ""}
          ${i.wear ? `<span class="badge">${WEAR_SHORT[i.wear]}</span>` : ""}${i.stattrak ? `<span class="badge" style="color:#f59e4a">StatTrak™</span>` : ""}${i.souvenir ? `<span class="badge" style="color:#f5d04a">Souvenir</span>` : ""}</div>
      </div>
      <div class="card">
        ${kinds.length ? `<div class="variants">${kinds.map(k => `<a class="btn sm ${k.current ? "on" : ""}" href="${itemHref(k.name)}">${k.label} <b>${money(k.row?.best ?? k.row?.ref)}</b>${!k.current && r.best && k.row?.best ? ` <span class="muted">(${pct((k.row.best / r.best - 1) * 100, 0)})</span>` : ""}</a>`).join("")}</div>` : ""}
        <div class="info">
          ${i.typeUa ? `<div class="k">Тип</div><div class="v">${esc(i.typeUa)}${i.weapon ? ` · ${esc(i.weapon)}` : ""}</div>` : ""}
          ${i.rarityUa ? `<div class="k">Рідкість</div><div class="v"><span class="dot" style="background:${i.color}"></span> ${esc(i.rarityUa)} <span class="muted">(${esc(i.rarity)})</span></div>` : ""}
          ${i.wear ? `<div class="k">Якість</div><div class="v">${esc(i.wearUa)} <span class="muted">(${i.wear})</span></div>` : ""}
          ${floatBar}
          ${i.collection ? `<div class="k">Колекція</div><div class="v">${esc(i.collection)}</div>` : ""}
          ${my ? `<div class="k">У вас</div><div class="v">${my.qty} шт.${my.buy ? ` · купили по ${money(my.buy)}` : ""}</div>` : ""}
        </div>
        <div class="pricebox">
          <div><div class="lbl">Купити від</div><div class="big">${money(r.best)}</div><div class="where">${MARKET_TITLES[r.bestM] || ""}</div></div>
          <div><div class="lbl">Продати одразу</div><div class="mid up">${money(r.sell)}</div><div class="where">${MARKET_TITLES[r.sellM] || "немає ордерів"}</div></div>
          <div><div class="lbl">Ринкова ціна</div><div class="mid">${money(r.ref)}</div><div class="where">медіана маркетів</div></div>
          <div class="chips"><span>24 год ${chg(r.c24)}</span><span>7 днів ${chg(r.c7)}</span><span>30 днів ${chg(r.c30)}</span></div>
        </div>
        <div class="row mt">${links}</div>
      </div>
    </div>
    ${wears.length ? `<div class="card wears">${wears.map(w => `<div class="wear ${w.current ? "on" : ""} ${w.row ? "" : "na"}" data-n="${esc(w.name)}">
        <div class="w1">${WEAR_UA[w.wear]} <span class="muted">${WEAR_SHORT[w.wear]}</span></div>
        <div class="w2">${w.row ? `від <b style="color:var(--text)">${money(w.row.best ?? w.row.ref)}</b>` : "немає пропозицій"}</div></div>`).join("")}</div>` : ""}
    <div class="grid two mt">
      <div class="card" id="verdict"><h3>Чи вигідно зараз?</h3><div class="muted">Рахую…</div></div>
      <div class="card" id="sellbox"></div>
    </div>
    <div class="grid chart-card mt">
      <div class="card">
        <div class="row" style="margin-bottom:10px"><div class="seg" id="per">
          <button data-d="3">3 дні</button><button data-d="7">7 днів</button><button data-d="30">30 днів</button><button data-d="90">90 днів</button><button data-d="365">1 рік</button><button data-d="99999">Усе</button></div></div>
        <div class="legend" id="legend"></div>
        <div class="chart-box" id="chart"></div>
      </div>
      <div class="card" style="padding:16px 8px 6px"><h3 style="padding:0 12px">Ціни на всіх маркетах</h3><div id="mk"></div></div>
    </div>` + foot();

  $$(".wear[data-n]").forEach(el => el.addEventListener("click", () => { if (!el.classList.contains("na")) location.hash = itemHref(el.dataset.n); }));
  $("#b-copy").onclick = () => { navigator.clipboard?.writeText(name); toast("Назву скопійовано"); };
  $("#b-watch").onclick = () => watchDialog(name, () => route());
  $("#b-cmp").onclick = () => { compareAdd(name); location.hash = "#/compare"; };
  $("#b-my").onclick = () => myDialog(name, () => route());
  $("#b-deal").onclick = () => dealDialog(name);

  // маркети
  const rows = S.markets.map((m, idx) => ({ m, price: r.p[idx], order: S.orderMarkets.includes(m) ? r.o[S.orderMarkets.indexOf(m)] : null })).filter(x => x.price || x.order);
  const maxOrder = Math.max(...rows.map(x => x.order || 0));
  sortableTable($("#mk"), rows, [
    { key: "m", title: "Маркет", l: true, html: x => `<b>${MARKET_TITLES[x.m]}</b> <span class="muted">${MARKET_KIND[x.m] || "P2P"}</span>` },
    { key: "price", title: "Купити", sort: x => x.price, html: x => `<span class="${x.price === r.best ? "best-buy" : ""}">${money(x.price)}</span>` },
    { key: "order", title: "Продати одразу", sort: x => x.order, html: x => `<span class="${x.order && x.order === maxOrder ? "best-sell" : ""}">${money(x.order)}</span>` },
  ], { sortKey: "price", desc: false, pageSize: 20 });

  // скільки отримаю на руки
  const fees = { ...DEFAULT_FEES, ...store.get("fees", {}) };
  const opts = sellOptions(rows.map(x => ({ market: x.m, price: x.price, buy_order: x.order })), fees, MARKET_TITLES).slice(0, 5);
  $("#sellbox").innerHTML = `<h3>Скільки отримаю на руки <small>після комісії маркету</small></h3>
    <table class="t"><thead><tr><th class="l">Маркет</th><th>Виставити → на руки</th><th>Одразу → на руки</th></tr></thead><tbody>
    ${opts.map(o => `<tr><td class="l">${esc(o.title)} <span class="muted">−${(o.fee * 100).toFixed(1).replace(".0", "")}%</span></td>
      <td>${money(o.list)} → <b class="up">${money(o.listNet)}</b></td><td>${o.instant ? `${money(o.instant)} → <b class="up">${money(o.instantNet)}</b>` : "—"}</td></tr>`).join("")}
    </tbody></table><div class="hint mt">Комісії приблизні — змінюються в «Калькуляторах».</div>`;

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
  $("#verdict").innerHTML = `<h3>Чи вигідно зараз?</h3><div class="verdict ${v.tone || ""}">${v.label}</div><div class="muted">${esc(v.text)} ${v.tone ? `Дані: ${src}.` : ""}</div>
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
  modal(`<h3>Мої скіни: ${esc(name || "новий предмет")}</h3>
    <div class="form">
      ${name ? "" : `<span class="muted">Предмет</span><input class="input" id="m-name" placeholder="Почніть вводити назву…">`}
      <span class="muted">Кількість</span><input class="input" id="m-q" type="number" min="1" step="1" value="${cur?.qty ?? 1}">
      <span class="muted">Ціна купівлі за 1 шт., $</span><input class="input" id="m-b" type="number" min="0" step="0.01" value="${cur?.buy ?? ""}" placeholder="необов'язково">
    </div>
    <div class="row"><button class="btn primary" id="m-ok">Зберегти</button>${cur ? `<button class="btn" id="m-del">Прибрати</button>` : ""}<button class="btn ghost" data-close>Скасувати</button></div>`,
  (bg, close) => {
    let chosen = name;
    if (!name) autocomplete($("#m-name", bg), n => (chosen = n));
    $("#m-ok", bg).onclick = () => {
      if (!chosen || !S.byName.has(chosen)) { toast("Виберіть предмет зі списку"); return; }
      const qty = Math.max(1, parseInt($("#m-q", bg).value) || 1), buy = parseFloat($("#m-b", bg).value);
      const next = store.get("my", []).filter(x => x.name !== chosen);
      next.push({ name: chosen, qty, buy: isNaN(buy) ? null : buy, added: Date.now() / 1000, source: cur?.source || "manual" });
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

async function pageMy() {
  const list = store.get("my", []);
  app.innerHTML = head("Мої скіни", "Зберігаються лише у вашому браузері",
    `<label class="row" style="gap:8px;flex-wrap:nowrap"><span class="muted">Рахувати за</span><select class="input" id="my-src">${valueSources().map(([k, t]) => `<option value="${k}">${t}</option>`).join("")}</select></label>
     ${store.get("steam_login", null) ? `<button class="btn steam" id="b-steam">${STEAM_SVG}<span>Оновити інвентар</span></button>` : ""}<button class="btn" id="b-add">+ Додати вручну</button>
     <button class="btn ghost" id="b-exp">Резервна копія</button>`) +
    `<div class="grid kpis" id="kpis"></div>
     <div class="grid chart-card"><div class="card"><h3>Вартість портфеля <small>історія за ринковою ціною</small></h3><div class="chart-box" id="pchart" style="height:260px"></div></div>
     <div class="card" id="sellpanel"></div></div>
     <div class="card mt" style="padding:6px 6px 0" id="tbl"></div>` + foot();
  $("#b-add").onclick = () => myDialog(null, route);
  $("#b-steam")?.addEventListener("click", steamImport);
  const src = store.get("my_src", "ref");
  $("#my-src").value = src;
  $("#my-src").onchange = () => { store.set("my_src", $("#my-src").value); route(); };
  const val = r => valueOf(r, src);
  $("#b-exp").onclick = backupDialog;
  if (!list.length) {
    $("#kpis").innerHTML = "";
    $("#tbl").innerHTML = `<div class="empty"><b>Тут поки порожньо</b>Додайте скіни вручну або імпортуйте інвентар зі Steam — вартість і прибуток порахуються автоматично.</div>`;
    $("#pchart").innerHTML = `<div class="empty">Графік з'явиться, коли додасте скіни.</div>`;
    $("#sellpanel").innerHTML = `<h3>Де продати дорожче</h3><div class="muted">Додайте скіни.</div>`;
    return;
  }
  const items = list.map(x => ({ ...x, r: S.byName.get(x.name) })).filter(x => x.r);
  const sum = f => items.reduce((s, x) => s + (f(x) || 0) * x.qty, 0);
  const total = sum(x => val(x.r));
  const prev24 = sum(x => (x.r.c24 != null ? (val(x.r) ?? 0) / (1 + x.r.c24 / 100) : val(x.r)));
  const sellAll = sum(x => x.r.sell);
  const withBuy = items.filter(x => x.buy != null);
  const invested = withBuy.reduce((s, x) => s + x.buy * x.qty, 0);
  const nowBought = withBuy.reduce((s, x) => s + (val(x.r) ?? 0) * x.qty, 0);
  const kpi = (cap, val, note, c = "") => `<div class="card kpi"><div class="cap">${cap}</div><div class="val ${c}">${val}</div><div class="note">${note}</div></div>`;
  $("#kpis").innerHTML =
    kpi("Вартість", money(total), `${items.reduce((s, x) => s + x.qty, 0)} предметів`) +
    kpi("За день", (total - prev24 >= 0 ? "+" : "") + money(total - prev24), pct(prev24 ? (total / prev24 - 1) * 100 : null), cls(total - prev24)) +
    kpi("Продати все одразу", money(sellAll), "найвищі ордери на купівлю, без комісій") +
    kpi("Прибуток від покупки", withBuy.length ? (nowBought - invested >= 0 ? "+" : "") + money(nowBought - invested) : "—",
      withBuy.length ? `${pct(invested ? (nowBought / invested - 1) * 100 : null)} від вкладених ${money(invested)}` : "вкажіть ціну купівлі", cls(nowBought - invested));
  const top = [...items].sort((a, b) => (b.r.ref || 0) - (a.r.ref || 0))[0];
  const offers = S.orderMarkets.map((m, i) => [m, top.r.o[i]]).filter(([, v]) => v).sort((a, b) => b[1] - a[1]);
  const maxO = offers[0]?.[1] || 1;
  $("#sellpanel").innerHTML = `<h3>Де продати дорожче</h3><div class="name" style="margin-bottom:14px">${photo(top.name)}<div class="muted">${esc(top.name)}</div></div>
    <div class="bars">${offers.map(([m, v], i) => `<div class="b"><span>${MARKET_TITLES[m]}</span><div class="track"><div class="fill" style="width:${v / maxO * 100}%;${i ? "opacity:.45" : ""}"></div></div><span class="${i ? "" : "up"}">${money(v)}</span></div>`).join("") || `<div class="muted">Ордерів немає</div>`}</div>
    <div class="hint mt">Купити найдешевше: <b>${money(top.r.best)}</b> на ${MARKET_TITLES[top.r.bestM] || "—"}</div>`;
  sortableTable($("#tbl"), items, [
    { key: "name", title: "Скін", l: true, sort: x => x.name, html: x => nameCell(x.name) },
    { key: "qty", title: "К-сть", sort: x => x.qty, html: x => x.qty },
    { key: "buy", title: "Купівля ✎", sort: x => x.buy, html: x => (x.buy != null ? money(x.buy) : `<span class="muted">—</span>`) },
    { key: "price", title: "Ціна", sort: x => val(x.r), html: x => `<b>${money(val(x.r))}</b>` },
    { key: "c24", title: "24 год", sort: x => x.r.c24, html: x => chg(x.r.c24) },
    { key: "c7", title: "7 днів", sort: x => x.r.c7, html: x => chg(x.r.c7) },
    { key: "spark", title: "Тренд", html: x => spark(x.r.sp) },
    { key: "sell", title: "Продати одразу", sort: x => x.r.sell, html: x => priceCell(x.r.sell, x.r.sellM) },
    { key: "value", title: "Вартість", sort: x => (val(x.r) || 0) * x.qty, html: x => `<b>${money((val(x.r) || 0) * x.qty)}</b>` },
    { key: "pnl", title: "Прибуток", sort: x => (x.buy != null ? ((val(x.r) || 0) - x.buy) * x.qty : null),
      html: x => (x.buy != null ? `<span class="${cls((val(x.r) || 0) - x.buy)}">${money(((val(x.r) || 0) - x.buy) * x.qty)}</span>` : `<span class="muted">—</span>`) },
    { key: "x", title: "", html: () => `<span class="x" data-act="edit" title="Змінити">✎</span>` },
  ], { sortKey: "value", pageSize: 200, onRow: (x, e) => (e.target.closest("[data-act=edit]") || e.target.closest("td:nth-child(3)") ? myDialog(x.name, route) : (location.hash = itemHref(x.name))) });
  $$("#tbl [data-act=edit]").forEach(el => el.addEventListener("click", e => { const tr = e.target.closest("tr"); myDialog(items[+tr.dataset.i].name, route); }));

  // графік портфеля з історії кожного предмета
  try {
    const shards = [...new Set(items.map(x => shardOf(x.name)))];
    await Promise.all(shards.map(loadShard));
    const hs = await Promise.all(items.map(x => history(x.name)));
    const byT = new Map();
    hs.forEach((h, k) => {
      for (const [t, v] of seriesPoints(h, "ref", 99999)) byT.set(t, (byT.get(t) || 0) + v * items[k].qty);
    });
    const pts = [...byT.entries()].sort((a, b) => a[0] - b[0]);
    if (document.body.contains($("#pchart"))) lineChart($("#pchart"), [{ label: "Портфель", color: accent(), fill: true, points: pts }]);
  } catch { $("#pchart").innerHTML = `<div class="empty">Не вдалося завантажити історію.</div>`; }
}

function mergeInventory(counts) {
  const my = store.get("my", []);
  let added = 0;
  const names = new Set(Object.keys(counts));
  for (const [n, q] of Object.entries(counts)) {
    const ex = my.find(x => x.name === n);
    if (ex) { if (ex.source === "steam") ex.qty = q; }
    else { my.push({ name: n, qty: q, buy: null, added: Date.now() / 1000, source: "steam" }); added++; }
  }
  // предмети зі Steam, яких більше немає в інвентарі (продані) — прибираємо
  const kept = my.filter(x => x.source !== "steam" || names.has(x.name));
  store.set("my", kept);
  return { total: names.size, added, removed: my.length - kept.length };
}

async function steamImport() {
  const id = store.get("steam_login", null);
  if (SERVER && id) {
    toast("Завантажую інвентар зі Steam…");
    try {
      const r = await fetch(`/api/inventory/${id}`);
      const d = await r.json();
      if (d.items) {
        const res = mergeInventory(d.items);
        toast(`Інвентар ${d.stale ? "(збережена копія) " : ""}оновлено: ${res.total} предметів${res.added ? `, нових ${res.added}` : ""}`);
        if (location.hash.startsWith("#/my")) route(); else location.hash = "#/my";
        return;
      }
      steamProblem(d.error === "private" ? "private" : "busy");
    } catch { steamProblem("busy"); }
    return;
  }
  steamImportManual();
}

function steamProblem(kind) {
  modal(kind === "private"
    ? `<h3>Інвентар прихований</h3><p class="muted">Steam не показує ваш інвентар, бо він приватний. Відкрийте <b>Steam → Профіль → Редагувати профіль → Приватність</b> і встановіть «Інвентар: Публічний». Потім натисніть «Спробувати ще раз».</p>
       <div class="row"><button class="btn primary" id="p-retry">Спробувати ще раз</button><a class="btn" target="_blank" rel="noopener" href="https://steamcommunity.com/my/edit/settings">Відкрити налаштування Steam ↗</a><button class="btn ghost" data-close>Закрити</button></div>`
    : `<h3>Steam зараз перевантажений</h3><p class="muted">Steam тимчасово не віддав інвентар. Так буває кілька хвилин — спробуйте ще раз трохи пізніше.</p>
       <div class="row"><button class="btn primary" id="p-retry">Спробувати ще раз</button><button class="btn ghost" data-close>Закрити</button></div>
       <p class="hint mt"><a id="p-manual" style="cursor:pointer;text-decoration:underline">Інший спосіб імпорту</a></p>`,
  (bg, close) => {
    $("#p-retry", bg).onclick = () => { close(); steamImport(); };
    $("#p-manual", bg)?.addEventListener("click", () => { close(); steamImportManual(); });
  });
}

function steamImportManual() {
  modal(`<h3>Імпорт інвентаря зі Steam</h3>
    <p class="muted">Запасний спосіб, якщо Steam не віддав інвентар автоматично. Жодних паролів і ключів — лише публічний інвентар.</p>
    <div class="form"><span class="muted">1. Трейд-посилання або SteamID64</span><input class="input" id="s-id" placeholder="https://steamcommunity.com/tradeoffer/new/?partner=…"></div>
    <div class="row"><a class="btn" id="s-open" target="_blank" rel="noopener">Відкрити мій інвентар ↗</a></div>
    <p class="muted mt">2. На сторінці, що відкриється, натисніть <b>Ctrl+A</b>, потім <b>Ctrl+C</b> і вставте сюди (<b>Ctrl+V</b>):</p>
    <textarea class="input" id="s-json" placeholder='{"assets":[...],"descriptions":[...]}'></textarea>
    <div class="row mt"><button class="btn primary" id="s-ok">Імпортувати</button><button class="btn ghost" data-close>Скасувати</button></div>
    <p class="hint">Предмети з торговим блоком Steam показує лише власнику — їх додайте вручну.</p>`,
  (bg, close) => {
    const saved = store.get("steam_id", "");
    $("#s-id", bg).value = saved;
    const upd = () => {
      const id = steamId($("#s-id", bg).value);
      const a = $("#s-open", bg);
      if (id) { a.href = `https://steamcommunity.com/inventory/${id}/730/2?l=english&count=2000`; a.classList.remove("ghost"); store.set("steam_id", $("#s-id", bg).value); }
      else a.removeAttribute("href");
    };
    $("#s-id", bg).oninput = upd; upd();
    $("#s-open", bg).onclick = e => { if (!$("#s-open", bg).href) { e.preventDefault(); toast("Спершу вставте трейд-посилання або SteamID64"); } };
    $("#s-ok", bg).onclick = () => {
      let data;
      try { data = JSON.parse($("#s-json", bg).value); } catch { toast("Це не схоже на текст інвентаря — скопіюйте всю сторінку"); return; }
      if (!data || !data.descriptions) { toast(data && data.success === false ? "Інвентар приватний — відкрийте його в налаштуваннях Steam" : "Інвентар порожній"); return; }
      const desc = new Map(data.descriptions.map(d => [`${d.classid}_${d.instanceid}`, d]));
      const counts = {};
      for (const a of data.assets || []) {
        const d = desc.get(`${a.classid}_${a.instanceid}`);
        if (!d || !d.marketable) continue;
        counts[d.market_hash_name] = (counts[d.market_hash_name] || 0) + Number(a.amount || 1);
      }
      const res = mergeInventory(counts); const added = res.added;
      close(); toast(`Імпортовано: ${Object.keys(counts).length} предметів (нових ${added})`); route();
    };
  });
}

function steamId(text) {
  text = (text || "").trim();
  const p = text.match(/partner=(\d+)/);
  if (p) return (BigInt(p[1]) + 76561197960265728n).toString();
  const pr = text.match(/profiles\/(\d{17})/) || text.match(/^(\d{17})$/);
  return pr ? pr[1] : null;
}

function backupDialog() {
  const keys = ["my", "watch", "deals", "compare", "fees"];
  const dump = JSON.stringify(Object.fromEntries(keys.map(k => [k, store.get(k, null)])), null, 1);
  modal(`<h3>Резервна копія</h3><p class="muted">Скопіюйте текст, щоб перенести свої скіни, бажане й угоди в інший браузер, або вставте сюди збережену копію.</p>
    <textarea class="input" id="bk">${esc(dump)}</textarea>
    <div class="row mt"><button class="btn" id="bk-copy">Копіювати</button><button class="btn primary" id="bk-load">Відновити з тексту</button><button class="btn ghost" data-close>Закрити</button></div>`,
  (bg, close) => {
    $("#bk-copy", bg).onclick = () => { navigator.clipboard?.writeText($("#bk", bg).value); toast("Скопійовано"); };
    $("#bk-load", bg).onclick = () => {
      try { const d = JSON.parse($("#bk", bg).value); for (const k of keys) if (d[k] != null) store.set(k, d[k]); close(); toast("Відновлено"); route(); }
      catch { toast("Текст копії пошкоджений"); }
    };
  });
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
     <div class="card mt" style="padding:6px 6px 0" id="tbl"></div>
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

function pageCases(sub) {
  const view = sub || "cases";
  app.innerHTML = head("Кейси й наліпки", "Що випадає з кейсів і скільки це коштує",
    `<div class="seg"><a class="${view === "stickers" ? "" : "on"}" href="#/cases"><button class="${view === "stickers" ? "" : "on"}">Кейси</button></a><a href="#/cases/stickers"><button class="${view === "stickers" ? "on" : ""}">Наліпки</button></a></div>`) +
    `<div id="body"></div>` + foot();
  const body = $("#body");
  if (view === "stickers") {
    body.innerHTML = `<div class="card"><input class="input search" id="q" placeholder="Пошук наліпки: Katowice 2014, Holo, Crown…"></div><div class="card mt" style="padding:6px 6px 0" id="tbl"></div>`;
    const all = S.rows.filter(r => r.n.startsWith("Sticker |") && (r.best ?? r.ref));
    const t = sortableTable($("#tbl"), all, [
      { key: "name", title: "Наліпка", l: true, sort: r => r.n, html: r => nameCell(r.n) },
      { key: "best", title: "Купити від", sort: r => r.best, html: r => priceCell(r.best, r.bestM) },
      { key: "c7", title: "7 днів", sort: r => r.c7, html: r => chg(r.c7) },
      { key: "c30", title: "30 днів", sort: r => r.c30, html: r => chg(r.c30) },
      { key: "spark", title: "Тренд", html: r => spark(r.sp) },
    ], { sortKey: "best", rowHref: r => itemHref(r.n) });
    $("#q").oninput = () => { const w = $("#q").value.toLowerCase().split(/\s+/).filter(Boolean); t.setRows(all.filter(r => w.every(x => r.low.includes(x)))); };
    return;
  }
  const cases = Object.entries(S.crates).map(([n, [items, rare]]) => ({ n, items, rare, r: S.byName.get(n) }))
    .filter(c => c.r).sort((a, b) => (b.n.endsWith(" Case") - a.n.endsWith(" Case")) || (b.r.best || 0) - (a.r.best || 0));
  const open = decodeURIComponent((location.hash.split("?c=")[1] || ""));
  const sel = cases.find(c => c.n === open) || null;
  if (!sel) {
    body.innerHTML = `<div class="tiles">${cases.map(c => `<a class="card tile" href="#/cases?c=${encodeURIComponent(c.n)}">${photo(c.n)}<div class="tw">${c.items.length} скінів${c.rare.length ? " + рідкісні" : ""}</div><div class="tn">${esc(c.n)}</div><div class="tp">${money(c.r.best ?? c.r.ref)} <span style="font-size:12.5px">${chg(c.r.c7)}</span></div></a>`).join("")}</div>`;
    return;
  }
  const minPrice = base => {
    let best = null;
    for (const pre of ["", "StatTrak™ "]) for (const w of WEARS) { const r = S.byName.get(`${pre}${base} (${w})`); if (r?.best && !pre && (best == null || r.best < best)) best = r.best; }
    const plain = S.byName.get(base); if (plain?.best && (best == null || plain.best < best)) best = plain.best;
    return best;
  };
  const tableR = S.tables.rarities || [];
  const groups = {};
  for (const [base, ri] of sel.items) (groups[ri] ||= []).push(base);
  const order = Object.keys(groups).sort((a, b) => a - b);
  const contents = sel.items.reduce((s, [b]) => s, 0);
  body.innerHTML = `<div class="row" style="margin-bottom:16px"><a class="btn" href="#/cases">← Усі кейси</a><a class="btn" href="${itemHref(sel.n)}">Графік ціни кейса</a></div>
    <div class="card" style="display:flex;gap:20px;align-items:center;flex-wrap:wrap"><div style="width:200px">${photo(sel.n, { size: "256fx192f", big: true })}</div>
      <div><h2 style="margin:0 0 6px">${esc(sel.n)}</h2><div class="pricebox" style="margin:0"><div><div class="lbl">Купити від</div><div class="big">${money(sel.r.best)}</div><div class="where">${MARKET_TITLES[sel.r.bestM] || ""}</div></div>
      <div><div class="lbl">7 днів</div><div class="mid">${chg(sel.r.c7)}</div></div><div><div class="lbl">30 днів</div><div class="mid">${chg(sel.r.c30)}</div></div></div></div></div>
    ${order.map(ri => {
      const [rn, color] = (tableR[ri] || "|#888").split("|");
      return `<h3 class="mt" style="display:flex;gap:8px;align-items:center"><span class="dot" style="background:${color}"></span>${esc(RARITY_UA[rn] || rn)} <small class="muted">${groups[ri].length}</small></h3>
        <div class="tiles">${groups[ri].map(base => { const p = minPrice(base); const href = itemHref(WEARS.map(w => `${base} (${w})`).find(n => S.byName.has(n)) || base);
          return `<a class="card tile" href="${href}">${photo(WEARS.map(w => `${base} (${w})`).find(n => S.images[n]) || base, { color })}<div class="tn" style="margin-top:8px">${esc(base)}</div><div class="tp">${p ? "від " + money(p) : "—"}</div><div class="bar" style="background:${color}"></div></a>`; }).join("")}</div>`;
    }).join("")}
    ${sel.rare.length ? `<h3 class="mt">★ Рідкісні предмети <small class="muted">${sel.rare.length}</small></h3><div class="tiles">${sel.rare.slice(0, 60).map(([base]) => { const p = minPrice(base);
      return `<a class="card tile" href="${itemHref(WEARS.map(w => `${base} (${w})`).find(n => S.byName.has(n)) || base)}">${photo(WEARS.map(w => `${base} (${w})`).find(n => S.images[n]) || base, { color: "#e4ae39" })}<div class="tn" style="margin-top:8px">${esc(base)}</div><div class="tp">${p ? "від " + money(p) : "—"}</div><div class="bar" style="background:#e4ae39"></div></a>`; }).join("")}</div>` : ""}`;
  void contents;
}

// ================================================================== Порівняння

function compareAdd(name) {
  const list = store.get("compare", []).filter(n => n !== name);
  list.push(name);
  store.set("compare", list.slice(-MAX_COMPARE));
}

async function pageCompare() {
  const list = store.get("compare", []).filter(n => S.byName.has(n));
  app.innerHTML = head("Порівняння", `До ${MAX_COMPARE} скінів поруч`) +
    `<div class="card"><input class="input search" id="c-add" placeholder="Додати скін до порівняння…"></div>
     <div class="grid mt" id="cards" style="grid-template-columns:repeat(${Math.max(list.length, 1)},1fr)"></div>
     <div class="card mt"><div class="row" style="margin-bottom:10px"><h3 style="margin:0">Зміна ціни, %</h3><div class="grow"></div>
       <div class="seg" id="per"><button data-d="3">3 дні</button><button data-d="30">30 днів</button><button data-d="90">90 днів</button><button data-d="99999">Усе</button></div></div>
       <div class="chart-box" id="chart"></div></div>` + foot();
  autocomplete($("#c-add"), n => { compareAdd(n); route(); });
  if (!list.length) { $("#cards").innerHTML = `<div class="card empty"><b>Нічого порівнювати</b>Додайте 2–3 скіни через пошук або кнопку «⇄ Порівняти» на сторінці скіна.</div>`; $("#chart").innerHTML = ""; return; }
  const colors = [accent(), "#3ddc97", "#6ea8ff"];
  $("#cards").innerHTML = list.map((n, k) => {
    const r = S.byName.get(n), i = info(n);
    return `<div class="card" style="border-top:3px solid ${colors[k]}"><div class="row"><div class="grow"></div><span class="x" data-del="${esc(n)}" style="cursor:pointer;color:var(--muted)">✕</span></div>
      <a href="${itemHref(n)}" style="display:block;max-width:300px;margin:0 auto">${photo(n, { size: "256fx192f", big: true })}</a>
      <h3 class="mt">${esc(n)}</h3>
      <div class="info"><div class="k">Купити від</div><div class="v"><b>${money(r.best)}</b> <span class="muted">${MARKET_TITLES[r.bestM] || ""}</span></div>
      <div class="k">Продати одразу</div><div class="v">${money(r.sell)}</div>
      <div class="k">24 год / 7 днів</div><div class="v">${chg(r.c24)} / ${chg(r.c7)}</div>
      <div class="k">30 днів</div><div class="v">${chg(r.c30)}</div>
      <div class="k">Рідкість</div><div class="v">${esc(i.rarityUa || "—")}</div>
      <div class="k">Різниця купівлі й продажу</div><div class="v">${r.best && r.sell ? pct((r.best / r.sell - 1) * 100) : "—"}</div></div></div>`;
  }).join("");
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
  const view = sub || "sell";
  app.innerHTML = head("Калькулятори", "", `<div class="seg"><a href="#/tools/sell"><button class="${view === "sell" ? "on" : ""}">Продаж після комісій</button></a><a href="#/tools/tradeup"><button class="${view === "tradeup" ? "on" : ""}">Трейд-ап</button></a></div>`) + `<div id="body"></div>` + foot();
  if (view === "tradeup") return tradeupTool($("#body"));
  const fees = { ...DEFAULT_FEES, ...store.get("fees", {}) };
  $("#body").innerHTML = `<div class="grid two"><div class="card"><h3>Скільки отримаю на руки</h3>
      <div class="row"><input class="input search" id="s-item" placeholder="Виберіть скін (підставить ціни маркетів)…"></div>
      <div class="row mt"><span class="muted">або своя ціна, $</span><input class="input" id="s-price" type="number" min="0" step="0.01" style="width:140px"></div>
      <div id="s-out" class="mt"></div></div>
    <div class="card"><h3>Комісії маркетів <small>для продавця, можна змінити</small></h3>
      <table class="t"><tbody>${Object.keys(DEFAULT_FEES).map(m => `<tr><td class="l">${MARKET_TITLES[m]}</td><td><input class="input" data-fee="${m}" type="number" min="0" max="50" step="0.5" style="width:90px;text-align:right" value="${(fees[m] * 100).toFixed(1)}"> %</td></tr>`).join("")}</tbody></table>
      <div class="row mt"><button class="btn ghost" id="f-reset">Скинути до стандартних</button></div></div></div>`;
  let item = null;
  const calc = () => {
    const own = parseFloat($("#s-price").value);
    let rows;
    if (!isNaN(own)) rows = Object.keys(DEFAULT_FEES).map(m => ({ market: m, price: own + .01, buy_order: null }));
    else if (item) { const r = S.byName.get(item); rows = S.markets.map((m, i) => ({ market: m, price: r.p[i], buy_order: S.orderMarkets.includes(m) ? r.o[S.orderMarkets.indexOf(m)] : null })).filter(x => x.price || x.buy_order); }
    else { $("#s-out").innerHTML = `<div class="muted">Виберіть скін або введіть ціну.</div>`; return; }
    const opts = sellOptions(rows, fees, MARKET_TITLES);
    $("#s-out").innerHTML = `<table class="t"><thead><tr><th class="l">Маркет</th><th>Комісія</th><th>Виставити → на руки</th><th>Одразу в ордер → на руки</th></tr></thead><tbody>
      ${opts.map((o, k) => `<tr><td class="l">${k === 0 ? "🏆 " : ""}${o.title}</td><td class="muted">${(o.fee * 100).toFixed(1)}%</td><td>${money(o.list)} → <b class="up">${money(o.listNet)}</b></td><td>${o.instant ? `${money(o.instant)} → <b class="up">${money(o.instantNet)}</b>` : "—"}</td></tr>`).join("")}</tbody></table>`;
  };
  autocomplete($("#s-item"), n => { item = n; $("#s-price").value = ""; calc(); });
  $("#s-price").oninput = calc;
  $$("[data-fee]").forEach(inp => (inp.oninput = () => { fees[inp.dataset.fee] = (parseFloat(inp.value) || 0) / 100; store.set("fees", Object.fromEntries(Object.entries(fees).filter(([k, v]) => v !== DEFAULT_FEES[k]))); calc(); }));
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
  const slots = store.get("tradeup", []);
  body.innerHTML = `<div class="grid two"><div class="card"><h3>10 скінів у контракт <small>однієї рідкості</small></h3>
      <div class="row"><input class="input search" id="t-add" placeholder="Додати скін (з якістю)…"></div>
      <table class="t mt"><thead><tr><th class="l">Скін</th><th>Float</th><th>Ціна</th><th></th></tr></thead><tbody id="t-rows"></tbody></table>
      <div class="row mt"><button class="btn ghost" id="t-clear">Очистити</button></div></div>
    <div class="card" id="t-out"></div></div>`;
  autocomplete($("#t-add"), n => {
    if (slots.length >= 10) { toast("Уже 10 скінів"); return; }
    const i = info(n), [a, b] = WEAR_FLOATS[i.wear] || [i.minF ?? 0, i.maxF ?? 1];
    const lo = Math.max(a, i.minF ?? 0), hi = Math.min(b, i.maxF ?? 1);
    slots.push({ name: n, float: +((lo + hi) / 2).toFixed(4) }); save(); $("#t-add").value = "";
  });
  const save = () => { store.set("tradeup", slots); render(); };
  $("#t-clear").onclick = () => { slots.length = 0; save(); };
  function render() {
    $("#t-rows").innerHTML = slots.map((s, k) => `<tr><td class="l">${nameCell(s.name)}</td><td><input class="input" data-f="${k}" type="number" min="0" max="1" step="0.001" style="width:96px;text-align:right" value="${s.float}"></td>
      <td>${money(S.byName.get(s.name)?.best)}</td><td><span class="x" data-dup="${k}" title="×10">×10</span> &nbsp; <span class="x" data-rm="${k}">✕</span></td></tr>`).join("") ||
      `<tr><td colspan="4" class="l muted">Додайте скіни через пошук.</td></tr>`;
    $$("[data-f]").forEach(inp => (inp.onchange = () => { slots[+inp.dataset.f].float = parseFloat(inp.value) || 0; save(); }));
    $$("[data-rm]").forEach(el => (el.onclick = () => { slots.splice(+el.dataset.rm, 1); save(); }));
    $$("[data-dup]").forEach(el => (el.onclick = () => { const s = slots[+el.dataset.dup]; while (slots.length < 10) slots.push({ ...s }); save(); }));
    capAll(body);
    const pool = tradeupPool();
    const inputs = slots.map(s => { const i = info(s.name); return { base: i.base, collection: i.collection, rarity: i.rarity, float: s.float, minF: i.minF, maxF: i.maxF, price: S.byName.get(s.name)?.best, stattrak: i.stattrak }; });
    const outcomesBy = {};
    for (const inp of inputs) {
      const nr = nextRarity(inp.rarity);
      if (nr && pool[inp.collection]?.[nr]) outcomesBy[inp.collection] = [...pool[inp.collection][nr].values()];
    }
    const res = tradeup(inputs, outcomesBy, n => S.byName.get(n)?.best ?? null);
    $("#t-out").innerHTML = `<h3>Результат</h3>${res.errors.map(e => `<div class="down">${esc(e)}</div>`).join("")}
      <div class="grid kpis mt" style="grid-template-columns:repeat(3,1fr)">
        <div><div class="cap muted">Вартість входу</div><div class="val" style="font-size:21px;font-weight:650">${money(res.cost)}</div></div>
        <div><div class="cap muted">Очікуваний результат</div><div class="val" style="font-size:21px;font-weight:650">${money(res.expected)}</div></div>
        <div><div class="cap muted">Шанс на прибуток</div><div class="val ${cls(res.profit)}" style="font-size:21px;font-weight:650">${(res.chanceProfit * 100 || 0).toFixed(0)}%</div></div></div>
      <div class="muted">Середній прибуток: <b class="${cls(res.profit)}">${money(res.profit)}</b></div>
      <table class="t mt"><thead><tr><th class="l">Можна отримати</th><th>Float</th><th>Шанс</th><th>Ціна</th></tr></thead><tbody>
      ${res.outcomes.map(o => `<tr class="click" onclick="location.hash='${itemHref(o.name).replace(/'/g, "%27")}'"><td class="l">${nameCell(o.name)}</td><td>${o.float.toFixed(4)}</td><td>${(o.chance * 100).toFixed(1)}%</td><td class="${(o.price || 0) > res.cost ? "up" : ""}">${money(o.price)}</td></tr>`).join("")}</tbody></table>
      <div class="hint mt">Правило з жовтня 2023: float результату залежить від середнього «відносного» float входів. Ціни — найдешевша пропозиція.</div>`;
    capAll(body);
  }
  render();
}

// ================================================================== Угоди

function pageDeals() {
  const deals = store.get("deals", []);
  app.innerHTML = head("Угоди", "Покупки й продажі та прибуток по місяцях (метод FIFO)", `<button class="btn primary" id="b-add">+ Нова угода</button>`) +
    `<div class="grid kpis" id="kpis"></div><div class="grid chart-card"><div class="card" style="padding:6px 6px 0" id="tbl"></div><div class="card" id="months"></div></div>` + foot();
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
