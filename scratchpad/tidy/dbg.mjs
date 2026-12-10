import { chromium } from "/home/vj/wt-crm-tidy-stages/workbench/control_plane/node_modules/playwright/index.mjs";
import { execSync } from "node:child_process";
const env = Object.fromEntries(execSync("bash scripts/dev_up.sh --env", { cwd: process.env.HOME + "/wt-crm-tidy-stages" }).toString().split("\n").filter((l) => l.startsWith("export ")).map((l) => { const [k, ...v] = l.slice(7).split("="); return [k, v.join("=")]; }));
const call = async (m, p, body) => (await fetch(env.DEV_UP_GATEWAY_URL + p, { method: m, headers: { Authorization: "Bearer " + env.DEV_UP_GATEWAY_TOKEN, "X-User-Email": "dev@fracktal.in", "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined })).json();
const all = await call("GET", "/crm/statuses/lead");
const by = Object.fromEntries(all.map((s) => [s.name, s]));
await call("PATCH", `/crm/statuses/lead/${by["Rejected"].id}`, { type: "open", probability: 0 });
await call("PATCH", `/crm/statuses/lead/${by["Re-Evaluate"].id}`, { position: 5 });
await call("PATCH", `/crm/statuses/lead/${by["New Leads (web)"].id}`, { name: "New Leads" });
const b = await chromium.launch({ args: ["--disable-dev-shm-usage", "--disable-gpu"] });
const pg = await (await b.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
await pg.goto("http://127.0.0.1:3421/crm?tab=settings&section=lead-statuses", { waitUntil: "domcontentloaded", timeout: 90000 });
await pg.waitForTimeout(5000);
await pg.getByRole("button", { name: "Mark as Lost" }).click();
for (const ms of [200, 600, 1500, 3000]) { await pg.waitForTimeout(ms); console.log(ms, JSON.stringify(await pg.locator("[data-stage-tidy]").innerText())); console.log(await pg.locator("[data-mark-line]").count(), (await pg.locator("[data-mark-line]").allInnerTexts()).join("|")); }
await b.close();
