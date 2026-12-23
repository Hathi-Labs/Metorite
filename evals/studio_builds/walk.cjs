// The review walk of one built app. Read only: it clicks nav items, tabs, rows and close controls,
// and never Save, Approve, a Select or a drag.
//
//   STUDIO_EVAL_APP=http://127.0.0.1:3409 node walk.cjs <app dir> <prefix> "<step>|<step>..." [WxH] [ide|page]
//
// A step is name=<what>:
//   name=Text          click the element with exactly this text
//   name=~text         click the first element that holds this text
//   name=@row          click the first table row
//   name=@esc          press Escape
//   name=@scroll       scroll the frame down 900 px
//   name=@closebtn     click the Close button of the open dialog
//   name=@role:tab:Text  click the element with this role and name
//   name=@auto         click every nav item and tab of the frame in turn (no write words), Escape after each
// Captures go to <app dir>/<prefix>-walk-<name>.png. The frame text, the dialog count and each
// console error go to <prefix>-walk.txt. WxH defaults to 1600x1300. ide (the default) walks the
// IDE preview, and page walks the app page.
const fs = require("fs");
const path = require("path");
const { playwright, appUrl, LAUNCH, newPage, paintedFrame } = require("./lib.cjs");

// Words that change data. @auto never clicks a control that holds one.
const WRITE_WORDS = /approve|reject|decline|save|delete|remove|submit|send|pay|post|publish|install|move|log stock|stock in|stock out|claim\b|assign|mark|new |add |create|upload|attach|sign/i;

(async () => {
  const [dir, prefix = "r5", stepsArg = "@auto", size = "1600x1300", where = "ide"] = process.argv.slice(2);
  if (!dir) { console.error('usage: node walk.cjs <app dir> <prefix> "<steps>" [WxH] [ide|page]'); process.exit(2); }
  const APP = appUrl();
  const pkg = fs.readFileSync(path.join(dir, "pkg"), "utf-8").trim();
  const [w, h] = size.split("x").map(Number);
  const url = where === "page" ? `${APP}/studio/package-preview?pkg=${pkg}` : `${APP}/studio/build?pkg=${pkg}`;
  const { chromium } = playwright();
  const browser = await chromium.launch(LAUNCH);
  const log = [];
  let step = "load";
  let fr = null, p = null;
  for (let attempt = 1; attempt <= 2 && !fr; attempt++) {
    p = await newPage(browser, w, h);
    p.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) log.push(`[${step}] console.error: ${m.text().slice(0, 300)}`); });
    p.on("pageerror", (e) => log.push(`[${step}] pageerror: ${String(e).slice(0, 300)}`));
    await p.goto(url, { waitUntil: "domcontentloaded", timeout: 90000 }).catch((e) => log.push(`(attempt ${attempt}: ${String(e).split("\n")[0].slice(0, 160)})`));
    const got = await paintedFrame(p, 90000);
    if (got.frame) { fr = got.frame; log.push(`(painted after ${got.seconds} s)`); }
    else { log.push(`(attempt ${attempt}: no frame text after ${got.seconds} s)`); await p.context().close(); }
  }
  const out = (name) => path.join(dir, `${prefix}-walk-${name}.png`);
  if (!fr) {
    log.push("no frame after 2 tries");
    fs.writeFileSync(path.join(dir, `${prefix}-walk.txt`), log.join("\n"), "utf-8");
    console.log(path.basename(dir), "no frame");
    await browser.close();
    return;
  }
  await p.waitForTimeout(3000);
  const body = () => fr.evaluate(() => document.body.innerText.replace(/\s+\n/g, "\n").slice(0, 3000)).catch(() => "");
  const dialogs = () => fr.evaluate(() => document.querySelectorAll('[role="dialog"]').length).catch(() => -1);
  const hit = async (loc, name) => {
    try { await loc.click({ timeout: 8000 }); } catch (e) { log.push(`(${name}: plain click timed out, used a DOM click)`); await loc.evaluate((el) => el.click()); }
  };
  await p.screenshot({ path: out("00-load") });
  log.push(`=== load\n${await body()}`);

  const record = async (name, did) => {
    await p.waitForTimeout(2500);
    await p.screenshot({ path: out(name) }).catch(() => {});
    log.push(`=== ${name} (did "${did}") dialogs=${await dialogs()}\n${await body()}`);
  };

  for (const s of stepsArg.split("|").filter(Boolean)) {
    const i = s.indexOf("=");
    const name = i > 0 ? s.slice(0, i) : s.replace(/[^a-z0-9]+/gi, "-");
    const raw = i > 0 ? s.slice(i + 1) : s;
    step = name;
    try {
      if (raw === "@auto") {
        const items = await fr.evaluate((rx) => {
          const re = new RegExp(rx, "i");
          const els = [...document.querySelectorAll('[role="tab"], nav a, nav button, aside a, aside button, [role="navigation"] a, [role="navigation"] button')];
          const seen = new Set();
          const outItems = [];
          for (const el of els) {
            const t = (el.innerText || el.getAttribute("aria-label") || "").trim().split("\n")[0].slice(0, 60);
            if (!t || seen.has(t) || re.test(t)) continue;
            seen.add(t);
            outItems.push(t);
          }
          return outItems.slice(0, 25);
        }, WRITE_WORDS.source);
        log.push(`(auto: ${items.length} nav items and tabs: ${items.join(" | ")})`);
        let n = 0;
        for (const t of items) {
          n++;
          step = `auto-${n}`;
          const nm = `auto-${String(n).padStart(2, "0")}-${t.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 30)}`;
          try {
            await hit(fr.getByText(t, { exact: true }).first(), nm);
            await record(nm, t);
            await p.keyboard.press("Escape");
          } catch (e) { log.push(`=== ${nm}: step failed: ${String(e).split("\n")[0].slice(0, 200)}`); }
        }
        continue;
      }
      if (raw === "@row") await hit(fr.locator("tbody tr").first(), name);
      else if (raw === "@scroll") await fr.evaluate(() => window.scrollBy(0, 900));
      else if (raw === "@esc") await p.keyboard.press("Escape");
      else if (raw === "@closebtn") await fr.locator('[role="dialog"] button[aria-label="Close"], [role="dialog"] button:has-text("Close")').last().click({ timeout: 6000 });
      else if (raw.startsWith("@role:")) { const [, role, nm] = raw.split(":"); await hit(fr.getByRole(role, { name: nm, exact: true }).first(), name); }
      else if (raw.startsWith("~")) await hit(fr.getByText(raw.slice(1), { exact: false }).first(), name);
      else await hit(fr.getByText(raw, { exact: true }).first(), name);
      await record(name, raw);
    } catch (e) {
      log.push(`=== ${name}: step failed: ${String(e).split("\n")[0].slice(0, 200)}`);
    }
  }
  fs.writeFileSync(path.join(dir, `${prefix}-walk.txt`), log.join("\n"), "utf-8");
  console.log(path.basename(dir), "walk done;", log.filter((l) => /console\.error|pageerror|step failed/.test(l)).length, "errors or misses");
  await browser.close();
})().catch((e) => { console.error(String(e && e.stack || e)); process.exit(1); });
