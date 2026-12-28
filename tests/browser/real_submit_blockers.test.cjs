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

test("a blocked Submit shows a lasting, shrinking blocker list that disappears at zero", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));

  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  await addAnchor(page, { name: "Gym", start: "07:00", duration: 60 });
  await addAnchor(page, { name: "Call", start: "07:30", duration: 30 });

  // No list before the first Submit attempt (user story 25).
  assert.equal(await page.locator("#blockers").isHidden(), true);

  await page.locator("#submit").click();

  const blockers = page.locator("#blockers");
  await blockers.waitFor();
  assert.match(await page.locator("#blockers-title").innerText(), /1 thing left to resolve/);

  // Rail conflicts turn red once Submit has been blocked.
  const gym = page.locator('[data-kind="anchor"]', { hasText: "Gym" });
  assert.equal(await gym.evaluate(el => el.classList.contains("blocked")), true);
  assert.equal(
    await gym.locator(".conflict-label").evaluate(el => el.classList.contains("blocked")),
    true
  );

  // Clicking the entry scrolls to and focuses the clashing Anchor.
  await page.locator("#blockers-list button", { hasText: "Gym" }).click();
  await assert.doesNotReject(
    page.locator('[data-kind="anchor"]', { hasText: "Gym" }).evaluate(el => {
      if (document.activeElement !== el) throw new Error("Gym block was not focused");
    })
  );

  // Resolving the overlap shrinks the list to zero, and it disappears.
  await page.locator('[data-kind="anchor"]', { hasText: "Call" }).click();
  await page.locator("#edit-activity [name=start]").fill("08:30");
  await page.locator("#edit-activity button[type=submit]").click();
  await blockers.waitFor({ state: "hidden" });

  assert.deepEqual(pageErrors, []);
  await page.close();
});
