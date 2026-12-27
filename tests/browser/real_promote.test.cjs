const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const { setupRealServerBrowserTest } = require("./real_server.cjs");

const env = setupRealServerBrowserTest();

test("Checklist rows typed while promoting a Draft reach the saved Session and the written Plan", async () => {
  const { browser, baseUrl, outputDir } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));

  await page.goto(baseUrl);
  await page.locator("#stamp-draft").waitFor();

  await page.locator("#stamp-draft").click();
  await page.locator("#add-draft [name=name]").fill("Pack for trip");
  await page.locator("#add-draft button[type=submit]").click();
  await page.locator("text=Pack for trip").waitFor();

  await page.locator("[data-promote]").first().click();
  await page.locator("#promote-draft").waitFor();

  // Anchor, not Flex, so the promoted item needs no further placement before Submit.
  await page.locator('#promote-draft select[name="kind"]').selectOption("anchor");
  await page.locator('#promote-draft input[name="start"]').fill("09:00");
  await page.locator('#promote-draft input[name="duration_minutes"]').fill("30");
  await page.locator('#promote-draft textarea[name="checklist_items"]').fill("Passport\nCharger");

  const promoteResponse = page.waitForResponse(res => res.url().endsWith("/api/promote"));
  await page.locator('#promote-draft button[type="submit"]').click();
  const response = await promoteResponse;
  assert.equal(response.status(), 200);
  const promoted = await response.json();
  assert.deepEqual(promoted.anchors[0].checklist_items, ["Passport", "Charger"]);
  assert.equal(promoted.anchors[0].checklist, null);

  const submitResponse = page.waitForResponse(res => res.url().endsWith("/api/submit"));
  await page.locator("#submit").click();
  await submitResponse;

  const planPath = path.join(outputDir, "🌅 Tomorrow Plan.html");
  assert.ok(fs.existsSync(planPath), `Plan was not written to ${planPath}`);
  const planHtml = fs.readFileSync(planPath, "utf-8");
  assert.match(planHtml, /Passport/);
  assert.match(planHtml, /Charger/);

  assert.deepEqual(pageErrors, []);
  await page.close();
});
