// Порівняння цін за будь-який проміжок часу («Мої скіни»): чисті розрахунки без інтерфейсу.
// Дати — рядки "РРРР-ММ-ДД" (день збирача, UTC). Ціна дня = остання зібрана ціна того дня.

const DAY = 86400e3;
const HOURLY = ["ref", "skinport", "csgomarket"];      // для цих серій є погодинні ціни за 3 дні
const DAILY = ["ref", "skinport", "csgomarket", "csfloat"];

export const dayOf = ms => new Date(ms).toISOString().slice(0, 10);
export const addDays = (day, n) => dayOf(Date.parse(day + "T12:00:00Z") + n * DAY);

/** Яка серія історії відповідає вибраному «Рахувати за». Для маркетів без історії — ринкова ціна. */
export function seriesFor(src) {
  const m = String(src).match(/^buy:(\w+)$/);
  return m && DAILY.includes(m[1]) ? m[1] : "ref";
}

/**
 * Вибір користувача → точні межі.
 * sel: {kind:"24h"} | {kind:"yesterday"} | {kind:"days", n} | {kind:"custom", from, to}
 * Повертає {hours24} або {from, to, live, clamped}: live — кінець періоду це поточна ціна;
 * clamped — історія почалась пізніше, тому рахуємо від її першого дня.
 */
export function resolvePeriod(sel, today, firstDay) {
  if (sel?.kind === "24h") return { hours24: true, from: addDays(today, -1), to: today, live: true, clamped: false };
  let from, to = today;
  if (sel?.kind === "yesterday") { from = addDays(today, -2); to = addDays(today, -1); }
  else if (sel?.kind === "days") from = addDays(today, -sel.n);
  else {
    from = sel?.from || addDays(today, -1); to = sel?.to || today;
    if (from > to) [from, to] = [to, from];
    if (to > today) to = today;
    if (from >= to) from = addDays(to, -1);             // один день = зміна за цей день
  }
  const clamped = !!firstDay && from < firstDay;
  if (clamped) from = firstDay;
  if (to < from) to = from;
  return { from, to, live: to === today, clamped };
}

/** Ціна на кінець дня; якщо того дня ціни не було — остання відома за 3 попередні дні. */
export function priceOnDay(h, key, day) {
  const arr = h.daily?.[key] || [];
  const oldest = addDays(day, -3);
  for (let i = h.days.length - 1; i >= 0; i--) {
    if (h.days[i] > day || arr[i] == null) continue;
    return h.days[i] >= oldest ? arr[i] : null;
  }
  return null;
}

/** Ціна на момент ts (секунди): погодинна, а якщо її немає — ціна того дня. */
export function priceAt(h, key, ts) {
  const arr = HOURLY.includes(key) ? h.hourly?.[key] || [] : [];
  for (let i = arr.length - 1; i >= 0; i--) {
    if (h.hours[i] > ts || arr[i] == null) continue;
    if (ts - h.hours[i] <= 6 * 3600) return arr[i];
    break;
  }
  return priceOnDay(h, key, dayOf(ts * 1000));
}

/** Ціна «було → стало» за період. now — поточна ціна тієї самої серії. */
export function change(h, key, p, now, nowTs) {
  const was = p.hours24 ? priceAt(h, key, nowTs - 24 * 3600) : priceOnDay(h, key, p.from);
  const is = p.live ? now : priceOnDay(h, key, p.to);
  if (was == null || is == null || !was) return null;
  return { was, is, diff: is - was, pct: (is / was - 1) * 100 };
}

/** Точки [мс, ціна] від початку до кінця періоду: по днях, а за останні 3 дні — погодинно. */
export function points(h, key, p, now, nowTs) {
  const start = p.hours24 ? (nowTs - 24 * 3600) * 1000 : Date.parse(p.from + "T23:00:00Z");
  const end = p.live ? nowTs * 1000 : Date.parse(p.to + "T23:59:59Z");
  const hp = HOURLY.includes(key) ? (h.hourly?.[key] || []).map((v, i) => [h.hours[i] * 1000, v]).filter(x => x[1] != null) : [];
  const firstHour = hp.length ? hp[0][0] : Infinity;
  const today = dayOf(nowTs * 1000);
  const dp = (h.daily?.[key] || []).map((v, i) => [Date.parse(h.days[i] + "T23:00:00Z"), v, h.days[i]])
    .filter(x => x[1] != null && x[2] !== today && x[0] < firstHour).map(x => [x[0], x[1]]);
  const out = dp.concat(hp).filter(x => x[0] >= start && x[0] <= end);
  if (p.live && now != null) { while (out.length && out[out.length - 1][0] >= end) out.pop(); out.push([end, now]); }
  return out;
}

/** Сума кількох предметів у часі. Пропуски заповнюються сусідньою ціною, щоб графік не «провалювався». */
export function sumPoints(list) {
  const lines = list.filter(x => x.pts.length);
  const times = [...new Set(lines.flatMap(x => x.pts.map(p => p[0])))].sort((a, b) => a - b);
  const pos = lines.map(() => 0);
  return times.map(t => [t, lines.reduce((s, x, k) => {
    while (pos[k] + 1 < x.pts.length && x.pts[pos[k] + 1][0] <= t) pos[k]++;
    return s + x.pts[pos[k]][1] * x.qty;
  }, 0)]);
}
