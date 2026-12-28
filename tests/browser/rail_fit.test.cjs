const assert = require("node:assert/strict");
const { test } = require("node:test");
const { setupRealServerBrowserTest, addAnchor } = require("./real_server.cjs");

const env = setupRealServerBrowserTest();

// Issue #185, stories 30, 31, 32, 33: a typical day fits at 1440x900 without
// scrolling, every row meets its floor, and the gutter's rail line never
// crosses a block, a Gap, or an hour tick.
test("a typical day's rail fits at 1440x900 without scrolling, with every row at or above its floor", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  await addAnchor(page, { name: "Morning focus block", start: "08:00", duration: 90 });
  await addAnchor(page, { name: "Lunch", start: "12:30", duration: 75 });
  await addAnchor(page, { name: "Gym", start: "17:30", duration: 90 });
  await page.locator('.block-title:text("Gym")').waitFor();

  // The whole page, and the centre rail column itself, fit without scrolling.
  const pageHeight = await page.evaluate(() => document.documentElement.scrollHeight);
  assert.ok(pageHeight <= 900 + 1, "the page does not grow past 900px tall");
  const centre = await page.locator(".area-centre").evaluate(el => ({
    scrollHeight: el.scrollHeight,
    clientHeight: el.clientHeight
  }));
  assert.ok(centre.scrollHeight <= centre.clientHeight + 1, "the centre rail column does not need to scroll for a typical day");

  // Every Gap's click target is at least 24px, every block at least 44px.
  const gapHeights = await page.locator(".gap").evaluateAll(els => els.map(el => el.getBoundingClientRect().height));
  assert.ok(gapHeights.length > 0, "the typical day has at least one Gap to check");
  for (const height of gapHeights) {
    assert.ok(height >= 24, `Gap click target ${height}px is at least 24px`);
  }
  const blockHeights = await page.locator(".block").evaluateAll(els => els.map(el => el.getBoundingClientRect().height));
  assert.ok(blockHeights.length > 0, "the typical day has at least one block to check");
  for (const height of blockHeights) {
    assert.ok(height >= 44, `block ${height}px is at least 44px`);
  }

  // The gutter's rail line never crosses an hour tick, a block, or a Gap.
  const lineLeft = await page.locator(".rail-wrap").evaluate(el => {
    const style = getComputedStyle(el, "::before");
    return el.getBoundingClientRect().left + parseFloat(style.left);
  });
  const railLeft = await page.locator(".rail-wrap").evaluate(el => el.getBoundingClientRect().left);
  const ticks = await page.locator(".rail-tick").evaluateAll(els => els.map(el => ({
    left: el.getBoundingClientRect().left,
    right: el.getBoundingClientRect().right,
    clock: el.textContent
  })));
  assert.ok(ticks.length > 0, "the typical day shows at least one hour tick");
  for (const tick of ticks) {
    assert.ok(tick.right <= lineLeft + 1, "an hour tick ends before the rail line, never crossing it");
    assert.ok(tick.left >= railLeft - 1, "an hour tick sits inside the rail's own gutter, not outside the column");
    assert.match(tick.clock, /:00$/, "the ruler ticks on whole clock hours");
  }
  const blockAndGapLefts = await page.locator(".block, .gap").evaluateAll(els => els.map(el => el.getBoundingClientRect().left));
  for (const left of blockAndGapLefts) {
    assert.ok(left >= lineLeft - 1, "a block or Gap starts at or after the rail line");
  }

  await page.close();
});

// Issue #185, story 4: overlapping items share a row, side by side.
test("overlapping Anchors are drawn side by side on the rail, not stacked", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  await addAnchor(page, { name: "Call", start: "09:00", duration: 60 });
  await addAnchor(page, { name: "Sync", start: "09:15", duration: 15 });
  await page.locator('.block-title:text("Sync")').waitFor();

  const sharedRow = await page.evaluate(() => {
    const items = Array.from(document.querySelectorAll('[data-kind="anchor"]'));
    const call = items.find(el => el.textContent.includes("Call"));
    const sync = items.find(el => el.textContent.includes("Sync"));
    return Boolean(
      call && sync &&
      call.parentElement === sync.parentElement &&
      call.parentElement.className === "cluster-row"
    );
  });
  assert.equal(sharedRow, true, "both overlapping Anchors are drawn inside the same cluster row");

  const call = page.locator('[data-kind="anchor"]', { hasText: "Call" });
  const sync = page.locator('[data-kind="anchor"]', { hasText: "Sync" });
  const callBox = await call.boundingBox();
  const syncBox = await sync.boundingBox();
  assert.notEqual(callBox.x, syncBox.x, "overlapping Anchors sit in separate columns, side by side");

  await page.close();
});

// Issue #185, story 32: a short item is pinned to its floor, and the floor is
// the height the owner actually sees and clicks -- not that height minus the
// separator drawn between rows.
test("a ten-minute Anchor's block is still drawn at least 44px tall", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  await addAnchor(page, { name: "Pills", start: "20:00", duration: 10 });
  const block = page.locator('[data-kind="anchor"]', { hasText: "Pills" });
  await block.waitFor();
  const box = await block.boundingBox();
  assert.ok(box.height >= 44, `a 10-minute Anchor is ${box.height}px tall, at least 44px`);

  await page.close();
});
