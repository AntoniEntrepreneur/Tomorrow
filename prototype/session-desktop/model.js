// PROTOTYPE. Pure functions, no DOM: clock maths, rows, height fitting, blockers.
const toMin = c => { const [h, m] = c.split(":").map(Number); return h * 60 + m; };
const toClock = m => { m = ((m % 1440) + 1440) % 1440; return String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0"); };
const sinceWake = (c, s) => (toMin(c) - toMin(s.wake) + 1440) % 1440;
const clockAt = (min, s) => toClock(toMin(s.wake) + min);
const label = (min, s) => clockAt(min, s) + (toMin(s.wake) + min >= 1440 ? " +1" : "");
const fmt = m => m < 60 ? m + "m" : m % 60 ? Math.floor(m / 60) + "h " + (m % 60) + "m" : m / 60 + "h";
const dayLen = s => sinceWake(s.sleep, s);
const placed = s => s.items.filter(i => (i.type === "a" || i.type === "f") && i.start)
  .map(i => ({ ...i, from: sinceWake(i.start, s), to: sinceWake(i.start, s) + i.dur })).sort((x, y) => x.from - y.from);
const unplaced = s => s.items.filter(i => i.type === "f" && !i.start);
const ofType = (s, k) => s.items.filter(i => i.type === k);

// Wake-to-sleep rows. Overlapping items share one row and sit side by side.
function rowsOf(s) {
  const rows = [], end = dayLen(s);
  let cur = 0;
  for (const it of placed(s)) {
    const last = rows[rows.length - 1];
    if (last && last.items && it.from < last.to) { last.items.push(it); last.to = Math.max(last.to, it.to); cur = last.to; continue; }
    if (it.from > cur) rows.push({ gap: true, from: cur, to: Math.min(it.from, Math.max(cur, it.from)) });
    rows.push({ items: [it], from: it.from, to: it.to });
    cur = it.to;
  }
  if (end > cur) rows.push({ gap: true, from: cur, to: end });
  return rows;
}

// Share `space` px between the rows by time, but never below a readable floor.
// If the floors do not fit, the rail grows past `space` and scrolls.
function fitRows(rows, space, { blockFloor, gapFloor, minScale, squeezeGaps }) {
  const weight = r => { const m = r.to - r.from; return squeezeGaps && r.gap && m > 45 ? 45 + (m - 45) * 0.3 : m; };
  const floor = r => r.gap ? gapFloor : r.items.length === 1 ? blockFloor
    : Math.min(blockFloor * 4, Math.max(...r.items.map(i => blockFloor * (r.to - r.from) / i.dur)));
  const fixed = new Set();
  for (;;) {
    const used = rows.reduce((n, r) => n + (fixed.has(r) ? floor(r) : 0), 0);
    const free = rows.filter(r => !fixed.has(r)), w = free.reduce((n, r) => n + weight(r), 0);
    const scale = Math.max(minScale, w ? (space - used) / w : 0);
    const small = free.filter(r => weight(r) * scale < floor(r));
    if (!small.length) return rows.map(r => fixed.has(r) ? floor(r) : weight(r) * scale);
    small.forEach(r => fixed.add(r));
  }
}

function blockersOf(s) {
  const out = [], on = placed(s), end = dayLen(s);
  if (!end) out.push({ text: "Wake and sleep are the same time" });
  unplaced(s).forEach(i => out.push({ id: i.id, text: `${i.name}: Flex not placed`, short: "Not placed" }));
  ofType(s, "d").forEach(i => out.push({ id: i.id, text: `${i.name}: still a Draft`, short: "Still a Draft" }));
  on.forEach((x, n) => {
    if (x.to > end) out.push({ id: x.id, text: `${x.name}: outside wake and sleep`, short: "Outside the day" });
    on.slice(n + 1).filter(y => y.from < x.to).forEach(y => out.push({ id: y.id, also: x.id, text: `${x.name} overlaps ${y.name}`, short: "Overlap" }));
  });
  return out;
}
