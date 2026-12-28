const assert = require("node:assert/strict");
const { test } = require("node:test");
const { setupRealServerBrowserTest, addAnchor } = require("./real_server.cjs");

const env = setupRealServerBrowserTest();

// Pins issue #181: no list before the first Submit attempt, a lasting titled
// list afterwards, each entry going to its item, and nothing left at zero.
test("a blocked Submit shows a lasting, shrinking blocker list that disappears at zero", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));

  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  await addAnchor(page, { name: "Gym", start: "07:00", duration: 60 });
  await addAnchor(page, { name: "Call", start: "07:30", duration: 30 });
  await page.locator("#stamp-draft").click();
  await page.locator("#add-draft [name=name]").fill("Call dentist");
  await page.locator("#add-draft button[type=submit]").click();
  await page.locator(".draft-chip").waitFor();

  // No list before the first Submit attempt (user story 25).
  assert.equal(await page.locator("#blockers").isHidden(), true);

  await page.locator("#submit").click();

  const blockers = page.locator("#blockers");
  await blockers.waitFor();
  assert.match(await page.locator("#blockers-title").innerText(), /2 things left to resolve/);

  // A Draft's entry names every way out of it (user story 29).
  const draftEntry = page.locator("#blockers-list button", { hasText: "Call dentist" });
  assert.match(await draftEntry.innerText(), /Anchor, Flex or To-do, or Drop it/);

  // Rail conflicts turn red once Submit has been blocked.
  const gym = page.locator('[data-kind="anchor"]', { hasText: "Gym" });
  assert.equal(await gym.evaluate(el => el.classList.contains("blocked")), true);
  assert.equal(
    await gym.locator(".conflict-label").evaluate(el => el.classList.contains("blocked")),
    true
  );

  // Each entry scrolls to and focuses its item, on the rail and off it.
  await draftEntry.click();
  assert.equal(
    await page.locator(".draft-chip").evaluate(el => el === document.activeElement),
    true
  );
  await page.locator("#blockers-list button", { hasText: "Gym" }).click();
  assert.equal(await gym.evaluate(el => el === document.activeElement), true);

  // The list shrinks as things are resolved (user story 24).
  await page.locator(".draft-chip [data-drop-draft]").click();
  await page.waitForFunction(
    () => document.getElementById("blockers-title").textContent.includes("1 thing left")
  );

  // Resolving the last one empties the list, and it disappears.
  await page.locator('[data-kind="anchor"]', { hasText: "Call" }).click();
  await page.locator("#edit-activity [name=start]").fill("08:30");
  await page.locator("#edit-activity button[type=submit]").click();
  await blockers.waitFor({ state: "hidden" });

  assert.deepEqual(pageErrors, []);
  await page.close();
});

// An unplaced Flex is not drawn on the rail, so its entry has to reach into
// the tray; issue #181 asks every entry to go to its item, wherever it sits.
test("a blocker entry for an unplaced Flex focuses its chip in the tray", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();

  await page.goto(baseUrl);
  await page.locator("#stamp-flex").click();
  await page.locator("#add-flex [name=name]").fill("Sauna");
  await page.locator("#add-flex [name=duration_minutes]").fill("30");
  await page.locator("#add-flex button[type=submit]").click();
  await page.locator(".flex-chip").waitFor();

  await page.locator("#submit").click();
  await page.locator("#blockers").waitFor();

  await page.locator("#blockers-list button", { hasText: "Sauna" }).click();
  assert.equal(
    await page.locator(".flex-chip").evaluate(el => el === document.activeElement),
    true
  );

  await page.close();
});
