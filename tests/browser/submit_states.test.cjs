const assert = require("node:assert/strict");
const { test } = require("node:test");
const { setupBrowserTest, sessionView } = require("./helpers.cjs");

const env = setupBrowserTest();

test("a network failure on Submit shows a lasting message with a Retry that keeps input and then succeeds", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  const current = sessionView();
  current.blockers = [];
  let submitAttempts = 0;

  await page.route("**/api/**", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() === "GET" && url.pathname === "/api/session") {
      await route.fulfill({ json: current });
      return;
    }
    if (request.method() === "POST" && url.pathname === "/api/submit") {
      submitAttempts += 1;
      if (submitAttempts === 1) {
        await route.abort("connectionrefused");
        return;
      }
      await route.fulfill({ json: { ok: true, path: "/tmp/plan.html" } });
      return;
    }
    await route.continue();
  });

  await page.goto(baseUrl);
  await page.locator("#submit").waitFor();

  await page.locator("#submit").click();
  await page.locator("#server-down").waitFor();
  assert.match(await page.locator("#server-down").textContent(), /Session server isn't running/);
  assert.match(await page.locator("#server-down").textContent(), /uv run tomorrow/);

  // The Session underneath is untouched: the Draft typed before Submit is still there.
  assert.equal(await page.locator("text=Therapy 8:30").isVisible(), true);

  await page.locator("#server-down-retry").click();
  await page.locator("#closing-state").waitFor();
  assert.equal(submitAttempts, 2);
  assert.equal(await page.locator("#server-down").isHidden(), true);

  await page.close();
});

test("while submitting, the button reads Writing Plan… and cannot be pressed again", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  const current = sessionView();
  current.blockers = [];
  let submitCalls = 0;

  await page.route("**/api/**", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() === "GET" && url.pathname === "/api/session") {
      await route.fulfill({ json: current });
      return;
    }
    if (request.method() === "POST" && url.pathname === "/api/submit") {
      submitCalls += 1;
      await new Promise(resolve => setTimeout(resolve, 300));
      await route.fulfill({ json: { ok: true, path: "/tmp/plan.html" } });
      return;
    }
    await route.continue();
  });

  await page.goto(baseUrl);
  await page.locator("#submit").waitFor();

  await page.locator("#submit").click();
  await assert.rejects(
    page.locator("#submit").click({ timeout: 200 }),
    /disabled|not enabled/
  );
  assert.equal(await page.locator("#submit").textContent(), "Writing Plan…");

  await page.locator("#closing-state").waitFor();
  assert.equal(submitCalls, 1, "a click while submitting must not fire a second request");

  await page.close();
});
