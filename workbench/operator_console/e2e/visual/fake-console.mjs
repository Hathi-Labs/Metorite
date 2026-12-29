// A stand-in Customer Console for the operator console's SERVER-side reads.
//
// The operator console's pages are server components: `readAiCatalog` fetches
// from CUSTOMER_CONSOLE_URL inside Next, so Playwright's route interception
// never sees it. Pointing that variable here is the only way to render the
// real pages with known data.
//
// The fixtures are the LIVE production payloads, captured 2026-09-22, so what
// renders is what the owner is actually looking at.
import { createServer } from "node:http";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const flag = (name) => process.argv.find((a) => a.startsWith(`--${name}=`))?.slice(name.length + 3);
/** Another lane can hold 8199 on a shared box. */
const PORT = Number(flag("port") ?? 8199);

const here = dirname(fileURLToPath(import.meta.url));
const FIX = JSON.parse(readFileSync(join(here, "fixtures.json"), "utf8"));

// The Usage tab (USG-1). One made-up customer for each state of its read, so one
// run draws them all: /customers/<slug>?tab=usage. USAGE=off is a Console with
// the switch off, which has no customer in it.
const USAGE_OFF = [404, { detail: "usage_off" }];
const USAGE_ORGS = [
  ["kite-works", "Kite Works"],
  ["lark-empty", "Lark Foods"],
  ["wren-since", "Wren Studio"],
  ["robin-unknown", "Robin Press"],
  ["finch-failed", "Finch Motors"],
  // The states of the real use (USG-3).
  ["swan-quiet", "Swan Books"],
  ["heron-stopped", "Heron Travel"],
  ["crane-starts", "Crane Design"],
  ["ibis-half", "Ibis Foods"],
  ["egret-more", "Egret Legal"],
].map(([slug, name]) => ({
  slug, name, status: "active", subscription_status: "active", provider: "manual",
  trial_ends_at: null, current_period_end: "2027-01-15T00:00:00Z", export_until: null,
  credit_balance: "4000", mrr_paise: 1_250_000, live_keys: 1,
  seats: [{ plan_slug: "core", purchased: 25, assigned: 14, available: 11, oversubscribed: false }],
  ...(slug === "crane-starts" && { counts_from: new Date(Date.now() + 5 * 86_400_000).toISOString() }),
}));

/** The real use of a customer (GET /admin/usage/active). All made up. */
function activeOf(query) {
  if (flag("usage") === "off") return USAGE_OFF;
  const slug = query.get("org_slug");
  if (slug === "finch-failed" || slug === "ibis-half") return [500, { detail: "Internal Server Error" }];
  const DAY = 86_400_000;
  // The Console counts in days of India.
  const iso = (ms) => new Date(ms + 5.5 * 3_600_000).toISOString().slice(0, 10);
  const ago = (n) => iso(Date.now() - n * DAY);
  const none = { windowDays: 30, tracking: "on", since: null, lastDay: null, unmeasuredDays: null, minutes: null,
    active: [1, 7, 30].map((days) => ({ days, people: null, before: null, unmeasured: null })), days: [], modules: [], acts: [] };
  if (["robin-unknown", "lark-empty"].includes(slug)) return [200, { ...none, tracking: "never" }];
  if (slug === "crane-starts") return [200, none];
  // Days ago: the first report, the last one, and the days with none between.
  const [begin, end, gaps] = { "wren-since": [12, 0, [5, 6]], "heron-stopped": [90, 9, []] }[slug] ?? [200, 0, []];
  const last = query.get("to") ? Math.max(0, Math.round((Date.parse(ago(0)) - Date.parse(query.get("to"))) / DAY)) : 0;
  const span = query.get("from") ? (Date.parse(query.get("to")) - Date.parse(query.get("from"))) / DAY + 1 : Number(query.get("days") ?? 30);
  const on = (n) => {
    if (n < end || gaps.includes(n)) return null;
    if (slug === "swan-quiet" && n < 7) return 0;
    if (slug === "egret-more") return [0, 6].includes(new Date(ago(n)).getUTCDay()) ? 0 : 3 + (n % 2);
    return [0, 6].includes(new Date(ago(n)).getUTCDay()) ? 3 : 11 + ((n * 7) % 8);
  };
  const days = [];
  // A period after today has no day.
  const ahead = (query.get("from") ?? "") > ago(0);
  if (!ahead) for (let n = Math.min(begin, last + span - 1); n >= last; n--) days.push({ day: ago(n), people: on(n) });
  const measured = days.filter((d) => d.people !== null).length;
  const figures = { "wren-since": [[17, null], [19, null]], "heron-stopped": [[null, null], [18, null]],
    "swan-quiet": [[0, 16], [18, 19]], "egret-more": [[5, 6], [8, 9]] }[slug] ?? [[19, 18], [21, 17]];
  figures.unshift([on(0), on(0) === null ? null : on(1)]);
  const part = days.filter((d) => d.people).length / 30;
  const uses = [["chat", 18, 5210, 1320], ["projects", 15, 4380, 890], ["email", 9, 2140, 610], ["crm", 6, 1260, 240],
    ["custom-app", 5, 610, 88], ["calendar", 4, 190, 71], ["notes", 2, 35, 9]]
    // Fewer people than a full customer, so fewer in each module too.
    .map(([module, people, m, v]) => {
      const few = slug === "egret-more" ? 0.4 : 1;
      return { module, people: Math.ceil(people * few), minutes: Math.round(m * part * few), visits: Math.round(v * part * few) };
    });
  const minutes = uses.reduce((a, m) => a + m.minutes, 0);
  return [200, {
    windowDays: span, tracking: slug === "heron-stopped" ? "stopped" : "on", since: ago(begin), lastDay: ago(end),
    unmeasuredDays: days.length - measured, minutes: measured ? minutes : null, days,
    active: [1, 7, 30].map((n, i) => ({ days: n, people: figures[i][0], before: figures[i][1],
      unmeasured: Array.from({ length: Math.min(n, begin + 1) }, (_, d) => on(d)).filter((p) => p === null).length })),
    modules: part ? uses.map((m) => ({ ...m, share: minutes ? m.minutes / minutes : null })) : [],
    acts: part ? [
      { act: "workflow_run", people: 5, count: Math.ceil(64 * part) }, { act: "app_made", people: 4, count: Math.ceil(12 * part) + 3 },
      { act: "app_published", people: 3, count: 7 }, { act: "person_invited", people: 2, count: 5 },
      { act: "tool_connected", people: 2, count: 3 },
    ] : [],
  }];
}

/** 200 with the counts, or the failure of this customer. */
function usageOf(query) {
  if (flag("usage") === "off") return USAGE_OFF;
  const slug = query.get("org_slug");
  if (slug === "finch-failed") return [500, { detail: "Internal Server Error" }];
  const span = query.get("from")
    ? (Date.parse(query.get("to")) - Date.parse(query.get("from"))) / 86_400_000 + 1
    : Number(query.get("days") ?? 30);
  const last = query.get("to") ? Date.parse(query.get("to")) : Date.now();
  const iso = (ms) => new Date(ms).toISOString().slice(0, 10);
  const empty = slug === "lark-empty";
  // The proof is on record for the last 3 days only, or not on record yet.
  const back = { "wren-since": 2, "robin-unknown": -1, "crane-starts": -5 }[slug];
  const knownFrom = back === undefined ? null : iso(Date.now() - back * 86_400_000);
  const days = Array.from({ length: span }, (_, i) => {
    const at = last - (span - 1 - i) * 86_400_000;
    const weekend = [0, 6].includes(new Date(at).getUTCDay());
    // Nobody worked in the last week, so nobody used AI (USG-3).
    const quiet = slug === "swan-quiet" && at > Date.now() - 7 * 86_400_000;
    return { day: iso(at), people: empty || quiet ? 0 : weekend ? 1 : 5 + ((i * 7) % 6) };
  }).filter((d) => !knownFrom || d.day >= knownFrom);
  const today = back === undefined || back >= 0;
  const counts = !today ? [null, null, null] : empty ? [0, 0, 0] : knownFrom ? [11, 11, 11] : slug === "swan-quiet" ? [span > 7 ? 14 : 0, 0, 14] : [span > 30 ? 16 : span > 7 ? 14 : 11, 11, 14];
  if (days.length === 0) counts[0] = null;
  // The window before this one: a little less, so the tab draws its change.
  const past = iso(last) < iso(Date.now());
  if (past && counts[0]) counts[0] -= 3;
  if (past) for (const d of days) d.people = Math.max(0, d.people - 1);
  // As many calls as the days with people can hold.
  const calls = (n) => Math.round((n * days.filter((d) => d.people).length * (past ? 0.86 : 1)) / 30);
  const idle = counts[0] === 0;
  return [200, {
    windowDays: span, people: counts[0], people7: counts[1], people30: counts[2], knownFrom, days,
    modules: empty || idle || days.length === 0 ? [] : [
      { module: "chat", people: 8, calls: calls(1840) }, { module: "projects", people: 6, calls: calls(611) },
      { module: "custom-app", people: 4, calls: calls(204) }, { module: "crm", people: 1, calls: calls(96) },
      { module: "email", people: 0, calls: calls(2310) },
      { module: "workflows", people: 0, calls: calls(58) },
      { module: null, people: 2, calls: calls(41) },
    ],
  }];
}

/** The Calls tab (task 156): /customers/kite-works?tab=calls. The same model
 *  name comes from two vendors, one call used a backup, and one has no price. */
function callsOf(query) {
  if (query.get("org_slug") === "finch-failed") return [500, { detail: "Internal Server Error" }];
  const seen = query.get("org_slug") === "lark-empty" ? [] : [
    ["tier-fast", "gemini/gemini-3.5-flash", "chat", 1, "crm", "1.8400", "0.0021"],
    ["tier-fast", "vertex_ai/gemini-3.5-flash", "chat", 2, "email", "2.1000", "0.0026"],
    ["tier-pro", "deepseek/deepseek-v4-pro", "chat", 1, "projects", "14.2500", "0.0310"],
    ["tier-stt", "sarvam/saaras:v3", "transcribe", 1, "meetings", "6.0000", null],
  ];
  const sums = (key) => [...new Set(seen.map((c) => c[key]))].map((k) => {
    const rows = seen.filter((c) => c[key] === k);
    const sum = (i) => String(rows.reduce((n, c) => n + Number(c[i] ?? 0), 0));
    return { key: k, calls: rows.length, credits: sum(5), costUsd: rows.some((c) => c[6]) ? sum(6) : null };
  });
  const asked = (c) => ["tier", "model"].every((k, i) => !query.get(k) || query.get(k) === c[i]);
  return [200, {
    orgSlug: query.get("org_slug"), windowDays: 30, tiers: sums(0), models: sums(1), nextCursor: null,
    calls: seen.filter(asked).map(([tier, model, task, rank, module, credits, costUsd], i) => ({
      id: `call-${i}`, hour: new Date(Math.floor(Date.now() / 36e5 - i) * 36e5).toISOString(),
      tier, model, task, rank, backup: rank > 1, module, credits, costUsd,
      costSource: costUsd ? "vendor" : null, byok: false,
      inputTokens: 900, outputTokens: 240, cachedTokens: 0, quantity: null, unit: null,
    })),
  }];
}

// The made-up people, price list and credits of a customer, so the People and
// Billing tabs draw rows.
const ROSTER = [
  ["asha.rao", "owner", "active"], ["ben.cole", "admin", "active"], ["dev.nair", "member", "active"],
  ["mira.shah", "member", "active"], ["tom.reed", "member", "invited"],
].map(([who, role, status], i) => ({
  email: `${who}@kite.example`, role, status, seats: i < 4 ? [{ plan_slug: "core", name: "Core" }] : [],
}));
const LEDGER = { entries: [
  { delta: "4000", reason: "grant", ref: "demo-1", created_at: "2026-12-15T06:00:00Z" },
  { delta: "-182.5", reason: "usage", ref: null, created_at: "2026-12-14T06:00:00Z" },
] };

const byPath = new Map([
  ["/billing/catalog", { plans: [{ slug: "core", name: "Core", kind: "seat", price_paise: 50000, sort_order: 1 }] }],
  ["/credits/ledger", LEDGER],
  ["/keys", { keys: [{ prefix: "demo_1", label: "Demo", created_at: "2026-12-01T06:00:00Z", revoked: false }] }],
  ["/billing/summary", {
    members: ROSTER,
    credit_lots: [{ id: 1, source: "grant", credits: "4000", credits_used: "182.5", remaining: "3817.5", price_paid_inr: null, expires_at: null }],
  }],
  ["/catalog/models", FIX["catalog/models"]],
  ["/providers/credentials", FIX["providers/credentials?include_revoked=true"]],
  ["/orgs", { ...FIX["orgs"], organizations: [...USAGE_ORGS, ...FIX["orgs"].organizations] }],
  ["/activity/actions", { actions: ["refused", "key.issue", "catalog.profile"] }],
  ["/activity", { activity: [], next_cursor: null }],
  ["/operators", { operators: [] }],
  // `--unrouted=off` is the state of a Console that does not record (task 711).
  ["/signins/unrouted", flag("unrouted") === "off" ? { recording: false, truncated: false, signins: [] } : {
    recording: true, truncated: false,
    signins: Array.from({ length: 7 }, (_, n) => ({
      email: n === 1 ? "a.very.long.first.and.last.name@a-long-company-name.example" : `person${n}@example.com`,
      box: n % 2 ? "aroh" : "gateway", attempts: n === 0 ? 12 : 1,
      first_seen_at: "2026-12-20T05:00:00+00:00", last_seen_at: `2026-12-2${8 - n}T09:3${n}:00+00:00`,
    })),
  }],
  ["/operators/session", { method: "session", actor: "demo.staff@example.com", role: "admin" }],
  ["/operators/elevate", { elevated: false, can_elevate: false, required: false }],
  ["/providers/spend", { rows: [] }],
  // Provider balance & health (2026-09-28). Shaped on the production outage:
  // DeepSeek out (vendor flag false, balance -0.05, twelve 402s), and the
  // AI/ML API reseller low. Plus a vendor with no balance probe, which must
  // draw a NEUTRAL chip. This state also raises the site-wide danger banner.
  ["/providers/health", {
    providers: [
      { provider: "deepseek", status: "out",
        reason: "The vendor reports that this account cannot serve calls.",
        balance: "-0.05", currency: "USD", available: false,
        balance_checked_at: "2026-09-28T10:00:00+00:00", probe_status: "ok",
        probe_error: null, probe_attempted_at: "2026-09-28T10:00:00+00:00",
        balance_exposed: true, threshold: "5", days_left: null,
        cost_7d_usd: "1.2", last_refusal_status: 402,
        last_refusal_at: "2026-09-28T10:01:00+00:00", refusals_24h: 12,
        server_errors_24h: 0 },
      { provider: "aimlapi", status: "low",
        reason: "The balance is under the low line of 5 USD.",
        balance: "3.2", currency: "USD", available: null,
        balance_checked_at: "2026-09-28T10:00:00+00:00", probe_status: "ok",
        probe_error: null, probe_attempted_at: "2026-09-28T10:00:00+00:00",
        balance_exposed: true, threshold: "5", days_left: "2.5",
        cost_7d_usd: "9", last_refusal_status: null, last_refusal_at: null,
        refusals_24h: 0, server_errors_24h: 0 },
      { provider: "groq", status: "unknown",
        reason: "This vendor does not expose its balance. Watch for refusals.",
        balance: null, currency: null, available: null,
        balance_checked_at: "2026-09-28T10:00:00+00:00",
        probe_status: "not_exposed",
        probe_error: "this vendor exposes no balance we can read",
        probe_attempted_at: "2026-09-28T10:00:00+00:00",
        balance_exposed: false, threshold: null, days_left: null,
        cost_7d_usd: null, last_refusal_status: null, last_refusal_at: null,
        refusals_24h: 0, server_errors_24h: 0 },
    ],
    low_usd_default: "5",
    probe_minutes: 30,
  }],
  // WS-50: the fleet usage read with the migration 036 split. Shaped so the
  // customer page draws every case at once: bought and free credits, a part
  // spent before draws began (an ESTIMATE), and a saved credit price.
  ["/admin/usage/orgs", {
    windowDays: 30, total: 1, shown: 1, silentSlugs: [],
    unbilledOrgs: 0, unbilledCallsTotal: 0, unbilledTokensTotal: 0,
    drawsSince: "2026-10-09T06:00:00+00:00",
    inrPerCredit: "1.00", usdToInr: "85.00",
    rows: [
      { slug: "hathi-labs-llp", name: "Hathi Labs LLP", calls: 4261,
        credits: "8583.34", members: 3, costUsd: "9.9700", balance: "4022.81",
        lastSeen: "2026-10-09T05:00:00+00:00", marginRatio: "860.92",
        costedShare: "1", runwayDays: 12, silent: false, refusals: 2,
        unbilledCalls: 1, unbilledTokens: 1840,
        paidCredits: "1200.0000", paidValueInr: "1440.00",
        unpricedPaidCredits: "0", freeCredits: "300.0000",
        unbackedCredits: "0", lifePaidUsed: "6000.0000",
        lifePaidValueInr: "7200.00", lifeFreeUsed: "2000.0000",
        creditsLast7Days: "2346.50" },
    ],
  }],
  ["/admin/usage/daily", {
    windowDays: 30,
    days: Array.from({ length: 30 }, (_, i) => ({
      day: new Date(Date.UTC(2026, 8, 10 + i)).toISOString().slice(0, 10),
      calls: 100 + ((i * 37) % 90),
      credits: String(200 + ((i * 53) % 160)),
    })),
  }],
  // Usage slice 3: one customer's breakdown. Shaped on production's first
  // five metered calls (2026-09-24), plus the cases the panel must draw: an
  // app with two agents, a gap named "unattributed", a LOSS, a margin with no
  // credit price (null), and a person list CUT below its total.
  ["/admin/usage/breakdown", {
    orgSlug: "hathi-labs-llp",
    windowDays: 30,
    apps: [
      { app: "projects", calls: 5, credits: "81.4040", costUsd: "0.01417135",
        realisedMargin: "0.98",
        agents: [
          { agent: "projects-assistant", calls: 4, credits: "65.0000",
            costUsd: "0.01100000", realisedMargin: "0.98" },
          { agent: "task-manager", calls: 1, credits: "16.4040",
            costUsd: "0.00317135", realisedMargin: "0.98" },
        ] },
      { app: "email", calls: 2, credits: "0.0100", costUsd: "0.00040000",
        realisedMargin: "-2.88",
        agents: [{ agent: "email-assistant", calls: 2, credits: "0.0100",
                   costUsd: "0.00040000", realisedMargin: "-2.88" }] },
      { app: "unattributed", calls: 2, credits: "0.4325", costUsd: "0.00059576",
        realisedMargin: null,
        agents: [{ agent: "unattributed", calls: 2, credits: "0.4325",
                   costUsd: "0.00059576", realisedMargin: null }] },
    ],
    members: [
      { member: "asha.rao@northwind.example", calls: 7, credits: "81.4140",
        costUsd: "0.01457135", realisedMargin: "0.98" },
      { member: "unattributed", calls: 2, credits: "0.4325",
        costUsd: "0.00059576", realisedMargin: null },
    ],
    appsTotal: 3,
    membersTotal: 14,
  }],
]);

createServer((req, res) => {
  const path = req.url.split("?")[0];
  let body = byPath.get(path);
  res.setHeader("content-type", "application/json");
  if (path === "/admin/usage/status") {
    [res.statusCode, body] = flag("usage") === "off" ? USAGE_OFF : [200, { on: true }];
  }
  if (path === "/admin/usage/people") {
    [res.statusCode, body] = usageOf(new URL(req.url, "http://rig").searchParams);
  }
  if (path === "/admin/usage/active") {
    [res.statusCode, body] = activeOf(new URL(req.url, "http://rig").searchParams);
  }
  if (path === "/admin/usage/calls") {
    [res.statusCode, body] = callsOf(new URL(req.url, "http://rig").searchParams);
  }
  if (body === undefined) {
    res.statusCode = 404;
    res.end(JSON.stringify({ detail: `fake console has no ${path}` }));
    return;
  }
  res.end(JSON.stringify(body));
}).listen(PORT, "127.0.0.1", () => console.log(`fake console on ${PORT}`));
