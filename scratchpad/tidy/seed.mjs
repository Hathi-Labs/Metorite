// Seeds the dev tenant through the routes, with a Lost stage first (like Fracktal).
import { execSync } from "node:child_process";
const env = Object.fromEntries(execSync("bash scripts/dev_up.sh --env", { cwd: process.env.HOME + "/wt-crm-tidy-stages" }).toString().split("\n").filter((l) => l.startsWith("export ")).map((l) => { const [k, ...v] = l.slice(7).split("="); return [k, v.join("=")]; }));
const G = env.DEV_UP_GATEWAY_URL, T = env.DEV_UP_GATEWAY_TOKEN;
const api = async (method, path, body) => {
  const r = await fetch(G + path, { method, headers: { Authorization: "Bearer " + T, "X-User-Email": "dev@fracktal.in", "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  const t = await r.text(); let j = null; try { j = JSON.parse(t); } catch {}
  if (r.status >= 400) console.log(method, path, r.status, t.slice(0, 300));
  return j;
};
const mk = async (kind, name, type, position, probability) => {
  const have = (await api("GET", `/crm/statuses/${kind}`)).find((s) => s.name === name);
  if (have) return have;
  return api("POST", `/crm/statuses/${kind}`, { name, type, position, ...(probability !== undefined ? { probability } : {}) });
};
const re = await mk("lead", "Re-Evaluate", "lost", 5, 0);
const rej = await mk("lead", "Rejected", "open", 80, 0);
const nl = await mk("lead", "New Lead", "open", 12, 0);
const nls = await mk("lead", "New Leads", "open", 13, 0);
const leads = (await api("GET", "/crm/statuses/lead"));
const newS = leads.find((s) => s.name === "New");
const names = ["Asha", "Ravi", "Meena", "Kiran", "Dev", "Sana", "Omar", "Lata", "Vik", "Zoya"];
let n = 0;
for (const [s, count] of [[rej, 14], [re, 3], [newS, 6], [nl, 2], [nls, 3]]) {
  for (let i = 0; i < count; i++) await api("POST", "/crm/leads", { last_name: `${names[n % 10]} ${s.name} ${++n}`, company: `Kite ${n}`, status_id: s.id });
}
const dre = await mk("deal", "Re-Evaluate", "lost", 5, 0);
const deals = await api("GET", "/crm/statuses/deal");
const first = deals.find((s) => s.type === "open") ;
const won = deals.find((s) => s.type === "won");
for (const [s, count] of [[dre, 2], [first, 4], [won, 2]]) for (let i = 0; i < count; i++) await api("POST", "/crm/deals", { name: `Deal ${s.name} ${++n}`, status_id: s.id, amount: 100000 * (i + 1) });
console.log("lead", (await api("GET", "/crm/statuses/lead")).map((s) => `${s.name}:${s.type}:${s.position}`).join(" | "));
console.log("deal", (await api("GET", "/crm/statuses/deal")).map((s) => `${s.name}:${s.type}:${s.position}`).join(" | "));
