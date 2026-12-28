const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const { setupRealServerBrowserTest } = require("./real_server.cjs");

const env = setupRealServerBrowserTest();

const ANCHOR_EDGE = "rgb(127, 174, 138)";
const FLEX_EDGE = "rgb(184, 152, 127)";
const SHARED_FAMILIES = ["DM Mono", "Instrument Serif", "Outfit"];

// Left edge, corner radius and typeface a block is actually drawn with.
async function blockStyle(page, selector) {
  return await page.$eval(selector, element => {
    const style = getComputedStyle(element);
    return {
      style: style.borderLeftStyle,
      color: style.borderLeftColor,
      width: style.borderLeftWidth,
      radius: style.borderTopLeftRadius,
      font: style.fontFamily
    };
  });
}

// Families the browser actually managed to load, so a broken font file cannot pass as a styled one.
async function loadedFontFamilies(page) {
  return await page.evaluate(async () => {
    await document.fonts.ready;
    const loaded = [...document.fonts].filter(face => face.status === "loaded");
    return [...new Set(loaded.map(face => face.family))].sort();
  });
}

// Records requests leaving the page, so that a reintroduced font service shows up whichever host it uses.
function recordForeignRequests(page, ownPrefix) {
  const foreign = [];
  page.on("request", request => {
    if (!request.url().startsWith(ownPrefix)) foreign.push(request.url());
  });
  return foreign;
}

// Pins the shared visual language of issue #183: one set of bundled fonts and block edges for both pages.
test("the Session and the written Plan draw Anchors and Flex with the same bundled fonts and block edges", async () => {
  const { browser, baseUrl, outputDir } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  const fontRequests = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  const sessionForeignRequests = recordForeignRequests(page, baseUrl);
  page.on("request", request => {
    if (request.url().includes("/static/fonts/")) fontRequests.push(request.url());
  });

  await page.goto(baseUrl);
  await page.locator("#stamp-anchor").waitFor();

  await page.locator("#stamp-anchor").click();
  await page.locator("#add-anchor [name=name]").fill("Standup");
  await page.locator("#add-anchor [name=start]").fill("08:00");
  await page.locator("#add-anchor [name=duration_minutes]").fill("30");
  await page.locator("#add-anchor button[type=submit]").click();
  await page.getByText("Standup", { exact: true }).waitFor();

  await page.locator("#stamp-flex").click();
  await page.locator("#add-flex [name=name]").fill("Deep Work");
  await page.locator("#add-flex [name=duration_minutes]").fill("45");
  await page.locator("#add-flex button[type=submit]").click();
  const chip = page.locator("[data-arm]").first();
  await chip.waitFor();
  await chip.locator(".name").click();
  const gap = page.locator('[data-kind="gap"]').first();
  const box = await gap.boundingBox();
  await gap.click({ position: { x: box.width / 2, y: box.height * 0.25 } });
  await page.locator(".block.flex").waitFor();

  assert.ok(fontRequests.length > 0, "the Session asked the local server for no bundled font");
  assert.deepEqual(sessionForeignRequests, []);
  assert.deepEqual(await loadedFontFamilies(page), SHARED_FAMILIES);
  assert.equal(await page.$eval("body", el => getComputedStyle(el).backgroundColor), "rgb(26, 23, 20)");

  const sessionAnchor = await blockStyle(page, ".block.anchor");
  const sessionFlex = await blockStyle(page, ".block.flex");
  assert.deepEqual(sessionAnchor, { style: "solid", color: ANCHOR_EDGE, width: "3px", radius: "8px", font: "Outfit, system-ui, sans-serif" });
  assert.deepEqual(sessionFlex, { style: "dashed", color: FLEX_EDGE, width: "3px", radius: "8px", font: "Outfit, system-ui, sans-serif" });

  const submitResponse = page.waitForResponse(res => res.url().endsWith("/api/submit"));
  await page.locator("#submit").click();
  assert.equal((await submitResponse).status(), 200);

  const planPath = path.join(outputDir, "🌅 Tomorrow Plan.html");
  assert.ok(fs.existsSync(planPath), `Plan was not written to ${planPath}`);

  const planPage = await browser.newPage();
  const planForeignRequests = recordForeignRequests(planPage, "file://");
  await planPage.goto(`file://${planPath}`);
  await planPage.locator(".block.flex").waitFor();

  assert.deepEqual(planForeignRequests, []);
  assert.deepEqual(await loadedFontFamilies(planPage), SHARED_FAMILIES);
  assert.deepEqual(await blockStyle(planPage, ".block.anchor"), sessionAnchor);
  assert.deepEqual(await blockStyle(planPage, ".block.flex"), sessionFlex);

  assert.deepEqual(pageErrors, []);
  await planPage.close();
  await page.close();
});
