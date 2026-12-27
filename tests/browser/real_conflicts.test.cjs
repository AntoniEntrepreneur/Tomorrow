const assert = require("node:assert/strict");
const { test } = require("node:test");
const { setupRealServerBrowserTest } = require("./real_server.cjs");

const env = setupRealServerBrowserTest();

async function addAnchor(page, { name, start, duration }) {
  await page.locator("#stamp-anchor").click();
  await page.locator("#add-anchor [name=name]").fill(name);
  await page.locator("#add-anchor [name=start]").fill(start);
  await page.locator("#add-anchor [name=duration_minutes]").fill(String(duration));
  await page.locator("#add-anchor button[type=submit]").click();
  await page.locator(`text=${name}`).waitFor();
}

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
