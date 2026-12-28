const assert = require("node:assert/strict");
const { test } = require("node:test");
const { setupBrowserTest, sessionView } = require("./helpers.cjs");

const env = setupBrowserTest();

function routeSession(page, current) {
  return page.route("**/api/**", async route => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/library") {
      await route.fulfill({ json: { activity_templates: [], day_templates: [] } });
      return;
    }
    await route.fulfill({ json: current });
  });
}

// Issue #193, acceptance: single letters are ignored in inputs, text areas,
// selects, editable content and open dialogs (stories 16, 58).
test("single-letter shortcuts are ignored in a select, in editable content, and in an open dialog", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  await page.route("**/api/**", async route => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/template") {
      await route.fulfill({
        json: {
          name: "New Template",
          weekday: "",
          bounds: { wake: "07:00", sleep: "23:00" },
          anchors: [],
          flexes: [],
          activity_templates: [],
          daily_activities: [],
          checklists: []
        }
      });
      return;
    }
    if (url.pathname === "/api/library") {
      await route.fulfill({ json: { activity_templates: [], day_templates: [] } });
      return;
    }
    await route.fulfill({ json: sessionView() });
  });

  await page.goto(baseUrl + "/?template=new");
  await page.locator("#template-editor").waitFor({ state: "visible" });

  // A weekday <select> sits outside the add/edit form host, so typing "f"
  // in it was the critique's F16: it used to hijack the shortcut.
  await page.locator('#template-editor [name=weekday]').focus();
  await page.keyboard.press("f");
  assert.equal(await page.locator("#sheet form").count(), 0, "typing in a select did not open the add-Flex form");

  // A contenteditable region, even one the app does not itself render, must
  // not let a stray letter leak through as a shortcut either.
  await page.evaluate(() => {
    const div = document.createElement("div");
    div.id = "scratch-editable";
    div.contentEditable = "true";
    div.tabIndex = 0;
    document.body.appendChild(div);
    div.focus();
  });
  await page.keyboard.press("a");
  assert.equal(await page.locator("#sheet form").count(), 0, "typing in editable content did not open the add-Anchor form");

  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  // The Library picker is a <dialog>; a letter typed while it is open and
  // nothing inside it is focused must still be ignored.
  await page.locator("#stamp-library").click();
  await page.locator("#library-picker[open]").waitFor();
  await page.keyboard.press("d");
  assert.equal(await page.locator("#sheet form").count(), 0, "typing while the Library picker is open did not open the add-Draft form");

  assert.deepEqual(pageErrors, []);
  await page.close();
});

// Issue #193, acceptance: Esc closes an open dialog, then the form, then
// disarms (story 57) -- one layer per press.
test("Esc closes the Library picker, then the open form, then disarms an armed Flex", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  await routeSession(page, {
    ...sessionView(),
    anchors: [{ id: "anchor-1", name: "Morning Meeting", start: "08:00", duration_minutes: 60, checklist: null }],
    flexes: [{ id: "flex-1", name: "Deep Work", duration_minutes: 60, start: null }]
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(baseUrl);
  await page.getByText("Morning Meeting", { exact: true }).waitFor();

  // Arm the Flex; it stays armed in the background through everything below.
  await page.locator('[data-place="flex-1"]').click();
  await page.locator("#armed-bar").waitFor({ state: "visible" });

  // Open the Library picker (a dialog) on top of the armed state.
  await page.locator("#stamp-library").click();
  await page.locator("#library-picker[open]").waitFor();

  await page.keyboard.press("Escape");
  await page.locator("#library-picker[open]").waitFor({ state: "detached" });
  assert.equal(await page.locator("#armed-bar").isHidden(), false, "the armed Flex survives closing the dialog");

  // Open the edit form for the Anchor (rendered inline in the wide layout,
  // not as a dialog) while the Flex is still armed.
  await page.getByText("Morning Meeting", { exact: true }).click();
  await page.locator("#edit-activity").waitFor();

  await page.keyboard.press("Escape");
  await page.locator("#edit-activity").waitFor({ state: "detached" });
  assert.equal(await page.locator("#armed-bar").isHidden(), false, "the armed Flex survives closing the form");

  // Nothing left open: Esc now disarms.
  await page.keyboard.press("Escape");
  await page.locator("#armed-bar").waitFor({ state: "hidden" });

  assert.deepEqual(pageErrors, []);
  await page.close();
});

// Issue #193, acceptance: Cmd+Enter saves the open form when focus is inside
// it, and otherwise Submits (story 28); Undo and Redo keep their own keys.
test("Ctrl/Cmd+Enter saves the open form when focus is inside it, and otherwise Submits", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  const current = { ...sessionView(), blockers: [], blocker_entries: [] };
  await routeSession(page, current);

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  await page.locator("#stamp-anchor").click();
  await page.locator("#add-anchor").waitFor();
  await page.locator("#add-anchor [name=name]").fill("Standup");
  await page.locator("#add-anchor [name=start]").fill("08:00");
  await page.locator("#add-anchor [name=duration_minutes]").fill("30");
  await page.locator("#add-anchor [name=name]").focus();

  const addRequest = page.waitForRequest(req => req.url().endsWith("/api/add"));
  await page.keyboard.press("Control+Enter");
  const addReq = await addRequest;
  assert.equal(addReq.postDataJSON().kind, "anchor");

  await page.locator("#add-anchor").waitFor({ state: "detached" });

  // With no form open, Ctrl/Cmd+Enter submits instead.
  await page.locator("body").click({ position: { x: 1, y: 1 } });
  const submitRequest = page.waitForRequest(req => req.url().endsWith("/api/submit"));
  await page.keyboard.press("Control+Enter");
  await submitRequest;

  assert.deepEqual(pageErrors, []);
  await page.close();
});

// Issue #193, acceptance: row buttons include the item's name, so a screen
// reader announces which item Edit/Place/Drop acts on, not just the verb.
test("Edit, Place and Drop buttons in the unplaced-Flex tray, Drafts and To-dos name their item", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  await routeSession(page, {
    ...sessionView(),
    drafts: [{ id: "draft-1", name: "Therapy 8:30", stripped_name: "Therapy", suggested_start: "08:30", suggested_duration_minutes: 45, default_kind: "anchor" }],
    flexes: [{ id: "flex-1", name: "Deep Work", duration_minutes: 60, start: null }],
    todos: [{ id: "todo-1", name: "Buy milk", note: "" }]
  });

  await page.goto(baseUrl);
  await page.getByText("Deep Work", { exact: true }).waitFor();

  assert.equal(await page.locator('[data-edit-flex="flex-1"]').getAttribute("aria-label"), "Edit Deep Work");
  assert.equal(await page.locator('[data-place="flex-1"]').getAttribute("aria-label"), "Place Deep Work");
  assert.equal(await page.locator('[data-drop="flex-1"]').getAttribute("aria-label"), "Drop Deep Work");

  assert.equal(await page.locator('[data-promote="draft-1"]').getAttribute("aria-label"), "Edit Therapy 8:30");
  assert.equal(await page.locator('[data-drop-draft="draft-1"]').getAttribute("aria-label"), "Drop Therapy 8:30");

  assert.equal(await page.locator('button[data-edit-todo="todo-1"]').getAttribute("aria-label"), "Edit Buy milk");
  assert.equal(await page.locator('button[data-drop-todo="todo-1"]').getAttribute("aria-label"), "Drop Buy milk");

  assert.deepEqual(pageErrors, []);
  await page.close();
});

// Issue #193, acceptance: dialogs trap focus; closing a form returns focus
// to its opener, or to the nearest remaining item if the opener is gone
// (story 56).
test("closing a form returns focus to its opener, or the nearest remaining item if it was dropped", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  let current = {
    ...sessionView(),
    anchors: [{ id: "anchor-1", name: "Morning Meeting", start: "08:00", duration_minutes: 60, checklist: null }],
    flexes: [{ id: "flex-1", name: "Deep Work", duration_minutes: 60, start: null }]
  };
  await page.route("**/api/**", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() === "GET" && url.pathname === "/api/session") {
      await route.fulfill({ json: current });
      return;
    }
    if (request.method() === "POST" && url.pathname === "/api/drop") {
      current = { ...current, anchors: [] };
      await route.fulfill({ json: current });
      return;
    }
    await route.fulfill({ json: current });
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(baseUrl);
  await page.getByText("Morning Meeting", { exact: true }).waitFor();

  // Opener survives the close: focus returns to the same block.
  await page.getByText("Morning Meeting", { exact: true }).click();
  await page.locator("#edit-activity").waitFor();
  await page.locator('#edit-activity [data-close]').click();
  await page.locator("#edit-activity").waitFor({ state: "detached" });
  assert.equal(
    await page.evaluate(() => document.activeElement.dataset.id === "anchor-1"),
    true,
    "focus returned to the Anchor block that opened the form"
  );

  // Opener is gone (Dropped from inside its own form): focus lands on the
  // nearest remaining item instead of being lost to <body>.
  await page.getByText("Morning Meeting", { exact: true }).click();
  await page.locator("#edit-activity").waitFor();
  await page.locator('#edit-activity [data-drop-activity]').click();
  await page.locator("#edit-activity").waitFor({ state: "detached" });
  await page.waitForFunction(() => document.activeElement !== document.body);
  assert.notEqual(await page.evaluate(() => document.activeElement.tagName), "BODY");

  assert.deepEqual(pageErrors, []);
  await page.close();
});

// Issue #193, acceptance: re-rendering keeps focus and scroll position.
test("re-rendering after an unrelated change keeps focus on the row a planner had and the scroll position of its column", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  const flexes = Array.from({ length: 20 }, (_, i) => ({ id: `flex-${i}`, name: `Flex ${i}`, duration_minutes: 30, start: null }));
  const current = { ...sessionView(), flexes, can_undo: true };
  await routeSession(page, current);

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(baseUrl);
  await page.getByText("Flex 0", { exact: true }).waitFor();

  const flexcol = page.locator(".area-flexcol");
  // Focus moves and scrolls the column first, so the scroll position to
  // preserve is the one it settles on once flex-5 is both focused and in
  // view, not an arbitrary offset chosen before that happens.
  await page.locator('[data-edit-flex="flex-5"]').focus();
  const scrollBefore = await flexcol.evaluate(el => el.scrollTop);
  assert.ok(scrollBefore > 0, "the Flex column scrolled to bring Flex 5 into view");

  // A keyboard-triggered Undo forces a full re-render without ever moving
  // focus itself, the way a click on another row would.
  const undoResponse = page.waitForResponse(res => res.url().endsWith("/api/undo"));
  await page.keyboard.press("Control+z");
  await undoResponse;
  await page.waitForFunction(() => document.activeElement && document.activeElement.getAttribute("data-edit-flex") !== null);

  assert.equal(
    await page.evaluate(() => document.activeElement.getAttribute("data-edit-flex")),
    "flex-5",
    "focus stayed on Flex 5's Edit button across the re-render"
  );
  assert.equal(await flexcol.evaluate(el => el.scrollTop), scrollBefore, "the Flex column's scroll position survived the re-render");

  assert.deepEqual(pageErrors, []);
  await page.close();
});
