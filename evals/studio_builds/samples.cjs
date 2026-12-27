// Read only. For each object of one built app, read object:<o>.list through the IDE preview door and
// compare the rows with the samples of the manifest. A row that differs from Mira's own sample is a
// swapped row (round 3, T2). It also prints the viewer that the preview gives the screen (round 4, H1).
//
//   STUDIO_EVAL_APP=http://127.0.0.1:3409 node samples.cjs <app dir> [prefix]
//
// It writes <app dir>/<prefix>-samples.txt and prints the same lines.
const fs = require("fs");
const path = require("path");
const { playwright, appUrl, LAUNCH, newPage, settle, paintedFrame } = require("./lib.cjs");

(async () => {
  const [dir, prefix = "r5"] = process.argv.slice(2);
  if (!dir) { console.error("usage: node samples.cjs <app dir> [prefix]"); process.exit(2); }
  const APP = appUrl();
  const pkg = fs.readFileSync(path.join(dir, "pkg"), "utf-8").trim();
  const res = await fetch(`${APP}/api/studio/packages/${pkg}`);
  const data = await res.json().catch(() => ({}));
  const man = (data.package && data.package.manifest) || data.manifest || {};
  fs.writeFileSync(path.join(dir, "package-record.json"), JSON.stringify(data, null, 2), "utf-8");
  const lines = [];
  const say = (l) => { lines.push(l); console.log(l); };
  const { chromium } = playwright();
  const browser = await chromium.launch(LAUNCH);
  const p = await newPage(browser, 1600, 1000);
  await p.goto(`${APP}/studio/build?pkg=${pkg}`, { waitUntil: "domcontentloaded", timeout: 90000 }).catch(() => {});
  const { frame: fr } = await paintedFrame(p, 100000);
  await settle(p);
  if (!fr) {
    say(`${path.basename(dir)}: no frame`);
  } else {
    const me = await fr.evaluate(() => { try { return JSON.stringify(window.cc && window.cc.me ? window.cc.me : null); } catch (e) { return "ERR"; } });
    say(`viewer (window.cc.me) = ${me}`);
    for (const o of man.objects || []) {
      const own = o.samples || [];
      const rows = await fr.evaluate(async (a) => {
        try { const r = await window.cc.door.read({ action: a }); return Array.isArray(r) ? r : (r && Array.isArray(r.rows) ? r.rows : []); } catch (e) { return "ERR " + (e && e.message); }
      }, `object:${o.name}.list`);
      if (!Array.isArray(rows)) { say(`${o.name}: ${rows}`); continue; }
      const swapped = [];
      rows.forEach((r, i) => {
        const s = own[i];
        if (!s) return;
        const k = Object.keys(s).find((key) => typeof s[key] === "string" && s[key].length > 3);
        if (k && r[k] !== s[k]) swapped.push(`s${i + 1}(${k}: own="${String(s[k]).slice(0, 30)}" shown="${String(r[k]).slice(0, 30)}")`);
      });
      say(`${o.name}: own=${own.length} shown=${rows.length} swapped=${swapped.length}${swapped.length ? " " + swapped.slice(0, 3).join(" | ") : ""}`);
      if (rows[0]) say(`   first shown: ${JSON.stringify(rows[0]).slice(0, 400)}`);
    }
  }
  fs.writeFileSync(path.join(dir, `${prefix}-samples.txt`), lines.join("\n"), "utf-8");
  await browser.close();
})().catch((e) => { console.error(String(e && e.stack || e)); process.exit(1); });
