const assert = require("node:assert/strict");
const { test } = require("node:test");
const { setupBrowserTest, sessionView } = require("./helpers.cjs");

const env = setupBrowserTest();

test("Clicking weather summary pill toggles hourly weather drawer", async () => {
  const { browser, baseUrl } = env;
  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  let current = {
    ...sessionView(),
    flexes: [{ id: "flex-1", name: "Deep Work", duration_minutes: 45, start: null, checklist: null }],
    weather: {
      location_name: "Warsaw",
      low_c: 12,
      high_c: 20,
      weather_code: 61,
      condition: "rain",
      emoji: "🌧️",
      summary: "Warsaw · 12° / 20° · 🌧️ rain",
      hourly: [
        {
          hour: "07:00",
          temperature_c: 13,
          weather_code: 61,
          condition: "rain",
          emoji: "🌧️",
          precipitation_probability: 40,
        },
        {
          hour: "08:00",
          temperature_c: 14,
          weather_code: 2,
          condition: "partly cloudy",
          emoji: "⛅",
          precipitation_probability: 0,
        },
      ],
    },
  };

  await page.route("**/api/session", async route => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(current),
    });
  });

  await page.goto(baseUrl, { waitUntil: "networkidle" });

  const weatherToggle = page.locator("#weather-toggle");
  await weatherToggle.waitFor();
  assert.equal(await weatherToggle.getAttribute("aria-expanded"), "false");
  // Status icons are plain text, not the Plan's colorful weather emoji (issue #194).
  assert.equal(await page.locator(".weather-summary").textContent(), "Warsaw · 12° / 20° · rain");

  const hourlyStrip = page.locator("#weather-hourly-strip");
  assert.equal(await hourlyStrip.isHidden(), true);

  // Click to expand drawer
  await weatherToggle.click();
  assert.equal(await weatherToggle.getAttribute("aria-expanded"), "true");
  assert.equal(await hourlyStrip.isVisible(), true);
  assert.equal(await page.locator(".weather-card").count(), 2);
  assert.equal(await page.locator(".card-hour").first().textContent(), "07:00");
  assert.equal(await page.locator(".card-condition").first().textContent(), "rain");
  assert.equal(await page.locator(".card-temp").first().textContent(), "13°");
  assert.equal(await page.locator(".card-precip").first().textContent(), "40%");

  // A re-render (any action that re-draws the current session) must not
  // reset the control: its state always comes from whether the strip is
  // open (issue #194), not from a hardcoded default.
  const flexChip = page.locator("[data-arm]").first();
  await flexChip.locator(".name").click();
  await flexChip.locator(".name").click();
  assert.equal(await weatherToggle.getAttribute("aria-expanded"), "true");
  assert.equal(await page.locator("#weather-hourly-strip").isVisible(), true);
  assert.equal(await page.locator("#weather-toggle .weather-indicator").textContent(), "▴");

  // Click to collapse drawer
  await page.locator("#weather-toggle").click();
  assert.equal(await page.locator("#weather-toggle").getAttribute("aria-expanded"), "false");
  assert.equal(await page.locator("#weather-hourly-strip").isHidden(), true);

  assert.deepEqual(pageErrors, []);
  await page.close();
});
