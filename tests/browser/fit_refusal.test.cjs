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

  // Issue #190: the Gap picker only ever offers Starts and Ends that
  // already fit, so the one remaining way to see a refusal from the
  // browser is a race -- another change lands between opening the picker
  // and clicking its (now stale) action. Click the one Gap with nothing
  // armed to open the picker on "Deep work".
  await page.locator('[data-kind="gap"]').first().click();
  const startButton = page.locator('#sheet [data-place-at][data-placement="start"]').first();
  await startButton.waitFor();
  const deepWorkId = await startButton.getAttribute("data-place-at");
  const gapStart = await startButton.getAttribute("data-start");

  // Default bounds here are wake 06:30, sleep 23:00. Land a second Flex,
  // behind the picker's back, right where "At start" is about to place
  // Deep work -- leaving only a slice near sleep still free.
  await page.evaluate(async gapStart => {
    const addResponse = await fetch("/api/add", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind: "flex", name: "Big Block", duration_minutes: 800 })
    });
    const added = await addResponse.json();
    const bigBlock = added.flexes.find(item => item.name === "Big Block");
    await fetch("/api/place", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: bigBlock.id, start: gapStart })
    });
  }, gapStart);

  await startButton.click();

  // The Gap picker is a native modal dialog, so a toast raised behind it
  // would be inert; the error and its fix land inside the sheet instead,
  // even though the picker has no <form> (issue #190).
  const error = page.locator("#sheet .field-error");
  await error.waitFor({ state: "visible" });
  assert.equal(await error.textContent(), "'Deep work' overlaps Flex 'Big Block' (06:30\u201319:50).");
  // Issue #193, acceptance: refusals are announced. The message appears
  // inside the sheet the planner is already in, so nothing else speaks it.
  assert.equal(await error.getAttribute("role"), "alert");

  const fixButton = page.locator("#sheet .field-error-fix");
  await fixButton.waitFor({ state: "visible" });
  assert.equal(await fixButton.textContent(), "Place at 19:50");

  const placeResponse = page.waitForResponse(res => res.url().endsWith("/api/place"));
  await fixButton.click();
  const response = await placeResponse;
  assert.equal(response.status(), 200);

  // The fix places the Flex and closes the picker.
  await page.locator("#sheet-backdrop.open").waitFor({ state: "detached" });
  await page.getByText("19:50", { exact: false }).first().waitFor();

  // Issue #193, acceptance: placement is announced. The rail just redraws,
  // so the live region is the only thing that says where the Flex landed.
  await page.waitForFunction(
    expected => document.getElementById("announcer").textContent === expected,
    "Placed Deep work at 19:50."
  );

  assert.deepEqual(pageErrors, []);
  await page.close();
});
