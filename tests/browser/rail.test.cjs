const assert = require("node:assert/strict");
const { test } = require("node:test");

test("buildRailRows shares the rail among gaps and clusters, grouping overlaps into one row in start order (ADR-0003, issue #185)", async () => {
  const rail = await import("../../tomorrow/static/rail.js");
  const bounds = { wake: "07:00", sleep: "23:00" };

  // No overlap: each item is its own single-item cluster, gaps fill the rest.
  const simple = rail.buildRailRows([
    { kind: "anchor", id: "a1", name: "Standup", start: "08:00", end: "08:30", durationMin: 30 },
    { kind: "flex", id: "f1", name: "Walk", start: "12:00", end: "12:40", durationMin: 40 }
  ], bounds);
  assert.deepEqual(simple.map(row => row.kind), ["gap", "cluster", "gap", "cluster", "gap"]);
  assert.equal(simple[1].items.length, 1);
  assert.equal(simple[1].items[0].id, "a1");
  // Gaps and clusters partition the whole day from wake to sleep exactly.
  const totalMin = simple.reduce((sum, row) => sum + row.durationMin, 0);
  assert.equal(totalMin, 16 * 60);

  // Two overlapping Anchors share one cluster row, in start order.
  const overlapping = rail.buildRailRows([
    { kind: "anchor", id: "a1", name: "Call", start: "09:00", end: "10:00", durationMin: 60 },
    { kind: "anchor", id: "a2", name: "Sync", start: "09:30", end: "09:45", durationMin: 15 }
  ], bounds);
  const cluster = overlapping.find(row => row.kind === "cluster");
  assert.deepEqual(cluster.items.map(item => item.id), ["a1", "a2"]);
  assert.equal(cluster.startMin, 120);
  assert.equal(cluster.endMin, 180);

  // An Anchor at or past sleep is excluded from the gap math and marked `beyond`.
  const outOfBounds = rail.buildRailRows([
    { kind: "anchor", id: "a1", name: "Late", start: "23:30", end: "23:45", durationMin: 15 }
  ], bounds);
  assert.equal(outOfBounds.length, 2);
  assert.equal(outOfBounds[0].kind, "gap");
  assert.equal(outOfBounds[0].durationMin, 16 * 60);
  assert.equal(outOfBounds[1].beyond, true);
});

test("computeRowHeights shares available height by time, floors blocks/gaps, and converges when floors exceed it (issue #185)", async () => {
  const rail = await import("../../tomorrow/static/rail.js");

  // Plenty of room: a 60-minute block and a 60-minute gap split it evenly.
  const rows = [
    { kind: "cluster", durationMin: 60, items: [{ durationMin: 60 }] },
    { kind: "gap", durationMin: 60 }
  ];
  // Each row's share includes its separator, so the rendered heights plus
  // those separators add up to exactly the height on offer.
  const heights = rail.computeRowHeights(rows, 400);
  assert.deepEqual(heights, [200 - rail.ROW_GAP_PX, 200 - rail.ROW_GAP_PX]);

  // A row too short for its floor is pinned to it, and the scale for the
  // rows left free is recomputed from what remains of the budget.
  const tight = rail.computeRowHeights([
    { kind: "cluster", durationMin: 5, items: [{ durationMin: 5 }] },
    { kind: "gap", durationMin: 60 }
  ], 100);
  const tightBudget = 100 - 2 * rail.ROW_GAP_PX;
  assert.equal(tight[0], rail.BLOCK_FLOOR_PX);
  assert.equal(tight[1], tightBudget - rail.BLOCK_FLOOR_PX);

  // When floors alone exceed the available height, the total legitimately
  // overflows it -- the rail is expected to scroll in that case.
  const overflowing = rail.computeRowHeights([
    { kind: "cluster", durationMin: 5, items: [{ durationMin: 5 }] },
    { kind: "cluster", durationMin: 5, items: [{ durationMin: 5 }] },
    { kind: "cluster", durationMin: 5, items: [{ durationMin: 5 }] }
  ], 10);
  const total = overflowing.reduce((sum, h) => sum + h, 0);
  assert.ok(total > 10, "three floored blocks need more than the 10px on offer");
  overflowing.forEach(h => assert.equal(h, rail.BLOCK_FLOOR_PX));

  // However little height is on offer, the rail keeps at least 45px an hour
  // -- the row's whole share, its separator included.
  const roomy = rail.computeRowHeights([{ kind: "gap", durationMin: 60 }], 1);
  assert.ok(roomy[0] + rail.ROW_GAP_PX >= rail.HOUR_FLOOR_PX, "at least 45px an hour");

  // A multi-item cluster is tall enough that its shortest item still clears
  // the block floor once the row's height is split across the items' share
  // -- unless the cluster's own floor is capped at 4x the block floor, the
  // accepted trade-off for a very skewed mix of durations.
  const clusterRow = { kind: "cluster", durationMin: 60, items: [{ durationMin: 40 }, { durationMin: 20 }] };
  const [clusterHeight] = rail.computeRowHeights([clusterRow], 1);
  const shortestItemShare = clusterHeight * (20 / 60);
  assert.ok(shortestItemShare >= rail.BLOCK_FLOOR_PX - 0.01, "the shortest item in a cluster still clears the block floor");
});

// The ruler reads as clock hours, at the position each hour really occupies.
test("computeHourTicks places one tick per whole clock hour, skipping ticks that would crowd within 15px (issue #185)", async () => {
  const rail = await import("../../tomorrow/static/rail.js");
  const bounds = { wake: "07:00", sleep: "10:00" };
  // A single 3-hour Gap at 100px/hour: ticks at 08:00 and 09:00, well spaced.
  const rows = [{ kind: "gap", startMin: 0, endMin: 180, durationMin: 180 }];
  const heights = [300];
  const ticks = rail.computeHourTicks(rows, heights, bounds);
  assert.deepEqual(ticks.map(t => t.clock), ["07:00", "08:00", "09:00"]);
  assert.ok(ticks[1].offsetPx - ticks[0].offsetPx >= 15);

  // Squeezed down near the floor rate, hourly ticks land too close together
  // and later ones are skipped.
  const squeezed = rail.computeHourTicks(rows, [20], bounds);
  assert.ok(squeezed.length < 2, "ticks closer than 15px apart are thinned out");

  // A wake off the hour still ticks on the clock hour, not 90 minutes after
  // wake: the ruler has to match the times written on the blocks.
  const offHour = rail.computeHourTicks(
    [{ kind: "gap", startMin: 0, endMin: 180, durationMin: 180 }],
    [300],
    { wake: "06:30", sleep: "09:30" }
  );
  assert.deepEqual(offHour.map(tick => tick.clock), ["07:00", "08:00", "09:00"]);
  assert.equal(offHour[0].offsetPx, 300 * 30 / 180);
});
