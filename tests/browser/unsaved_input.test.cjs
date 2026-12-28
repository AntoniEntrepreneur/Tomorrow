const assert = require("node:assert/strict");
const { test } = require("node:test");
const { setupBrowserTest, sessionView } = require("./helpers.cjs");

const env = setupBrowserTest();

function routeSession(page, getCurrent, onPost) {
  return page.route("**/api/**", async route => {
    const request = route.request();
    const url = new URL(request.url());
    const body = request.postDataJSON() || {};
    if (request.method() === "GET" && url.pathname === "/api/session") {
      await route.fulfill({ json: getCurrent() });
      return;
    }
    if (onPost && (await onPost(route, request, url, body))) return;
    await route.fulfill({ json: getCurrent() });
  });
}

// Stories 14-15: Esc keeps typed input, and reopening the same item restores
// it with a visible "Unsaved changes" note and a Discard action; the item is
// marked wherever it is drawn.
test("Esc keeps an Anchor edit, reopening restores it with an Unsaved changes note, and the item is marked", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  const current = sessionView();
  await routeSession(page, () => current);

  await page.goto(baseUrl);
  await page.locator('[data-id="anchor-1"]').click();
  await page.locator("#edit-activity").waitFor();
  await page.locator('#edit-activity [name="name"]').fill("Late work, revised");
  await page.keyboard.press("Escape");
  await page.locator("#edit-activity").waitFor({ state: "detached" });

  assert.equal(
    await page.locator('[data-id="anchor-1"].has-unsaved').count(),
    1,
    "the Anchor is marked on the rail as having unsaved input"
  );

  await page.locator('[data-id="anchor-1"]').click();
  await page.locator("#edit-activity").waitFor();
  assert.equal(
    await page.locator('#edit-activity [name="name"]').inputValue(),
    "Late work, revised",
    "reopening restores the kept input"
  );
  await page.getByText("Unsaved changes", { exact: true }).waitFor();
  const discard = page.locator('#edit-activity [data-discard-unsaved]');
  await discard.waitFor();

  await discard.click();
  assert.equal(
    await page.locator('#edit-activity [name="name"]').inputValue(),
    "Late work",
    "Discard restores the original value"
  );
  assert.equal(await page.getByText("Unsaved changes", { exact: true }).count(), 0);

  await page.locator('#edit-activity [data-close]').click();
  await page.locator("#edit-activity").waitFor({ state: "detached" });
  assert.equal(
    await page.locator('[data-id="anchor-1"].has-unsaved').count(),
    0,
    "Discard clears the mark"
  );

  await page.close();
});

// Story 14: opening a different item keeps the first item's unsaved input.
test("opening another item keeps the first item's unsaved input", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  const current = sessionView();
  await routeSession(page, () => current);

  await page.goto(baseUrl);
  await page.locator('[data-id="anchor-1"]').click();
  await page.locator("#edit-activity").waitFor();
  await page.locator('#edit-activity [name="name"]').fill("Late work, revised");

  await page.locator('[data-id="anchor-2"]').click();
  await page.locator('#edit-activity[data-id="anchor-2"]').waitFor();

  assert.equal(
    await page.locator('[data-id="anchor-1"].has-unsaved').count(),
    1,
    "switching to a different item's form kept the first item's unsaved input"
  );

  await page.close();
});

// Story 16: saving clears the unsaved record.
test("saving an edited Anchor clears its unsaved mark", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  let current = sessionView();
  await routeSession(page, () => current, async (route, request, url, body) => {
    if (request.method() === "POST" && url.pathname === "/api/edit" && body.kind === "anchor") {
      current = {
        ...current,
        anchors: current.anchors.map(item => item.id === body.id ? { ...item, name: body.name } : item)
      };
      await route.fulfill({ json: current });
      return true;
    }
    return false;
  });

  await page.goto(baseUrl);
  await page.locator('[data-id="anchor-1"]').click();
  await page.locator("#edit-activity").waitFor();
  await page.locator('#edit-activity [name="name"]').fill("Late work, revised");
  await page.locator('#edit-activity button[type="submit"]').click();
  await page.locator("#edit-activity").waitFor({ state: "detached" });

  await page.getByText("Late work, revised", { exact: false }).first().waitFor();
  assert.equal(
    await page.locator('[data-id="anchor-1"].has-unsaved').count(),
    0,
    "a saved edit is no longer marked unsaved"
  );

  await page.close();
});

// Story 17: Submit with unsaved input never submits; it opens that form.
test("Submit with unsaved input opens that item's form instead of submitting", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  const current = sessionView();
  let submitCalled = false;
  await routeSession(page, () => current, async (route, request, url) => {
    if (request.method() === "POST" && url.pathname === "/api/submit") {
      submitCalled = true;
      await route.fulfill({ json: current });
      return true;
    }
    return false;
  });

  await page.goto(baseUrl);
  await page.locator('[data-id="anchor-1"]').click();
  await page.locator("#edit-activity").waitFor();
  await page.locator('#edit-activity [name="name"]').fill("Late work, revised");
  await page.keyboard.press("Escape");
  await page.locator("#edit-activity").waitFor({ state: "detached" });

  await page.locator("#submit").click();
  await page.locator("#edit-activity").waitFor();
  assert.equal(
    await page.locator('#edit-activity [name="name"]').inputValue(),
    "Late work, revised",
    "Submit reopened the form with the unsaved edit still there"
  );
  assert.equal(submitCalled, false, "Submit never reached the server while input was unsaved");

  await page.close();
});

// Story 16: a save clears the mark as it happens, not at some later redraw --
// the case the save path gets wrong if it forgets the record after rendering.
test("saving input that was kept and reopened clears the mark and lets Submit through", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  let current = sessionView();
  let submitCalled = false;
  await routeSession(page, () => current, async (route, request, url, body) => {
    if (request.method() === "POST" && url.pathname === "/api/edit" && body.kind === "anchor") {
      current = {
        ...current,
        anchors: current.anchors.map(item => item.id === body.id ? { ...item, name: body.name } : item)
      };
      await route.fulfill({ json: current });
      return true;
    }
    if (request.method() === "POST" && url.pathname === "/api/submit") {
      submitCalled = true;
      await route.fulfill({ json: {} });
      return true;
    }
    return false;
  });

  await page.goto(baseUrl);
  await page.locator('[data-id="anchor-1"]').click();
  await page.locator("#edit-activity").waitFor();
  await page.locator('#edit-activity [name="name"]').fill("Late work, revised");
  await page.keyboard.press("Escape");
  await page.locator("#edit-activity").waitFor({ state: "detached" });

  await page.locator('[data-id="anchor-1"]').click();
  await page.getByText("Unsaved changes", { exact: true }).waitFor();
  await page.locator('#edit-activity button[type="submit"]').click();
  await page.locator("#edit-activity").waitFor({ state: "detached" });

  assert.equal(
    await page.locator(".has-unsaved").count(),
    0,
    "the save cleared the mark without waiting for a later render"
  );

  await page.locator("#submit").click();
  await page.waitForFunction(() => document.querySelector("#submit").textContent !== "Submit");
  assert.equal(submitCalled, true, "nothing was left unsaved to stop Submit");

  await page.close();
});

// Regression: an item keeps its id when its Type is converted, so the save
// that converts it must clear the record kept for it. Keyed by Type instead,
// the record would outlive the Anchor it named and block Submit with a form
// that can no longer be opened.
test("converting an item's Type on save clears input kept for it before the conversion", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  let current = sessionView();
  let submitCalled = false;
  await routeSession(page, () => current, async (route, request, url, body) => {
    if (request.method() === "POST" && url.pathname === "/api/edit" && body.kind === "flex") {
      const anchor = current.anchors.find(item => item.id === body.id);
      current = {
        ...current,
        anchors: current.anchors.filter(item => item.id !== body.id),
        flexes: [...current.flexes, { ...anchor, name: body.name, duration_minutes: body.duration_minutes }]
      };
      await route.fulfill({ json: current });
      return true;
    }
    if (request.method() === "POST" && url.pathname === "/api/submit") {
      submitCalled = true;
      await route.fulfill({ json: {} });
      return true;
    }
    return false;
  });

  await page.goto(baseUrl);
  await page.locator('[data-id="anchor-1"]').click();
  await page.locator("#edit-activity").waitFor();
  await page.locator('#edit-activity select[name="kind"]').selectOption("flex");
  await page.keyboard.press("Escape");
  await page.locator("#edit-activity").waitFor({ state: "detached" });

  await page.locator('[data-id="anchor-1"]').click();
  await page.getByText("Unsaved changes", { exact: true }).waitFor();
  assert.equal(
    await page.locator('#edit-activity select[name="kind"]').inputValue(),
    "flex",
    "reopening restored the Type the planner had chosen"
  );
  await page.locator('#edit-activity button[type="submit"]').click();
  await page.locator("#edit-activity").waitFor({ state: "detached" });

  assert.equal(await page.locator(".has-unsaved").count(), 0, "the converted item is no longer marked");

  await page.locator("#submit").click();
  await page.waitForFunction(() => document.querySelector("#submit").textContent !== "Submit");
  assert.equal(submitCalled, true, "the record did not outlive the Anchor it was kept for");

  await page.close();
});
