// Спільні елементи інтерфейсу: фото, міні-графіки, великий графік, пошук, діалоги, сніг.
import { S, info, imageUrl, money, pct, cls, WEAR_SHORT } from "./data.js";

export const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
export const itemHref = n => "#/item/" + encodeURIComponent(n);

export function toast(text) {
  const t = $("#toast"); t.textContent = text; t.classList.add("show");
  clearTimeout(toast.timer); toast.timer = setTimeout(() => t.classList.remove("show"), 2200);
}

// ---------------------------------------------------------------- фото й назва

export function photo(name, { size = "256fx192f", big = false, color } = {}) {
  const url = imageUrl(name, size);
  const glow = color || info(name).color;
  const style = glow ? ` style="--glow:${glow}59;--glow-solid:${glow}"` : "";
  const img = url ? `<img loading="lazy" decoding="async" alt="" src="${esc(url)}">` : "";
  return `<div class="ph${big ? " big" : ""}"${style}>${img}</div>`;
}
// Якщо фото потрібного розміру немає — пробуємо оригінал (без вбудованих обробників, щоб працював захист CSP).
document.addEventListener("error", e => {
  const img = e.target;
  if (!(img instanceof HTMLImageElement) || img.dataset.retry) return;
  img.dataset.retry = "1";
  const next = img.src.replace(/\/[0-9]+fx[0-9]+f$/, "");
  if (next !== img.src) img.src = next; else img.remove();
}, true);

export function nameCell(name, withPhoto = true) {
  const i = info(name);
  const parts = [];
  if (i.wearUa) parts.push(esc(i.wearUa));
  if (i.rarityUa && !["Base Grade", "Default"].includes(i.rarity)) parts.push(esc(i.rarityUa));
  else if (i.typeUa) parts.push(esc(i.typeUa));
  const dot = i.color ? `<span class="dot" style="background:${i.color}"></span>` : "";
  const title = i.wear ? name.slice(0, -(i.wear.length + 3)) : name;
  return `<div class="name">${withPhoto ? photo(name) : ""}<div><div class="nm">${esc(title)}</div><div class="sub2">${dot}${parts.join(" · ")}</div></div></div>`;
}

export const chg = v => `<span class="chg ${cls(v)}">${pct(v)}</span>`;

// ---------------------------------------------------------------- міні-графік

export function spark(values, w = 112, h = 32) {
  const vals = (values || []).filter(v => v != null);
  if (vals.length < 3) return `<svg class="spark" width="${w}" height="${h}"></svg>`;
  const lo = Math.min(...vals), hi = Math.max(...vals), span = hi - lo || 1;
  const pts = vals.map((v, i) => [i / (vals.length - 1) * (w - 2) + 1, h - 3 - (v - lo) / span * (h - 6)]);
  const up = vals[vals.length - 1] >= vals[0];
  const c = up ? "#3ddc97" : "#ff6b6b";
  const d = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join("");
  const id = "g" + Math.random().toString(36).slice(2, 8);
  return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${c}" stop-opacity=".32"/><stop offset="1" stop-color="${c}" stop-opacity="0"/></linearGradient></defs><path d="${d}L${w - 1} ${h}L1 ${h}Z" fill="url(#${id})"/><path d="${d}" fill="none" stroke="${c}" stroke-width="1.6" stroke-linejoin="round"/></svg>`;
}

// ---------------------------------------------------------------- великий графік (canvas)

/** series: [{label, color, points:[[ms, ціна]], fill?:bool}] */
export function lineChart(box, series, { percent = false } = {}) {
  box.innerHTML = `<canvas></canvas><div class="tip"></div>`;
  const canvas = $("canvas", box), tip = $(".tip", box);
  const active = series.filter(s => s.points.length);
  if (!active.length) { box.innerHTML = `<div class="empty"><b>Історії ще мало</b>Збирач записує ціни щогодини — графік наповнюватиметься сам.</div>`; return; }
  let hover = null;
  const draw = () => {
    const dpr = devicePixelRatio || 1, W = box.clientWidth, H = box.clientHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    const g = canvas.getContext("2d"); g.scale(dpr, dpr);
    const pad = { l: 58, r: 16, t: 12, b: 28 };
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    for (const s of active) for (const [x, y] of s.points) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
    if (x1 === x0) x1 = x0 + 3600e3;
    const ypad = (y1 - y0) * .12 || Math.abs(y1) * .05 || 1; y0 -= ypad; y1 += ypad;
    const X = x => pad.l + (x - x0) / (x1 - x0) * (W - pad.l - pad.r);
    const Y = y => pad.t + (1 - (y - y0) / (y1 - y0)) * (H - pad.t - pad.b);
    g.font = "12px " + getComputedStyle(document.body).fontFamily;
    g.fillStyle = "#8d91ab"; g.strokeStyle = "rgba(255,255,255,.06)"; g.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      const v = y0 + (y1 - y0) * i / 4, y = Y(v);
      g.beginPath(); g.moveTo(pad.l, y); g.lineTo(W - pad.r, y); g.stroke();
      g.textAlign = "right"; g.fillText(percent ? pct(v) : money(v), pad.l - 8, y + 4);
    }
    const spanDays = (x1 - x0) / 86400e3;
    g.textAlign = "center";
    const nx = W < 520 ? 2 : W < 820 ? 3 : 5;                 // на вузькому екрані менше підписів, щоб не налазили
    for (let i = 0; i <= nx; i++) {
      const t = x0 + (x1 - x0) * i / nx, d = new Date(t);
      const lbl = spanDays <= 3 ? d.toLocaleString("uk-UA", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })
        : d.toLocaleDateString("uk-UA", { day: "2-digit", month: "short", ...(spanDays > 300 ? { year: "2-digit" } : {}) });
      g.textAlign = i === 0 ? "left" : i === nx ? "right" : "center";
      g.fillText(lbl, i === 0 ? pad.l : i === nx ? W - pad.r : X(t), H - 8);
    }
    for (const s of active) {
      const pts = s.points.map(([x, y]) => [X(x), Y(y)]);
      if (s.fill) {
        const grad = g.createLinearGradient(0, pad.t, 0, H - pad.b);
        grad.addColorStop(0, s.color + "55"); grad.addColorStop(1, s.color + "00");
        g.beginPath(); pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
        g.lineTo(pts[pts.length - 1][0], H - pad.b); g.lineTo(pts[0][0], H - pad.b); g.closePath();
        g.fillStyle = grad; g.fill();
      }
      g.beginPath(); pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
      g.strokeStyle = s.color; g.lineWidth = s.fill ? 2.4 : 1.8; g.lineJoin = "round"; g.stroke();
      const [lx, ly] = pts[pts.length - 1];
      g.beginPath(); g.arc(lx, ly, 3.5, 0, 7); g.fillStyle = s.color; g.fill();
    }
    if (hover != null) {
      const t = x0 + (hover - pad.l) / (W - pad.l - pad.r) * (x1 - x0);
      g.strokeStyle = "rgba(255,255,255,.25)"; g.beginPath(); g.moveTo(hover, pad.t); g.lineTo(hover, H - pad.b); g.stroke();
      const lines = [];
      for (const s of active) {
        let best = null;
        for (const p of s.points) if (!best || Math.abs(p[0] - t) < Math.abs(best[0] - t)) best = p;
        if (best) {
          lines.push(`<div><span style="color:${s.color}">●</span> ${esc(s.label)}: <b>${percent ? pct(best[1]) : money(best[1])}</b></div>`);
          g.beginPath(); g.arc(X(best[0]), Y(best[1]), 4, 0, 7); g.fillStyle = s.color; g.fill();
        }
      }
      const d = new Date(t);
      tip.innerHTML = `<div class="muted">${d.toLocaleString("uk-UA", { day: "2-digit", month: "short", hour: spanDays <= 3 ? "2-digit" : undefined, minute: spanDays <= 3 ? "2-digit" : undefined })}</div>` + lines.join("");
      tip.style.display = "block";
      tip.style.left = Math.min(hover + 14, W - tip.offsetWidth - 4) + "px"; tip.style.top = "12px";
    } else tip.style.display = "none";
  };
  canvas.addEventListener("mousemove", e => { hover = e.offsetX; draw(); });
  canvas.addEventListener("mouseleave", () => { hover = null; draw(); });
  new ResizeObserver(() => draw()).observe(box);
  draw();
}

// ---------------------------------------------------------------- пошук з підказками

export function autocomplete(input, onPick, { limit = 12 } = {}) {
  const wrap = document.createElement("div"); wrap.className = "ac";
  input.replaceWith(wrap); wrap.append(input);
  const list = document.createElement("div"); list.className = "ac-list"; wrap.append(list);
  let items = [], idx = -1;
  const render = () => {
    const q = input.value.trim().toLowerCase();
    if (q.length < 2) { list.style.display = "none"; return; }
    const words = q.split(/\s+/);
    items = [];
    for (const r of S.rows) {
      if (words.every(w => r.low.includes(w))) { items.push(r); }
    }
    items.sort((a, b) => (b.ref || 0) - (a.ref || 0));
    items = items.slice(0, limit); idx = -1;
    list.innerHTML = items.map((r, i) => `<div data-i="${i}"><span>${esc(r.n)}</span><small>${money(r.best ?? r.ref)}</small></div>`).join("") || `<div class="muted">Нічого не знайдено</div>`;
    list.style.display = "block";
  };
  const pick = i => { const r = items[i]; if (!r) return; input.value = r.n; list.style.display = "none"; onPick(r.n); };
  input.addEventListener("input", render);
  input.addEventListener("focus", render);
  input.addEventListener("keydown", e => {
    if (e.key === "ArrowDown") { idx = Math.min(idx + 1, items.length - 1); e.preventDefault(); }
    else if (e.key === "ArrowUp") { idx = Math.max(idx - 1, 0); e.preventDefault(); }
    else if (e.key === "Enter") { pick(idx < 0 ? 0 : idx); e.preventDefault(); return; }
    else if (e.key === "Escape") { list.style.display = "none"; return; }
    else return;
    $$("div", list).forEach((d, i) => d.classList.toggle("on", i === idx));
  });
  list.addEventListener("mousedown", e => { const d = e.target.closest("[data-i]"); if (d) { e.preventDefault(); pick(+d.dataset.i); } });
  input.addEventListener("blur", () => setTimeout(() => (list.style.display = "none"), 120));
  return wrap;
}

// ---------------------------------------------------------------- діалог

export function modal(html, onReady) {
  const bg = document.createElement("div"); bg.className = "modal-bg";
  bg.innerHTML = `<div class="card modal" role="dialog" aria-modal="true">${html}</div>`;
  document.body.append(bg);
  const close = () => bg.remove();
  bg.addEventListener("mousedown", e => { if (e.target === bg) close(); });
  $$("[data-close]", bg).forEach(b => b.addEventListener("click", close));
  document.addEventListener("keydown", function k(e) { if (e.key === "Escape") { close(); document.removeEventListener("keydown", k); } });
  onReady?.(bg, close);
  capAll(bg);
  return close;
}

// ---------------------------------------------------------------- сніг

// Сніг прибрано з дизайну.
export const snowMode = () => "off";
export const setSnow = () => {};
export const startSnow = () => {};
export const capAll = () => {};

export function sortableTable(host, rows, cols, { pageSize = 100, sortKey, desc = true, onRow, rowHref, onSort } = {}) {
  let shown = pageSize, key = sortKey, dir = desc ? -1 : 1;
  const render = () => {
    const col = cols.find(c => c.key === key);
    let list = rows.map((r, i) => [r, i]);
    if (col?.sort) {
      list.sort(([a], [b]) => {
        const va = col.sort(a), vb = col.sort(b);
        if (va == null && vb == null) return 0; if (va == null) return 1; if (vb == null) return -1;
        return (va > vb ? 1 : va < vb ? -1 : 0) * dir;
      });
    }
    const head = cols.map(c => `<th class="${c.l ? "l" : ""} ${c.sort ? "sort" : ""}" data-k="${c.key}">${c.title}${c.key === key ? (dir < 0 ? " ↓" : " ↑") : ""}</th>`).join("");
    const body = list.slice(0, shown).map(([r, i]) => `<tr class="${onRow || rowHref ? "click" : ""}" data-i="${i}">${cols.map(c => `<td class="${c.l ? "l" : ""}">${c.html(r)}</td>`).join("")}</tr>`).join("");
    host.innerHTML = `<div class="table-wrap"><table class="t"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>` +
      (list.length > shown ? `<div class="more"><button class="btn">Показати ще (${list.length - shown})</button></div>` : "") +
      (!list.length ? `<div class="empty"><b>Нічого не знайдено</b>Змініть пошук або фільтри.</div>` : "");
    $$("th.sort", host).forEach(th => th.addEventListener("click", () => {
      if (key === th.dataset.k) dir = -dir; else { key = th.dataset.k; dir = -1; }
      render(); onSort?.(key, dir < 0);
    }));
    $(".more button", host)?.addEventListener("click", () => { shown += pageSize; render(); });
    $$("tbody tr", host).forEach(tr => tr.addEventListener("click", e => {
      if (e.target.closest("[data-act]")) return;
      const r = rows[+tr.dataset.i];
      if (onRow) onRow(r, e); else if (rowHref) location.hash = rowHref(r);
    }));
  };
  render();
  return { render, setRows(r) { rows = r; shown = pageSize; render(); }, setSort(k, d = true) { key = k; dir = d ? -1 : 1; shown = pageSize; render(); } };
}

export const wearShort = w => WEAR_SHORT[w] || "";
