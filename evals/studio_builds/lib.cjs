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

// The look of a capture. The web app keeps light or dark in localStorage ("theme", and a copy
// for each account as "theme:<scope>"), not in prefers-color-scheme (next-themes with
// enableSystem off). So each page writes the look before any script of the app runs.
async function newPage(browser, width, height, { light = true } = {}) {
  const mode = light ? "light" : "dark";
  const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: mode });
  await ctx.addInitScript((m) => {
    try {
      localStorage.setItem("theme", m);
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (k && k.startsWith("theme:")) localStorage.setItem(k, m);
      }
    } catch (e) { /* a sandboxed frame has no storage */ }
  }, mode);
  return ctx.newPage();
}

// Close what covers the page on a first visit: the "What will you do most here?" choice of the
// shell. It changes the sidebar only. A capture under it shows nothing of the app.
async function settle(page) {
  for (const name of [/^skip for now$/i]) {
    const b = page.getByRole("button", { name }).first();
    if (await b.isVisible().catch(() => false)) {
      await b.click().catch(() => {});
      await page.waitForTimeout(800);
    }
  }
}

// The app frame of the IDE or of the app page: the LARGEST VISIBLE child frame whose body holds
// text. The IDE also holds a hidden frame for its own screen check (opacity 0, pointer events
// off). Round 5's first walk took that one, so every click timed out and every capture showed the
// first view (the reviewer's rev-walk.cjs found it). A frame counts as visible when no ancestor is
// hidden and the product of the opacities is above 0.05.
async function paintedFrame(page, maxMs = 100000) {
  const t0 = Date.now();
  while (Date.now() - t0 < maxMs) {
    await page.waitForTimeout(3000);
    let best = null, bestArea = 0;
    for (const fr of page.frames()) {
      if (fr === page.mainFrame()) continue;
      const el = await fr.frameElement().catch(() => null);
      if (!el) continue;
      const area = await el.evaluate((e) => {
        let n = e, op = 1;
        while (n && n.nodeType === 1) {
          const s = getComputedStyle(n);
          op *= Number(s.opacity);
          if (s.visibility === "hidden" || s.display === "none") return 0;
          n = n.parentElement;
        }
        const r = e.getBoundingClientRect();
        return op > 0.05 ? r.width * r.height : 0;
      }).catch(() => 0);
      if (area <= bestArea) continue;
      const t = await fr.evaluate(() => (document.body ? document.body.innerText : "")).catch(() => "");
      if (t.trim().length > 40) { best = fr; bestArea = area; }
    }
    if (best) return { frame: best, seconds: Math.round((Date.now() - t0) / 1000) };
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

module.exports = { REPO, playwright, appUrl, LAUNCH, newPage, settle, paintedFrame, watch, stamp };
