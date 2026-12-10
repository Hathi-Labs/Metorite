import { chromium } from "/home/vj/wt-crm-tidy-stages/workbench/control_plane/node_modules/playwright/index.mjs";
import { execSync } from "node:child_process";
import fs from "node:fs";
const OUT = process.argv[2]; fs.mkdirSync(OUT, { recursive: true });
const env = Object.fromEntries(execSync("bash scripts/dev_up.sh --env", { cwd: process.env.HOME + "/wt-crm-tidy-stages" }).toString().split("\n").filter((l) => l.startsWith("export ")).map((l) => { const [k, ...v] = l.slice(7).split("="); return [k, v.join("=")]; }));
const G = env.DEV_UP_GATEWAY_URL, T = env.DEV_UP_GATEWAY_TOKEN;
const api = async (path) => (await fetch(G + path, { headers: { Authorization: "Bearer " + T, "X-User-Email": "dev@fracktal.in" } })).json();
const st = async (name) => (await api("/crm/statuses/lead")).find((s) => s.name === name);
const call = async (m, p, body) => (await fetch(G + p, { method: m, headers: { Authorization: "Bearer " + T, "X-User-Email": "dev@fracktal.in", "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined })).json();
{ const all = await call("GET", "/crm/statuses/lead"); const by = Object.fromEntries(all.map((s) => [s.name, s]));
  await call("PATCH", `/crm/statuses/lead/${by["Rejected"].id}`, { type: "open", probability: 0 });
  await call("PATCH", `/crm/statuses/lead/${by["Re-Evaluate"].id}`, { position: 5 });
  await call("PATCH", `/crm/statuses/lead/${by["Qualified"].id}`, { position: 40 });
  await call("PATCH", `/crm/statuses/lead/${by["Lost"].id}`, { position: 50 }); }

const log = async (m) => console.log(m);
const b = await chromium.launch({ args: ["--disable-dev-shm-usage", "--disable-gpu"] });
const pg = await (await b.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
const APP = "http://127.0.0.1:3421";
await pg.goto(APP + "/crm?tab=settings&section=lead-statuses", { waitUntil: "domcontentloaded", timeout: 90000 });
await pg.waitForTimeout(5000);

log("before: rejected " + JSON.stringify((({type,probability,position})=>({type,probability,position}))(await st("Rejected"))));
// 1. Mark as Lost
await pg.getByRole("button", { name: "Mark as Lost" }).click();
await pg.waitForTimeout(2500);
await pg.screenshot({ path: `${OUT}/apply-lost.png` });
log("after mark: " + JSON.stringify((({type,probability})=>({type,probability}))(await st("Rejected"))));
await pg.getByRole("button", { name: "Undo" }).first().click().catch(() => log("no undo button"));
await pg.waitForTimeout(2500);
log("after undo: " + JSON.stringify((({type,probability})=>({type,probability}))(await st("Rejected"))));
// 2. Move to the end
await pg.getByRole("button", { name: "Move to the end" }).click();
await pg.waitForTimeout(2500);
log("after move: " + (await api("/crm/statuses/lead")).map((s) => `${s.name}:${s.position}`).join(" "));
await pg.screenshot({ path: `${OUT}/apply-order.png` });
await pg.getByRole("button", { name: "Undo" }).first().click().catch(() => log("no undo button 2"));
await pg.waitForTimeout(2500);
log("after undo: " + (await api("/crm/statuses/lead")).map((s) => `${s.name}:${s.position}`).join(" "));
// 3. Rename
await pg.getByRole("button", { name: /^Rename/ }).first().click();
await pg.waitForTimeout(800);
await pg.screenshot({ path: `${OUT}/rename-dialog.png` });
await pg.getByLabel("Stage name").fill("New Leads (web)");
await pg.getByRole("button", { name: "Save name" }).click();
await pg.waitForTimeout(2500);
log("after rename: " + (await api("/crm/statuses/lead")).map((s) => s.name).join(" | "));
await pg.screenshot({ path: `${OUT}/apply-rename.png` });
await pg.getByRole("button", { name: "Undo" }).first().click().catch(() => log("no undo 3"));
await pg.waitForTimeout(2500);
log("after undo: " + (await api("/crm/statuses/lead")).map((s) => s.name).join(" | "));
const after = await api("/crm/change-history?page=1&page_size=8");
log("changes: " + JSON.stringify(after).slice(0, 100));
log((after.rows ?? after.items ?? after.changes ?? []).slice(0, 8).map((c) => `${c.summary} | undone=${c.undone ?? c.undone_at ?? ""}`).join("\n"));
await b.close();
