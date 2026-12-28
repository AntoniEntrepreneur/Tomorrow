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
// The thin visual gap between rows is carved out of each row's own share
// (not added on top of it), so the rail's total rendered height matches
// the available height it was fit to -- see session-page.js's renderRail.
export const ROW_GAP_PX = 3;
const MIN_SCALE_PX_PER_MIN = HOUR_FLOOR_PX / 60;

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

function rowFloor(row, blockFloor, gapFloor) {
  if (row.kind === "gap") return gapFloor;
  if (row.beyond || row.items.length === 1) return blockFloor;
  // Tall enough that the shortest item in the cluster still clears the
  // block floor once split proportionally among the cluster's minutes.
  const neededScale = Math.max(...row.items.map(item => blockFloor / item.durationMin));
  return Math.min(blockFloor * 4, neededScale * row.durationMin);
}

// Shares `availableHeightPx` across rows by time -- never below a row's
// floor, so when the floors alone exceed the available height the rail
// grows past it and scrolls. Converges by an iterative fixed point: a row
// whose floor would be missed at the current scale is pinned to its floor,
// then the scale is recomputed for the rows left free.
export function computeRowHeights(rows, availableHeightPx, options) {
  const blockFloor = (options && options.blockFloor) || BLOCK_FLOOR_PX;
  const gapFloor = (options && options.gapFloor) || GAP_FLOOR_PX;
  const minScale = (options && options.minScale) || MIN_SCALE_PX_PER_MIN;

  const fixed = new Set();
  for (;;) {
    const used = rows.reduce((sum, row) => sum + (fixed.has(row) ? rowFloor(row, blockFloor, gapFloor) : 0), 0);
    const free = rows.filter(row => !fixed.has(row));
    const freeMinutes = free.reduce((sum, row) => sum + row.durationMin, 0);
    const scale = Math.max(minScale, freeMinutes ? (availableHeightPx - used) / freeMinutes : 0);
    const tooSmall = free.filter(row => row.durationMin * scale < rowFloor(row, blockFloor, gapFloor));
    if (!tooSmall.length) {
      return rows.map(row => fixed.has(row) ? rowFloor(row, blockFloor, gapFloor) : row.durationMin * scale);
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
    y += height;
  }
  return ticks;
}
