const assert = require("node:assert/strict");
const { test } = require("node:test");
const { setupRealServerBrowserTest, addAnchor } = require("./real_server.cjs");

const env = setupRealServerBrowserTest();

// Stories 34, 38 and 39, and story 59: three columns, compact date, add buttons beside their destination.
test("a Mac screen shows three independently scrolling columns, each add button beside its destination, and labelled regions with headings", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  // Build a typical day: a handful of Anchors across wake (06:30) to sleep (23:00).
  await addAnchor(page, { name: "Standup", start: "08:00", duration: 30 });
  await addAnchor(page, { name: "Lunch", start: "12:30", duration: 45 });
  await addAnchor(page, { name: "Evening walk", start: "18:00", duration: 40 });

  assert.equal(await page.locator("#plan-date").evaluate(el => el.tagName), "H1");

  // Every column is a region labelled by its own second-level heading.
  const labelledRegions = await page.$$eval("[aria-labelledby]", els =>
    els.map(el => {
      const heading = document.getElementById(el.getAttribute("aria-labelledby"));
      return [el.className.split(" ")[0], heading && heading.tagName];
    })
  );
  for (const area of ["area-flexcol", "area-draftscol", "area-centre", "area-todos", "area-submit"]) {
    assert.deepEqual(
      labelledRegions.find(([className]) => className === area),
      [area, "H2"],
      `${area} is a region labelled by an H2`
    );
  }

  const flexBox = await page.locator(".area-flexcol").boundingBox();
  const centreBox = await page.locator(".area-centre").boundingBox();
  const submitBox = await page.locator(".area-submit").boundingBox();
  assert.ok(flexBox.x < centreBox.x, "left column sits left of the centre rail");
  assert.ok(centreBox.x + centreBox.width <= submitBox.x + submitBox.width + 1, "right column sits at or right of the centre rail");
  assert.ok(flexBox.y < centreBox.y + centreBox.height && centreBox.y < flexBox.y + flexBox.height, "left and centre columns run side by side, not stacked");

  // Each add button sits inside the section that holds the item it adds (story 39).
  const stampFlexBox = await page.locator("#stamp-flex").boundingBox();
  assert.ok(
    stampFlexBox.x >= flexBox.x && stampFlexBox.x <= flexBox.x + flexBox.width,
    "+ Flex sits inside the unplaced-Flex column"
  );
  const stampAnchorBox = await page.locator("#stamp-anchor").boundingBox();
  assert.ok(
    stampAnchorBox.x >= centreBox.x && stampAnchorBox.x <= centreBox.x + centreBox.width,
    "+ Anchor sits inside the day column"
  );
  const stampTodoBox = await page.locator("#stamp-todo").boundingBox();
  const todosBox = await page.locator(".area-todos").boundingBox();
  assert.ok(
    stampTodoBox.x >= todosBox.x && stampTodoBox.x <= todosBox.x + todosBox.width,
    "+ To-do sits inside the To-dos column"
  );

  // The fixed bottom trays are gone; each column scrolls on its own instead.
  assert.equal(await page.locator(".tray").first().evaluate(el => getComputedStyle(el).position), "static");
  for (const selector of [".area-flexcol", ".area-draftscol", ".area-centre", ".area-todos"]) {
    const overflowY = await page.locator(selector).first().evaluate(el => getComputedStyle(el).overflowY);
    assert.equal(overflowY, "auto", `${selector} scrolls on its own`);
  }

  await page.close();
});

// Stories 35 and 36: a long Drafts list and a long name stay inside the layout.
test("many Drafts scroll inside their own column without growing the page, and a very long name causes no sideways scroll", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  // Simulate a long Drafts list the way a reader would see it, independent of
  // where the Drafts came from (calendar/reminders import is out of scope here).
  await page.evaluate(() => {
    const list = document.getElementById("drafts");
    list.classList.remove("empty");
    list.innerHTML = Array.from({ length: 40 }, (_, i) =>
      `<div class="draft-chip" tabindex="-1"><div class="row"><span>Draft number ${i}</span></div></div>`
    ).join("");
  });

  const draftsColumn = await page.locator("#drafts").first().evaluate(el => ({
    scrollHeight: el.scrollHeight,
    clientHeight: el.clientHeight,
  }));
  assert.ok(draftsColumn.scrollHeight > draftsColumn.clientHeight, "the Drafts list itself overflows and scrolls");

  const pageHeight = await page.evaluate(() => document.documentElement.scrollHeight);
  assert.ok(pageHeight <= 900 + 1, "the whole page does not grow to fit many Drafts");

  await page.locator("#stamp-anchor").click();
  const longName = "A".repeat(300);
  await page.locator("#add-anchor [name=name]").fill(longName);
  await page.locator("#add-anchor [name=start]").fill("09:00");
  await page.locator("#add-anchor [name=duration_minutes]").fill("30");
  await page.locator("#add-anchor button[type=submit]").click();
  await page.locator(`.block-title:text("${longName}")`).first().waitFor();

  const noSidewaysScroll = await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1);
  assert.ok(noSidewaysScroll, "a very long name does not cause sideways scroll");

  await page.close();
});

// Story 37: one scrolling column in a narrow or zoomed window, with every item reachable.
test("below 1080px the page is one scrolling column with nothing fixed or sticky, unplaced Flex and Drafts fold above the rail, and every item can be reached at 720x450", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 900, height: 700 });
  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();
  await addAnchor(page, { name: "Standup", start: "08:00", duration: 30 });

  const positions = await page.$$eval("body *", els =>
    els
      .filter(el => !el.hidden && getComputedStyle(el).display !== "none")
      .map(el => getComputedStyle(el).position)
  );
  assert.ok(
    positions.every(p => p !== "fixed" && p !== "sticky"),
    "no visible element is fixed or sticky below 1080px"
  );

  // Top to bottom: date and weather, unplaced Flex and Drafts, the rail, To-dos,
  // then history and Submit.
  const orderedTops = [];
  for (const selector of [".area-dateweather", ".area-flexcol", ".area-draftscol", ".area-centre", ".area-todos", ".area-submit"]) {
    const box = await page.locator(selector).boundingBox();
    orderedTops.push([selector, box.y]);
  }
  for (let i = 1; i < orderedTops.length; i += 1) {
    assert.ok(
      orderedTops[i - 1][1] < orderedTops[i][1],
      `${orderedTops[i - 1][0]} comes above ${orderedTops[i][0]} in one-column mode`
    );
  }

  await page.setViewportSize({ width: 720, height: 450 });
  await page.locator("#submit").scrollIntoViewIfNeeded();
  assert.equal(await page.locator("#submit").isVisible(), true, "Submit can be reached at 720x450");
  await page.locator("#stamp-anchor").scrollIntoViewIfNeeded();
  assert.equal(await page.locator("#stamp-anchor").isVisible(), true, "+ Anchor can be reached at 720x450");
  await page.locator(".block").first().scrollIntoViewIfNeeded();
  assert.equal(await page.locator(".block").first().isVisible(), true, "a placed item can be reached at 720x450");

  await page.close();
});
