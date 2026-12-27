const assert = require("node:assert/strict");
const { test } = require("node:test");
const { setupRealServerBrowserTest } = require("./real_server.cjs");

// Issue #179: a Flex can never be placed where it does not fit. The real
// server refuses the request and names the next free start; the page must
// show the reason and place there with one click.
const env = setupRealServerBrowserTest();

test("a refused placement against the real server shows the reason and places at the offered time with one click", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));

  await page.goto(baseUrl);
  await page.locator("#stamp-flex").waitFor();

  await page.locator("#stamp-flex").click();
  await page.locator("#add-flex [name=name]").fill("Deep work");
  await page.locator("#add-flex [name=duration_minutes]").fill("90");
  await page.locator("#add-flex button[type=submit]").click();
  await page.getByText("Deep work", { exact: true }).waitFor();

  // Default bounds here are wake 06:30, sleep 23:00. A 90-minute Flex
  // started at 22:00 would run past sleep and must be refused.
  await page.locator("[data-place]").click();
  await page.locator("#place-flex [name=start]").fill("22:00");
  await page.locator("#place-flex button[type=submit]").click();

  const error = page.locator("#sheet .field-error");
  await error.waitFor({ state: "visible" });
  assert.equal(await error.textContent(), "'Deep work' would run past sleep (23:00).");

  const fixButton = page.locator("#sheet .field-error-fix");
  await fixButton.waitFor({ state: "visible" });
  assert.equal(await fixButton.textContent(), "Place at 06:30");

  const placeResponse = page.waitForResponse(res => res.url().endsWith("/api/place"));
  await fixButton.click();
  const response = await placeResponse;
  assert.equal(response.status(), 200);

  // The refusal closes nothing until the fix is applied; the fix places
  // the Flex and closes the sheet.
  await page.locator("#sheet form").waitFor({ state: "detached" });
  await page.getByText("06:30", { exact: false }).first().waitFor();

  assert.deepEqual(pageErrors, []);
  await page.close();
});
