const assert = require("node:assert/strict");
const { test } = require("node:test");
const { setupBrowserTest, sessionView } = require("./helpers.cjs");

const env = setupBrowserTest();

function routeSession(page, getCurrent, setCurrent, extra) {
  return page.route("**/api/**", async route => {
    const request = route.request();
    const url = new URL(request.url());
    const body = request.postDataJSON() || {};
    if (request.method() === "GET" && url.pathname === "/api/session") {
      await route.fulfill({ json: getCurrent() });
      return;
    }
    if (extra && (await extra(route, request, url, body))) return;
    await route.fulfill({ json: getCurrent() });
  });
}

// Story 40: the add/edit form sits beside the day; the rail stays visible,
// never covered, while a form is open on a wide screen.
test("on a wide screen the Anchor form opens beside the day, inline in the right column, with the rail still visible", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  let current = sessionView();
  await routeSession(page, () => current);

  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").click();
  await page.locator("#add-anchor").waitFor();

  // The sheet content lives in #form-host, not the modal dialog.
  assert.equal(
    await page.locator("#form-host #add-anchor").count(),
    1,
    "the open form is inside #form-host, beside the day"
  );
  assert.equal(
    await page.locator("#sheet-backdrop").evaluate(el => el.open),
    false,
    "the native dialog never opens for a form at 1080px and up"
  );

  const rail = await page.locator("#rail").boundingBox();
  const formHost = await page.locator("#form-host").boundingBox();
  assert.ok(rail && rail.width > 0 && rail.height > 0, "the rail still has a visible box");
  assert.ok(
    formHost.x >= rail.x + rail.width,
    "the form host sits to the right of the rail, never covering it"
  );

  await page.close();
});

// Story 37/40 variant: below 1080px the same form opens as a native modal
// dialog instead of beside the day.
test("below 1080px the Anchor form opens as a native modal dialog", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 900, height: 700 });
  let current = sessionView();
  await routeSession(page, () => current);

  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").click();
  await page.locator("#add-anchor").waitFor();

  assert.equal(
    await page.locator("#sheet-backdrop #add-anchor").count(),
    1,
    "below 1080px the form lives inside the dialog"
  );
  assert.equal(
    await page.locator("#sheet-backdrop").evaluate(el => el.open),
    true,
    "the dialog is a native open modal"
  );
  assert.equal(await page.locator("#form-host").isHidden(), true);

  await page.close();
});

// Placing Flex: the Gap picker is a native modal dialog at every width,
// unlike the add/edit forms (user stories 40 and the #186 acceptance
// criterion "Pickers are native modal dialogs at every width").
for (const width of [1440, 900]) {
  test(`at ${width}px wide the Place-into-Gap picker is a native modal dialog`, async () => {
    const { browser, baseUrl } = env;
    const page = await browser.newPage();
    await page.setViewportSize({ width, height: 900 });
    let current = {
      ...sessionView(),
      flexes: [{ id: "flex-1", name: "Deep Work", duration_minutes: 60, start: null }]
    };
    await routeSession(page, () => current);

    await page.goto(baseUrl);
    const gap = page.locator('[data-kind="gap"]').first();
    await gap.waitFor();
    const gapBox = await gap.boundingBox();
    await gap.click({ position: { x: gapBox.width / 2, y: gapBox.height * 0.25 } });

    await page.locator("#sheet h2", { hasText: "Place into this Gap" }).waitFor();
    assert.equal(
      await page.locator("#sheet-backdrop").evaluate(el => el.open),
      true,
      `the picker dialog is a native open modal at ${width}px`
    );
    assert.equal(
      await page.locator("#sheet-backdrop [data-place-at]").count() > 0,
      true,
      "the picker's content lives inside the dialog"
    );

    await page.close();
  });
}

// Story 44: Draft and To-do forms stay open and empty after Enter, ready
// for the next item; Anchor and Flex close after saving (#186 acceptance).
test("Draft and To-do forms stay open and empty after submit; Anchor and Flex close", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  let current = sessionView();
  current.drafts = [];
  let nextId = 1;
  await routeSession(page, () => current, null, async (route, request, url, body) => {
    if (request.method() === "POST" && url.pathname === "/api/add") {
      const id = "new-" + nextId++;
      if (body.kind === "draft") current.drafts = [...current.drafts, { id, name: body.name }];
      if (body.kind === "todo") current.todos = [...current.todos, { id, name: body.name, note: body.note || "" }];
      if (body.kind === "anchor") current.anchors = [...current.anchors, { id, name: body.name, start: body.start, duration_minutes: body.duration_minutes }];
      if (body.kind === "flex") current.flexes = [...current.flexes, { id, name: body.name, duration_minutes: body.duration_minutes, start: null }];
      await route.fulfill({ json: current });
      return true;
    }
    return false;
  });

  await page.goto(baseUrl);

  // Draft: stays open and empty, ready for the next capture.
  await page.locator("#stamp-draft").click();
  await page.locator("#add-draft").waitFor();
  await page.locator('#add-draft [name="name"]').fill("Call the vet");
  await page.locator('#add-draft button[type="submit"]').click();
  await page.getByText("Call the vet", { exact: true }).waitFor();
  await page.locator("#add-draft").waitFor();
  assert.equal(await page.locator('#add-draft [name="name"]').inputValue(), "", "the Draft form is empty, ready for the next one");

  await page.locator('#add-draft [data-close]').click();
  await page.locator("#add-draft").waitFor({ state: "detached" });

  // To-do: stays open and empty.
  await page.locator("#stamp-todo").click();
  await page.locator("#add-todo").waitFor();
  await page.locator('#add-todo [name="name"]').fill("Buy milk");
  await page.locator('#add-todo button[type="submit"]').click();
  await page.getByText("Buy milk", { exact: true }).waitFor();
  await page.locator("#add-todo").waitFor();
  assert.equal(await page.locator('#add-todo [name="name"]').inputValue(), "", "the To-do form is empty, ready for the next one");

  await page.locator('#add-todo [data-close]').click();
  await page.locator("#add-todo").waitFor({ state: "detached" });

  // Anchor: closes after saving.
  await page.locator("#stamp-anchor").click();
  await page.locator("#add-anchor").waitFor();
  await page.locator('#add-anchor [name="name"]').fill("Standup");
  await page.locator('#add-anchor [name="start"]').fill("09:00");
  await page.locator('#add-anchor [name="duration_minutes"]').fill("30");
  await page.locator('#add-anchor button[type="submit"]').click();
  await page.locator("#add-anchor").waitFor({ state: "detached" });

  // Flex: closes after saving.
  await page.locator("#stamp-flex").click();
  await page.locator("#add-flex").waitFor();
  await page.locator('#add-flex [name="name"]').fill("Gym");
  await page.locator('#add-flex [name="duration_minutes"]').fill("45");
  await page.locator('#add-flex button[type="submit"]').click();
  await page.locator("#add-flex").waitFor({ state: "detached" });

  await page.close();
});

// #186 acceptance: Start, duration and end share one row at full opacity;
// time inputs use the dark color scheme; developer wording about ids is gone.
test("the add-Anchor form shares Start, duration and end in one full-opacity row with dark time inputs, and drops developer id wording", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  let current = sessionView();
  current.drafts = [{ id: "draft-1", name: "Tax return" }];
  await routeSession(page, () => current);

  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").click();
  await page.locator("#add-anchor").waitFor();

  const row = page.locator("#add-anchor .row").first();
  const fieldCount = await row.locator("input").count();
  assert.equal(fieldCount, 3, "Start, duration and end are three fields in one row");
  const boxes = await row.locator("label").evaluateAll(els => els.map(el => el.getBoundingClientRect().top));
  assert.ok(boxes.every(top => Math.abs(top - boxes[0]) < 2), "all three fields sit on the same row");
  assert.equal(await row.evaluate(el => getComputedStyle(el).opacity), "1", "the row is at full opacity");
  for (const top of await row.locator(".timing-field").evaluateAll(els => els.map(el => getComputedStyle(el).opacity))) {
    assert.equal(top, "1", "no field in the row is dimmed");
  }
  assert.equal(
    await page.locator('#add-anchor input[name="start"]').evaluate(el => getComputedStyle(el).colorScheme),
    "dark",
    "the Start time input uses the dark color scheme"
  );

  await page.locator('#add-anchor [data-close]').click();
  await page.locator("#add-anchor").waitFor({ state: "detached" });

  // The Promote-Draft form no longer mentions ids.
  await page.locator('[data-promote="draft-1"]').click();
  await page.locator("#promote-draft").waitFor();
  const bodyText = await page.locator("#sheet").textContent();
  assert.doesNotMatch(bodyText.toLowerCase(), /\bid\b/, "the Promote form says nothing about ids");

  await page.close();
});
