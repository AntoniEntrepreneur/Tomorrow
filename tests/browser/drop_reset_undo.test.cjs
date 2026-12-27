const assert = require("node:assert/strict");
const { test } = require("node:test");
const { setupRealServerBrowserTest } = require("./real_server.cjs");

const env = setupRealServerBrowserTest();

test("Drop and Reset show a toast naming what happened, and Undo restores the item", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));

  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  // Add an Anchor, then Drop it from its edit form.
  await page.locator("#stamp-anchor").click();
  await page.locator("#add-anchor [name=name]").fill("Standup");
  await page.locator("#add-anchor [name=start]").fill("08:00");
  await page.locator("#add-anchor [name=duration_minutes]").fill("30");
  await page.locator("#add-anchor button[type=submit]").click();
  const anchorBlock = page.locator('[data-kind="anchor"]', { hasText: "Standup" });
  await anchorBlock.waitFor();

  await anchorBlock.click();
  await page.locator("#edit-activity [data-drop-activity]").click();
  await anchorBlock.waitFor({ state: "detached" });

  const toast = page.locator("#toast");
  const toastMessage = page.locator("#toast .toast-message");
  const toastAction = page.locator("#toast .toast-action");
  await toast.waitFor({ state: "visible" });
  assert.equal(await toastMessage.textContent(), "Dropped \u201CStandup\u201D");
  assert.equal(await toastAction.textContent(), "Undo");

  await toastAction.click();
  await toast.waitFor({ state: "hidden" });
  await anchorBlock.waitFor();

  // Add a Flex, then Drop it from the unplaced tray.
  await page.locator("#stamp-flex").click();
  await page.locator("#add-flex [name=name]").fill("Walk");
  await page.locator("#add-flex [name=duration_minutes]").fill("30");
  await page.locator("#add-flex button[type=submit]").click();
  const flexChip = page.locator(".flex-chip", { hasText: "Walk" });
  await flexChip.waitFor();

  await flexChip.locator("[data-drop]").click();
  await flexChip.waitFor({ state: "detached" });
  await toast.waitFor({ state: "visible" });
  assert.equal(await toastMessage.textContent(), "Dropped \u201CWalk\u201D");

  await toastAction.click();
  await toast.waitFor({ state: "hidden" });
  await page.locator(".flex-chip", { hasText: "Walk" }).waitFor();

  // Reset wipes the Session; Undo brings the Anchor and Flex back.
  await page.locator("#reset").click();
  await anchorBlock.waitFor({ state: "detached" });
  await page.locator(".flex-chip", { hasText: "Walk" }).waitFor({ state: "detached" });
  await toast.waitFor({ state: "visible" });
  assert.equal(await toastMessage.textContent(), "Session reset");

  await toastAction.click();
  await toast.waitFor({ state: "hidden" });
  await anchorBlock.waitFor();
  await page.locator(".flex-chip", { hasText: "Walk" }).waitFor();

  assert.deepEqual(pageErrors, []);
  await page.close();
});
