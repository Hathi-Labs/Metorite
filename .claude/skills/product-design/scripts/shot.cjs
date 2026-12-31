// Pictures of a mock: each screen in light, dark and at 390 px.
// Copy this file beside the index.html of the mock. Run it from
// workbench/control_plane, which has Playwright:
//   node ux-shots/<name>/shot.cjs overview status
// The mock shows a screen by its hash (#overview) and dark mode by ?dark.
const path = require("path");
const { pathToFileURL } = require("url");
const { chromium } = require(require.resolve("playwright", { paths: [process.cwd()] }));

(async () => {
  const views = process.argv.slice(2);
  if (!views.length) throw new Error("Name the screens, for example: node shot.cjs overview status");
  const url = pathToFileURL(path.join(__dirname, "index.html")).href;
  const browser = await chromium.launch();
  let bad = 0;
  await Promise.all(
    views.flatMap((view, i) =>
      [["", 1360, ""], ["?dark", 1360, "-dark"], ["", 390, "-phone"]].map(async ([query, width, tail]) => {
        const name = `${i + 1}-${view}${tail}`;
        const page = await browser.newPage({ viewport: { width, height: 860 } });
        page.on("pageerror", (e) => { bad++; console.log(name, e.message); });
        await page.goto(`${url}${query}#${view}`);
        const over = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
        if (over > 0) { bad++; console.log(name, `is ${over} px too wide`); }
        await page.screenshot({ path: path.join(__dirname, `${name}.png`), fullPage: true });
      }),
    ),
  );
  await browser.close();
  console.log(bad ? `${bad} fault(s)` : "done");
  process.exitCode = bad ? 1 : 0;
})();
