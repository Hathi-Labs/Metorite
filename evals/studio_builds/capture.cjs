// The review captures of one built app. Read only: it clicks only the IDE "Phone" toggle.
//
//   STUDIO_EVAL_APP=http://127.0.0.1:3409 node capture.cjs <app dir> <prefix>
//
// <app dir> holds the file `pkg` that run.sh wrote. <prefix> names the round, such as r5.
// It writes, in the light look:
//   <prefix>-desktop.png       the IDE at 1600 x 1000
//   <prefix>-ide-phone.png     the IDE with its Phone toggle on
//   <prefix>-phone.png         the IDE at 390 x 844
//   <prefix>-page-desktop.png  the app page (Draft, sample data) at 1600 x 1000
//   <prefix>-page-phone.png    the app page at 390 x 844
//   <prefix>-dark-desktop.png  the IDE at 1600 x 1000 in the dark look, for a contrast check
//   <prefix>-dark-phone.png    the IDE at 390 x 844 in the dark look
//   <prefix>-notes.txt         the frame text, how long each frame took to paint, and every error
const fs = require("fs");
const path = require("path");
const { playwright, appUrl, LAUNCH, newPage, settle, paintedFrame, watch } = require("./lib.cjs");

(async () => {
  const [dir, prefix = "r5"] = process.argv.slice(2);
  if (!dir) { console.error("usage: node capture.cjs <app dir> <prefix>"); process.exit(2); }
  const APP = appUrl();
  const pkg = fs.readFileSync(path.join(dir, "pkg"), "utf-8").trim();
  if (!/^[0-9a-f-]{36}$/.test(pkg)) { console.error(`no package id in ${dir}/pkg`); process.exit(2); }
  const { chromium } = playwright();
  const browser = await chromium.launch(LAUNCH);
  const notes = [];
  const ide = `${APP}/studio/build?pkg=${pkg}`;
  const appPage = `${APP}/studio/package-preview?pkg=${pkg}`;

  const shoot = async (url, w, h, name, { light = true, phoneToggle = false, text = false } = {}) => {
    const p = await newPage(browser, w, h, { light });
    watch(p, name, notes);
    await p.goto(url, { waitUntil: "domcontentloaded", timeout: 90000 })
      .catch(() => p.goto(url, { waitUntil: "domcontentloaded", timeout: 90000 }));
    const { frame, seconds } = await paintedFrame(p);
    notes.push(`(${name}: ${frame ? "painted" : "NOT painted"} after ${seconds} s)`);
    await settle(p);
    await p.waitForTimeout(3000);
    await p.screenshot({ path: path.join(dir, `${prefix}-${name}.png`), timeout: 60000 }).catch((e) => notes.push(`(${name}: shot failed ${String(e).slice(0, 120)})`));
    if (text && frame) notes.push(`=== frame text (${name}) ===\n${(await frame.evaluate(() => document.body.innerText).catch(() => "")).slice(0, 4000)}`);
    if (phoneToggle) {
      try {
        await p.getByRole("button", { name: /^Phone$/ }).first().click({ timeout: 5000 });
        await p.waitForTimeout(6000);
        await p.screenshot({ path: path.join(dir, `${prefix}-ide-phone.png`) });
      } catch (e) { notes.push(`(the Phone toggle did not answer: ${String(e).split("\n")[0].slice(0, 160)})`); }
    }
    await p.context().close();
  };

  await shoot(ide, 1600, 1000, "desktop", { phoneToggle: true, text: true });
  await shoot(ide, 390, 844, "phone");
  await shoot(appPage, 1600, 1000, "page-desktop", { text: true });
  await shoot(appPage, 390, 844, "page-phone");
  await shoot(ide, 1600, 1000, "dark-desktop", { light: false });
  await shoot(ide, 390, 844, "dark-phone", { light: false });
  fs.writeFileSync(path.join(dir, `${prefix}-notes.txt`), notes.join("\n"), "utf-8");
  // A 404 of a shell route that is off on the stack is noise. Count what the page threw.
  const errors = notes.filter((n) => /console\.error|pageerror/.test(n)).length;
  const http = notes.filter((n) => /HTTP 5\d\d/.test(n)).length;
  console.log(`${path.basename(dir)}: captures done, ${errors} page errors and ${http} HTTP 5xx in ${prefix}-notes.txt`);
  await browser.close();
})().catch((e) => { console.error(String(e && e.stack || e)); process.exit(1); });
