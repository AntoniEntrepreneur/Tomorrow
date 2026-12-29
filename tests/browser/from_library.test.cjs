const assert = require("node:assert/strict");
const { test } = require("node:test");
const { launchBrowser } = require("./helpers.cjs");
const { startRealServer, stopRealServer, addAnchor } = require("./real_server.cjs");

async function saveActivityTemplate(page, baseUrl, payload) {
  const response = await page.request.post(`${baseUrl}/api/library/activity-template`, {
    data: { action: "save", ...payload },
  });
  assert.equal(response.ok(), true);
}

async function saveDayTemplate(page, baseUrl, payload) {
  const response = await page.request.post(`${baseUrl}/api/library/day-template`, {
    data: { action: "save", ...payload },
  });
  assert.equal(response.ok(), true);
}

// Each test seeds the Library and starts its own server so an owner-added
// item from one test can't leak into another's "blank Session" assumption.
async function withSession(run) {
  const browser = await launchBrowser();
  const server = await startRealServer();
  try {
    const page = await browser.newPage();
    const pageErrors = [];
    page.on("pageerror", error => pageErrors.push(error.message));
    await run({ page, baseUrl: server.baseUrl, pageErrors });
    assert.deepEqual(pageErrors, []);
  } finally {
    await browser.close();
    await stopRealServer(server);
  }
}

test("An Activity Template can be added from the picker without leaving the Session", async () => {
  await withSession(async ({ page, baseUrl }) => {
    await saveActivityTemplate(page, baseUrl, { name: "Stretch", duration_minutes: 20 });

    await page.goto(baseUrl);
    await page.locator("#stamp-anchor").waitFor();

    await page.locator("#stamp-library").click();
    const dialog = page.locator("#library-picker");
    await dialog.waitFor();
    assert.equal(await dialog.evaluate(el => el.tagName), "DIALOG");
    assert.equal(await dialog.evaluate(el => el.open), true);

    const row = dialog.locator(".library-row", { hasText: "Stretch" });
    await row.waitFor();
    const insertResponse = page.waitForResponse(res => res.url().endsWith("/api/activity-template/insert"));
    await row.getByRole("button", { name: "Add" }).click();
    await insertResponse;

    // Adding closes the picker and stays on the Session.
    assert.equal(await dialog.evaluate(el => el.open), false);
    await page.locator("#tray").getByText("Stretch").waitFor();
    assert.equal(page.url(), `${baseUrl}/`);
  });
});

test("Any Day Template can be applied from the picker, not only the weekday offer", async () => {
  await withSession(async ({ page, baseUrl }) => {
    // The fixed clock in real_server.cjs is a Monday; this Day Template names a
    // different weekday, so applying it proves the picker is not limited to
    // the weekday auto-offer.
    await saveDayTemplate(page, baseUrl, {
      name: "Friday Night",
      weekday: "friday",
      flexes: [{ name: "Movie", duration: 90 }],
    });

    await page.goto(baseUrl);
    await page.locator("#stamp-anchor").waitFor();

    await page.locator("#stamp-library").click();
    const dialog = page.locator("#library-picker");
    const row = dialog.locator(".library-row", { hasText: "Friday Night" });
    await row.waitFor();
    const applyResponse = page.waitForResponse(res => res.url().endsWith("/api/template"));
    await row.getByRole("button", { name: "Apply" }).click();
    await applyResponse;

    assert.equal(await dialog.evaluate(el => el.open), false);
    await page.locator("text=Movie").waitFor();
  });
});

test("Day Templates are disabled in the picker with the reason once the owner has added items", async () => {
  await withSession(async ({ page, baseUrl }) => {
    await saveDayTemplate(page, baseUrl, { name: "Weekend", flexes: [{ name: "Relax", duration: 30 }] });

    await page.goto(baseUrl);
    await addAnchor(page, { name: "Doctor", start: "09:00", duration: 30 });

    await page.locator("#stamp-library").click();
    const dialog = page.locator("#library-picker");
    const reason = dialog.locator("#library-day-reason");
    await reason.waitFor();
    assert.match(await reason.textContent(), /already added items/);

    const row = dialog.locator(".library-row", { hasText: "Weekend" });
    await row.waitFor();
    const applyButton = row.getByRole("button", { name: "Apply" });
    assert.equal(await applyButton.isDisabled(), true);
  });
});
