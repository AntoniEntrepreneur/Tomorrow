const assert = require("node:assert/strict");
const { test } = require("node:test");

test("buildRailRows shares the rail among gaps and clusters, grouping overlaps into lanes (ADR-0003, issue #185)", async () => {
  const rail = await import("../../tomorrow/static/rail.js");
  const bounds = { wake: "07:00", sleep: "23:00" };

  // No overlap: each item is its own single-lane cluster, gaps fill the rest.
  const simple = rail.buildRailRows([
    { kind: "anchor", id: "a1", name: "Standup", start: "08:00", end: "08:30", durationMin: 30 },
    { kind: "flex", id: "f1", name: "Walk", start: "12:00", end: "12:40", durationMin: 40 }
  ], bounds);
  assert.deepEqual(simple.map(row => row.kind), ["gap", "cluster", "gap", "cluster", "gap"]);
  assert.equal(simple[1].laneCount, 1);
  assert.equal(simple[1].items[0].id, "a1");
  // Gaps and clusters partition the whole day from wake to sleep exactly.
  const totalMin = simple.reduce((sum, row) => sum + row.durationMin, 0);
  assert.equal(totalMin, 16 * 60);

  // Two overlapping Anchors share one cluster row, in separate lanes.
  const overlapping = rail.buildRailRows([
    { kind: "anchor", id: "a1", name: "Call", start: "09:00", end: "10:00", durationMin: 60 },
    { kind: "anchor", id: "a2", name: "Sync", start: "09:30", end: "09:45", durationMin: 15 }
  ], bounds);
  const cluster = overlapping.find(row => row.kind === "cluster");
  assert.equal(cluster.items.length, 2);
  assert.equal(cluster.laneCount, 2);
  assert.notEqual(cluster.items[0].lane, cluster.items[1].lane);
  assert.equal(cluster.startMin, toWakeMin("09:00"));
  assert.equal(cluster.endMin, toWakeMin("10:00"));

  // An Anchor at or past sleep is excluded from the gap math and marked `beyond`.
  const outOfBounds = rail.buildRailRows([
    { kind: "anchor", id: "a1", name: "Late", start: "23:30", end: "23:45", durationMin: 15 }
  ], bounds);
  assert.equal(outOfBounds.length, 2);
  assert.equal(outOfBounds[0].kind, "gap");
  assert.equal(outOfBounds[0].durationMin, 16 * 60);
  assert.equal(outOfBounds[1].beyond, true);

  function toWakeMin(clock) {
    const [h, m] = clock.split(":").map(Number);
    return h * 60 + m - 7 * 60;
  }
});

test("computeRowHeights shares available height by time, floors blocks/gaps, and respects the 45px/hour rate (issue #185)", async () => {
  const rail = await import("../../tomorrow/static/rail.js");

  // Plenty of room: a 60-minute block and a 60-minute gap split it evenly.
  const rows = [
    { kind: "cluster", durationMin: 60 },
    { kind: "gap", durationMin: 60 }
  ];
  const heights = rail.computeRowHeights(rows, 400);
  assert.deepEqual(heights, [200, 200]);

  // Floors win when time-sharing would push a row below them.
  const tight = rail.computeRowHeights([
    { kind: "cluster", durationMin: 5 },
    { kind: "gap", durationMin: 5 }
  ], 20);
  assert.ok(tight[0] >= rail.BLOCK_FLOOR_PX, "a block never goes below its floor");
  assert.ok(tight[1] >= rail.GAP_FLOOR_PX, "a Gap click target never goes below its floor");

  // Even with ample height, a short row never drops below the hourly floor rate.
  const roomy = rail.computeRowHeights([{ kind: "cluster", durationMin: 10 }], 10000);
  assert.ok(roomy[0] >= rail.HOUR_FLOOR_PX / 6, "at least 45px an hour");

  // No available height (one-column layout) falls back to the hourly floor rate.
  const fallback = rail.computeRowHeights([{ kind: "cluster", durationMin: 60 }], null);
  assert.equal(fallback[0], rail.HOUR_FLOOR_PX);
});
