// Pure sizing and row-building for the Session rail (issue #185). No DOM
// access here; everything is expressed in minutes since wake (ADR 0003), so
// the same functions serve the Session rail and the Day Template rail.
//
// Ports the row-building and height-fitting rules decided by the #175
// prototype (prototype/session-desktop/model.js, variant C): overlapping
// items share one row, each in its own column in start order; available
// height is shared by time but a row never drops below its floor, found by
// an iterative fixed point (a row whose floor would be missed at the
// current scale is pinned to its floor, and the rest re-share what's left).

import { toMin, toClock, toWakeMin } from "./clock.js";

export const HOUR_FLOOR_PX = 45;
export const BLOCK_FLOOR_PX = 44;
export const GAP_FLOOR_PX = 24;
// The thin visual gap below each row (its CSS margin-bottom in session.html,
// which must match) is part of the row's own share of the rail, so the rail's
// rendered total matches the height it was fit to. The 45px-an-hour rate is
// therefore the rail's rate, separator included; the block and Gap floors are
// not -- they are met by the row's rendered box, which is what gets clicked.
export const ROW_GAP_PX = 3;
const MIN_SCALE_PX_PER_MIN = HOUR_FLOOR_PX / 60;
// How many block floors tall a cluster row's floor may grow to, for the sake
// of its shortest item. The accepted trade-off for a very skewed cluster.
const CLUSTER_FLOOR_CAP = 4;

// Builds the rail's rows from a flat list of occupied items (Anchors and
// placed Flex, tagged with `kind: "anchor" | "flex"`, `start`/`end` clock
// strings and `durationMin`). Mutually overlapping items are grouped into
// one "cluster" row, in start order, so the page can draw them side by
// side. An Anchor that starts at or past sleep is excluded from the gap
// math and returned last, tagged `beyond`.
export function buildRailRows(occupiedItems, bounds) {
  const wakeClock = bounds.wake;
  const sleepMin = toWakeMin(bounds.sleep, wakeClock);

  const sorted = occupiedItems
    .map(item => Object.assign({}, item, {
      startMin: toWakeMin(item.start, wakeClock),
      endMin: toWakeMin(item.end, wakeClock)
    }))
    .sort((a, b) => a.startMin - b.startMin || a.endMin - b.endMin);

  const within = [];
  const beyond = [];
  for (const item of sorted) {
    if (item.kind === "anchor" && item.startMin >= sleepMin) {
      beyond.push(item);
    } else {
      within.push(item);
    }
  }

  // Interval clustering: an item starting before the running cluster's end
  // joins it and extends that end; otherwise it starts a new cluster.
  const clusters = [];
  for (const item of within) {
    const current = clusters[clusters.length - 1];
    if (current && item.startMin < current.endMin) {
      current.items.push(item);
      current.endMin = Math.max(current.endMin, item.endMin);
    } else {
      clusters.push({ startMin: item.startMin, endMin: item.endMin, items: [item] });
    }
  }

  const rows = [];
  let cursor = 0;
  for (const cluster of clusters) {
    if (cluster.startMin > cursor) {
      rows.push({
        kind: "gap",
        startMin: cursor,
        endMin: cluster.startMin,
        durationMin: cluster.startMin - cursor,
        start: toClock(toMin(wakeClock) + cursor),
        end: cluster.items[0].start
      });
    }
    rows.push({
      kind: "cluster",
      startMin: cluster.startMin,
      endMin: cluster.endMin,
      durationMin: cluster.endMin - cluster.startMin,
      items: cluster.items
    });
    cursor = Math.max(cursor, cluster.endMin);
  }
  if (sleepMin > cursor) {
    rows.push({
      kind: "gap",
      startMin: cursor,
      endMin: sleepMin,
      durationMin: sleepMin - cursor,
      start: toClock(toMin(wakeClock) + cursor),
      end: bounds.sleep
    });
  }
  for (const item of beyond) {
    rows.push(Object.assign({ beyond: true }, item));
  }
  return rows;
}

// The least height a row's rendered box may take, whatever the time scale.
function rowFloor(row) {
  if (row.kind === "gap") return GAP_FLOOR_PX;
  if (row.beyond || row.items.length === 1) return BLOCK_FLOOR_PX;
  // Tall enough that the shortest item in the cluster still clears the
  // block floor once split proportionally among the cluster's minutes,
  // capped so that one very short item among long ones cannot demand a
  // whole screen for its row.
  const neededScale = Math.max(...row.items.map(item => BLOCK_FLOOR_PX / item.durationMin));
  return Math.min(BLOCK_FLOOR_PX * CLUSTER_FLOOR_CAP, neededScale * row.durationMin);
}

// Shares `availableHeightPx` across rows by time, returning each row's own
// rendered height -- never below its floor, so when the floors alone exceed
// the available height the rail grows past it and scrolls. Converges by an
// iterative fixed point: a row whose floor would be missed at the current
// scale is pinned to its floor, then the scale is recomputed for the rows
// left free. Each row is sized as a slot that includes its ROW_GAP_PX
// separator, so the floors a slot must clear are a separator taller than the
// floors the rendered boxes returned here meet.
export function computeRowHeights(rows, availableHeightPx) {
  const slotFloor = row => rowFloor(row) + ROW_GAP_PX;

  const fixed = new Set();
  for (;;) {
    const used = rows.reduce((sum, row) => sum + (fixed.has(row) ? slotFloor(row) : 0), 0);
    const free = rows.filter(row => !fixed.has(row));
    const freeMinutes = free.reduce((sum, row) => sum + row.durationMin, 0);
    const scale = Math.max(MIN_SCALE_PX_PER_MIN, freeMinutes ? (availableHeightPx - used) / freeMinutes : 0);
    const tooSmall = free.filter(row => row.durationMin * scale < slotFloor(row));
    if (!tooSmall.length) {
      return rows.map(row => (fixed.has(row) ? slotFloor(row) : row.durationMin * scale) - ROW_GAP_PX);
    }
    tooSmall.forEach(row => fixed.add(row));
  }
}

// Pixel offsets for the hour ruler in the rail's gutter: one tick per whole
// clock hour, skipped when it would land within 15px of the previous one
// (so ticks never crowd together on a tall-scaled stretch of the rail).
export function computeHourTicks(rows, heights, bounds) {
  const wakeClock = bounds.wake;
  // Ticks read as clock hours (08:00, 09:00, ...), not hours since wake, so
  // the first falls `hourPhaseMin` minutes after a wake that is off the hour.
  const hourPhaseMin = (60 - (toMin(wakeClock) % 60)) % 60;
  const firstTickFrom = minute => minute + ((((hourPhaseMin - minute) % 60) + 60) % 60);
  const ticks = [];
  let y = 0;
  for (let i = 0; i < rows.length; i += 1) {
    const row = rows[i];
    if (row.beyond) continue;
    const height = heights[i];
    const span = Math.max(row.durationMin, 1);
    for (let minute = firstTickFrom(row.startMin); minute < row.endMin; minute += 60) {
      const offsetPx = y + height * (minute - row.startMin) / span;
      const last = ticks[ticks.length - 1];
      if (!last || offsetPx - last.offsetPx >= 15) {
        ticks.push({ offsetPx, clock: toClock(toMin(wakeClock) + minute) });
      }
    }
    y += height + ROW_GAP_PX;
  }
  return ticks;
}
