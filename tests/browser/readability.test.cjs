const assert = require("node:assert/strict");
const { test } = require("node:test");
const { setupRealServerBrowserTest, addAnchor } = require("./real_server.cjs");

const env = setupRealServerBrowserTest();

// Issue #194, story 60: readable text, strong contrast and generous buttons.
test("no visible text on a built-out day is smaller than 12px", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  await addAnchor(page, { name: "Text Size Standup", start: "08:00", duration: 30 });
  await addAnchor(page, { name: "Text Size Late work", start: "23:30", duration: 60 });

  await page.locator("#stamp-flex").click();
  await page.locator("#add-flex [name=name]").fill("Text Size Deep Work");
  await page.locator("#add-flex [name=duration_minutes]").fill("45");
  await page.locator("#add-flex button[type=submit]").click();
  await page.locator('[data-arm]', { hasText: "Text Size Deep Work" }).waitFor();

  await page.locator("#stamp-draft").click();
  await page.locator("#add-draft [name=name]").fill("Text Size Pack bag");
  await page.locator("#add-draft button[type=submit]").click();

  await page.locator("#stamp-todo").click();
  await page.locator("#add-todo [name=name]").fill("Text Size Call dentist");
  await page.locator("#add-todo button[type=submit]").click();

  // A blocked Submit brings up the persistent blocker list too.
  await page.locator("#submit").click();
  await page.locator("#blockers").waitFor({ state: "visible" });

  const tooSmall = await page.evaluate(() => {
    const offenders = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let node;
    while ((node = walker.nextNode())) {
      if (!node.textContent.trim()) continue;
      const el = node.parentElement;
      if (!el || el.closest("[hidden]")) continue;
      const style = getComputedStyle(el);
      if (style.display === "none" || style.visibility === "hidden") continue;
      const size = parseFloat(style.fontSize);
      if (size < 12) {
        offenders.push(`${el.tagName}.${el.className}: ${size}px "${node.textContent.trim().slice(0, 20)}"`);
      }
    }
    return offenders;
  });
  assert.deepEqual(tooSmall, []);

  await page.close();
});

// Issue #194, story 60: row buttons meet the 28px floor, and grow to 44px
// in one-column mode below 1080px.
test("row buttons are at least 28px, and 44px below 1080px", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  await page.locator("#stamp-flex").click();
  await page.locator("#add-flex [name=name]").fill("Size Check Flex");
  await page.locator("#add-flex [name=duration_minutes]").fill("45");
  await page.locator("#add-flex button[type=submit]").click();
  const chip = page.locator(".flex-chip", { hasText: "Size Check Flex" });
  await chip.waitFor();
  const opsButton = chip.locator(".ops button").first();

  const wideHeight = await opsButton.evaluate(el => el.getBoundingClientRect().height);
  assert.ok(wideHeight >= 28, `row button ${wideHeight}px is at least 28px at 1440px`);

  await page.setViewportSize({ width: 900, height: 700 });
  const narrowHeight = await opsButton.evaluate(el => el.getBoundingClientRect().height);
  assert.ok(narrowHeight >= 44, `row button ${narrowHeight}px is at least 44px below 1080px`);

  await page.close();
});

// Issue #194, story 60: one shared focus ring for every kind of control.
test("every kind of control gets the same focus ring", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  const ringOf = async selector => {
    const el = page.locator(selector).first();
    await el.focus();
    return await el.evaluate(node => {
      const style = getComputedStyle(node);
      return `${style.outlineWidth} ${style.outlineStyle} ${style.outlineColor}`;
    });
  };

  const addButtonRing = await ringOf("#stamp-anchor");
  const chromeButtonRing = await ringOf("#reset");
  assert.notEqual(addButtonRing, "0px none rgb(0, 0, 0)", "the add button shows a focus ring");
  assert.equal(addButtonRing, chromeButtonRing, "an add button and a chrome button share one focus ring");

  await page.locator("#stamp-anchor").click();
  const fieldRing = await ringOf("#add-anchor [name=name]");
  assert.equal(fieldRing, addButtonRing, "a form field shares the same focus ring as a button");

  await page.close();
});

// Issue #194, story 61: motion is off under reduced motion.
test("reduced motion turns off the toast's animation", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  await addAnchor(page, { name: "Motion Check Anchor", start: "08:00", duration: 30 });
  const anchorBlock = page.locator('[data-kind="anchor"]', { hasText: "Motion Check Anchor" });
  await anchorBlock.click();
  await page.locator("#edit-activity [data-drop-activity]").click();

  const toast = page.locator("#toast");
  await toast.waitFor({ state: "visible" });
  const animationName = await toast.evaluate(el => getComputedStyle(el).animationName);
  assert.equal(animationName, "none", "the toast's slide-in animation is off under reduced motion");

  await page.close();
});

// Issue #194, Visual language: the toast has a plain border, not an accent stripe.
test("the toast has a plain, uniform border", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  await addAnchor(page, { name: "Border Check Anchor", start: "08:00", duration: 30 });
  const anchorBlock = page.locator('[data-kind="anchor"]', { hasText: "Border Check Anchor" });
  await anchorBlock.click();
  await page.locator("#edit-activity [data-drop-activity]").click();

  const toast = page.locator("#toast");
  await toast.waitFor({ state: "visible" });
  const widths = await toast.evaluate(el => {
    const style = getComputedStyle(el);
    return [style.borderTopWidth, style.borderRightWidth, style.borderBottomWidth, style.borderLeftWidth];
  });
  assert.deepEqual(widths, [widths[0], widths[0], widths[0], widths[0]], "every edge of the toast's border is the same width");

  await page.close();
});
