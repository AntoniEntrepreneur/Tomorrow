const assert = require("node:assert/strict");
const { test } = require("node:test");
const { setupRealServerBrowserTest, addAnchor } = require("./real_server.cjs");

const env = setupRealServerBrowserTest();

test("overlapping Anchors are marked amber with a label while building, before Submit", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));

  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  await addAnchor(page, { name: "Gym", start: "07:00", duration: 60 });
  await addAnchor(page, { name: "Call", start: "07:30", duration: 30 });

  const gym = page.locator('[data-kind="anchor"]', { hasText: "Gym" });
  const call = page.locator('[data-kind="anchor"]', { hasText: "Call" });
  assert.equal(await gym.evaluate(el => el.classList.contains("conflict")), true);
  assert.equal(await call.evaluate(el => el.classList.contains("conflict")), true);
  assert.match(await gym.locator(".conflict-label").innerText(), /Overlap/);

  // A third, non-overlapping Anchor stays unmarked.
  await addAnchor(page, { name: "Lunch", start: "12:00", duration: 30 });
  const lunch = page.locator('[data-kind="anchor"]', { hasText: "Lunch" });
  assert.equal(await lunch.evaluate(el => el.classList.contains("conflict")), false);

  assert.deepEqual(pageErrors, []);
  await page.close();
});
