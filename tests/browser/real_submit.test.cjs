const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const { setupRealServerBrowserTest } = require("./real_server.cjs");

const env = setupRealServerBrowserTest();

test("a real Submit against the real server writes the Plan with the Anchor just added", async () => {
  const { browser, baseUrl, outputDir } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));

  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  await page.locator("#stamp-anchor").click();
  await page.locator("#add-anchor [name=name]").fill("Standup");
  await page.locator("#add-anchor [name=start]").fill("08:00");
  await page.locator("#add-anchor [name=duration_minutes]").fill("30");
  await page.locator("#add-anchor button[type=submit]").click();
  await page.locator("text=Standup").waitFor();

  const submitResponse = page.waitForResponse(res => res.url().endsWith("/api/submit"));
  await page.locator("#submit").click();
  const response = await submitResponse;
  assert.equal(response.status(), 200);

  await page.locator("#closing-state").waitFor();
  assert.match(await page.locator("#closing-state-message").textContent(), /is written/);
  assert.equal(await page.locator("#server-down").isHidden(), true);

  const planPath = path.join(outputDir, "🌅 Tomorrow Plan.html");
  assert.ok(fs.existsSync(planPath), `Plan was not written to ${planPath}`);

  const planHtml = fs.readFileSync(planPath, "utf-8");
  assert.match(planHtml, /Standup/);
  assert.match(planHtml, /08:00/);

  assert.deepEqual(pageErrors, []);
  await page.close();
});
