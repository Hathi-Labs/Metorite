// Shared helpers of the Studio build eval (task 6522). Read README.md first.
//
// The scripts take the app URL from STUDIO_EVAL_APP (run.sh sets it from `dev_up.sh --env`),
// so no port is written here. Playwright comes from the web app of THIS checkout
// (workbench/control_plane/node_modules), or from STUDIO_EVAL_PLAYWRIGHT.
const path = require("path");
const fs = require("fs");

const REPO = path.resolve(__dirname, "..", "..");

function playwright() {
  const own = process.env.STUDIO_EVAL_PLAYWRIGHT || path.join(REPO, "workbench", "control_plane", "node_modules", "playwright");
  if (!fs.existsSync(own)) {
    throw new Error(`no Playwright at ${own}. Run npm install in workbench/control_plane, or set STUDIO_EVAL_PLAYWRIGHT.`);
  }
  return require(own);
}

function appUrl() {
  const u = (process.env.STUDIO_EVAL_APP || "").replace(/\/+$/, "");
  if (!/^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(u)) {
    throw new Error("STUDIO_EVAL_APP must be the local app URL, such as http://127.0.0.1:3409 (from dev_up.sh --env).");
  }
  return u;
}

// SwiftShader draws WebGL (the 3D viewer of an STL app) with no GPU.
const LAUNCH = { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] };

// The light look. The member's look is a choice of the shell, so the capture asks for light.
async function newPage(browser, width, height, { light = true } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: light ? "light" : "dark" });
  return ctx.newPage();
}

// The first frame of the page whose body holds text: the app frame of the IDE or of the app page.
async function paintedFrame(page, maxMs = 100000) {
  const t0 = Date.now();
  while (Date.now() - t0 < maxMs) {
    await page.waitForTimeout(3000);
    for (const fr of page.frames()) {
      if (fr === page.mainFrame()) continue;
      const t = await fr.evaluate(() => (document.body ? document.body.innerText : "")).catch(() => "");
      if (t.trim().length > 40) return { frame: fr, seconds: Math.round((Date.now() - t0) / 1000) };
    }
  }
  return { frame: null, seconds: Math.round((Date.now() - t0) / 1000) };
}

// Collect console errors, page errors and failed responses of one page into `into`, with a tag.
function watch(page, tag, into) {
  page.on("console", (m) => {
    if (m.type() === "error" && !/Failed to load resource/.test(m.text())) into.push(`[${tag}] console.error: ${m.text().slice(0, 300)}`);
  });
  page.on("pageerror", (e) => into.push(`[${tag}] pageerror: ${String(e).slice(0, 300)}`));
  page.on("response", (r) => { if (r.status() >= 400) into.push(`[${tag}] HTTP ${r.status()} ${r.url().slice(0, 160)}`); });
}

function stamp() {
  return new Date().toISOString().slice(11, 19);
}

module.exports = { REPO, playwright, appUrl, LAUNCH, newPage, paintedFrame, watch, stamp };
