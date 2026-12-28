const path = require("node:path");
const { spawn } = require("node:child_process");
const { before, after } = require("node:test");
const { createTempDir, cleanupTempDir, launchBrowser } = require("./helpers.cjs");

const REPO_ROOT = path.resolve(__dirname, "../..");
const HARNESS_SCRIPT = path.resolve(__dirname, "real_server.py");
const DEFAULT_NOW = "2026-08-10T22:00:00";

function startRealServer({ now = DEFAULT_NOW, wake, sleep } = {}) {
  const repoRoot = createTempDir("tomorrow-real-server-");
  const outputDir = createTempDir("tomorrow-real-output-");
  const args = [
    "run",
    "python",
    HARNESS_SCRIPT,
    "--repo-root",
    repoRoot,
    "--output-dir",
    outputDir,
    "--now",
    now,
  ];
  if (wake) args.push("--wake", wake);
  if (sleep) args.push("--sleep", sleep);

  return new Promise((resolve, reject) => {
    const child = spawn("uv", args, { cwd: REPO_ROOT, stdio: ["ignore", "pipe", "pipe"] });
    let stderr = "";
    let settled = false;
    child.stderr.on("data", chunk => {
      stderr += chunk.toString();
    });
    child.on("exit", code => {
      if (!settled) {
        settled = true;
        cleanupTempDir(repoRoot);
        cleanupTempDir(outputDir);
        reject(new Error(`Session server exited early (code ${code}): ${stderr}`));
      }
    });
    let buffer = "";
    child.stdout.on("data", chunk => {
      if (settled) return;
      buffer += chunk.toString();
      const match = buffer.match(/PORT (\d+)/);
      if (match) {
        settled = true;
        resolve({
          process: child,
          port: Number(match[1]),
          baseUrl: `http://127.0.0.1:${Number(match[1])}`,
          repoRoot,
          outputDir,
        });
      }
    });
  });
}

async function stopRealServer(server) {
  if (!server) return;
  await new Promise(resolve => {
    server.process.once("exit", resolve);
    server.process.kill();
  });
  cleanupTempDir(server.repoRoot);
  cleanupTempDir(server.outputDir);
}

// Adds an Anchor through the page's own add form, the way an owner would,
// and waits for one more block of that name to appear on the rail. Counting
// first is what makes the wait real: a test that adds the same name twice
// already has a matching block, so waiting for the name alone would return
// before the new Anchor had reached the rail.
async function addAnchor(page, { name, start, duration }) {
  const blocks = page.getByText(name, { exact: true });
  const before = await blocks.count();
  await page.locator("#stamp-anchor").click();
  await page.locator("#add-anchor [name=name]").fill(name);
  await page.locator("#add-anchor [name=start]").fill(start);
  await page.locator("#add-anchor [name=duration_minutes]").fill(String(duration));
  await page.locator("#add-anchor button[type=submit]").click();
  await blocks.nth(before).waitFor();
}

function setupRealServerBrowserTest(options) {
  const env = { browser: null, server: null, baseUrl: null, repoRoot: null, outputDir: null };

  before(async () => {
    env.browser = await launchBrowser();
    const started = await startRealServer(options);
    env.server = started;
    env.baseUrl = started.baseUrl;
    env.repoRoot = started.repoRoot;
    env.outputDir = started.outputDir;
  });

  after(async () => {
    if (env.browser) {
      await env.browser.close();
    }
    await stopRealServer(env.server);
  });

  return env;
}

module.exports = {
  addAnchor,
  startRealServer,
  stopRealServer,
  setupRealServerBrowserTest,
};
