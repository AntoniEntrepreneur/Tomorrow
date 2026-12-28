// Pure sizing and row-building for the Session rail (issue #185). No DOM
// access here; everything is expressed in minutes since wake (ADR 0003), so
// the same functions serve the Session rail and the Day Template rail.

import { toMin, toClock, toWakeMin } from "./clock.js";

export const HOUR_FLOOR_PX = 45;
export const BLOCK_FLOOR_PX = 44;
export const GAP_FLOOR_PX = 24;

// Builds the rail's rows from a flat list of occupied items (Anchors and
// placed Flex, tagged with `kind: "anchor" | "flex"`, `start`/`end` clock
// strings and `durationMin`). Mutually overlapping items are grouped into one
// "cluster" row whose `items` carry a `lane` and the row's `laneCount`, so
// the page can draw them side by side. An Anchor that starts at or past
// sleep is excluded from the gap math and returned last, tagged `beyond`.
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

  // Lane assignment within a cluster (meeting-room interval coloring): an
  // item takes the first lane whose last item already ended, else a new lane.
  for (const cluster of clusters) {
    const laneEnds = [];
    for (const item of cluster.items) {
      let lane = laneEnds.findIndex(end => end <= item.startMin);
      if (lane === -1) {
        lane = laneEnds.length;
        laneEnds.push(item.endMin);
      } else {
        laneEnds[lane] = item.endMin;
      }
      item.lane = lane;
    }
    cluster.laneCount = laneEnds.length;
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
      items: cluster.items,
      laneCount: cluster.laneCount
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

// Shares `availableHeightPx` across rows by time -- never below a row's
// floor, so when the floors alone exceed the available height the rail
// grows past it and scrolls. `availableHeightPx` of `null` (no fixed space
// to share, e.g. the one-column layout) falls back to the hourly floor rate.
export function computeRowHeights(rows, availableHeightPx) {
  const timedRows = rows.filter(row => !row.beyond);
  const totalMin = timedRows.reduce((sum, row) => sum + row.durationMin, 0) || 1;
  const minPxPerMin = HOUR_FLOOR_PX / 60;
  const pxPerMin = availableHeightPx != null
    ? Math.max(minPxPerMin, availableHeightPx / totalMin)
    : minPxPerMin;
  return rows.map(row => {
    const floor = row.kind === "gap" ? GAP_FLOOR_PX : BLOCK_FLOOR_PX;
    return Math.max(floor, Math.round(row.durationMin * pxPerMin));
  });
}
