// Captures of the board and the setup check. Usage: node cap.mjs <outdir> [label]
import { chromium } from "/home/vj/wt-crm-tidy-stages/workbench/control_plane/node_modules/playwright/index.mjs";
import fs from "node:fs";
const OUT = process.argv[2]; fs.mkdirSync(OUT, { recursive: true });
const APP = "http://127.0.0.1:3421";
const b = await chromium.launch({ args: ["--disable-dev-shm-usage", "--disable-gpu"] });
async function setup(pg) {
  await pg.goto(`${APP}/crm?tab=deals&layout=board`, { waitUntil: "domcontentloaded", timeout: 120000 });
  await pg.getByText("Skip for now").first().click({ timeout: 8000 }).catch(() => {});
  await pg.getByRole("button", { name: "Use Metorite" }).first().click({ timeout: 8000 }).catch(() => {});
  await pg.waitForTimeout(3000);
}
const look = async (pg, { mode, compact, accent }) => {
  await pg.evaluate(({ mode, compact, accent }) => {
    const d = document.documentElement;
    d.classList.toggle("light", mode === "light"); d.classList.toggle("dark", mode === "dark");
    localStorage.setItem("theme", mode);
    d.style.setProperty("--ui-scale", compact ? "0.92" : "1");
    if (accent) for (const p of ["--primary", "--ring", "--sidebar-primary", "--primary-fill"]) d.style.setProperty(p, accent);
  }, { mode, compact, accent });
  await pg.waitForTimeout(600);
};
const shots = [
  ["deals-board", "/crm?tab=deals&layout=board"],
  ["leads-board", "/crm?tab=leads&layout=board"],
  ["settings-stages", "/crm?tab=settings&section=lead-statuses"],
];
const sizes = [[1440, 900, "1440"], [390, 844, "390"]];
const looks = [
  ["dark", { mode: "dark" }],
  ["light", { mode: "light" }],
  ["compact-accent", { mode: "light", compact: true, accent: "oklch(0.65 0.2 40)" }],
];
const only = process.argv[3];
async function options(pg, name, wl) {
  const btn = pg.getByRole("button", { name: "Board options" }).first();
  await btn.click({ timeout: 8000 }).catch(() => console.log("no board options"));
  await pg.waitForTimeout(500);
  await pg.screenshot({ path: `${OUT}/${name}-${wl}-options.png` });
  await pg.getByRole("button", { name: "Keep Won and Lost in the saved order" }).click({ timeout: 8000 }).catch(() => console.log("no keep option"));
  await pg.keyboard.press("Escape");
  await pg.waitForTimeout(600);
  await pg.screenshot({ path: `${OUT}/${name}-${wl}-keep-order.png` });
  await btn.click().catch(() => {}); await pg.waitForTimeout(300);
  await pg.getByRole("button", { name: "Keep Won and Lost in the saved order" }).click().catch(() => {});
  await pg.keyboard.press("Escape"); await pg.waitForTimeout(300);
}
for (const [w, h, wl] of sizes) {
  const ctx = await b.newContext({ viewport: { width: w, height: h } });
  const pg = await ctx.newPage();
  await setup(pg);
  for (const [name, path] of shots) {
    if (only && !name.includes(only)) continue;
    await pg.goto(APP + path, { waitUntil: "domcontentloaded", timeout: 90000 });
    await pg.waitForTimeout(5000);
    for (const [ln, lk] of looks) {
      if (wl === "390" && ln === "compact-accent" ) continue;
      await look(pg, lk);
      await pg.screenshot({ path: `${OUT}/${name}-${wl}-${ln}.png` });
      if (name.endsWith("board") && wl === "1440") {
        await pg.evaluate(() => { const el = document.querySelector('[data-guide="crm.pipeline"]'); const sc = [el, ...(el?.querySelectorAll("*") ?? [])].find((e) => e && e.scrollWidth > e.clientWidth + 20); if (sc) sc.scrollLeft = sc.scrollWidth; });
        await pg.waitForTimeout(400);
        await pg.screenshot({ path: `${OUT}/${name}-${wl}-${ln}-end.png` });
        await pg.evaluate(() => { const el = document.querySelector('[data-guide="crm.pipeline"]'); const sc = [el, ...(el?.querySelectorAll("*") ?? [])].find((e) => e && e.scrollLeft > 0); if (sc) sc.scrollLeft = 0; });
      }
    }
  }
  for (const name of ["deals-board", "leads-board"]) {
    if (only && !name.includes(only)) continue;
    await pg.goto(APP + `/crm?tab=${name.split("-")[0]}&layout=board`, { waitUntil: "domcontentloaded", timeout: 90000 });
    await pg.waitForTimeout(4000); await look(pg, { mode: "light" });
    await options(pg, name, wl);
  }
  await ctx.close();
}
await b.close();
