import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { limitSpoken, limitWords, limitsOfSessions, parseAgentMachines, resetClock, switchAccountWords } from "../lib/agentMachines";
import { buildLensModel } from "../lib/agentLenses";
import { BEN, fleet, mapOf, session } from "../lib/agentLensesFixtures";
import type { MachinesRead } from "../lib/useAgentMachines";
import { machineSelection, selectionNodeId, selectionNodeIds } from "./AgentDetails";
import { AgentLenses, type AgentLensesProps } from "./AgentLenses";
import { afterRead } from "../lib/useAgentMachines";
import { ACCOUNT_DOUBLE_USE_TEXT } from "../lib/agentAccounts";
import { MachinesAside, MachinesBody } from "./MachinesPanel";

const NOW = Date.parse("2026-11-30T12:00:00Z");
const row = (id: string, over: Record<string, unknown> = {}) => ({
  connection_id: id,
  member_email: "ana@x.test",
  reported_at: "2026-11-30T11:59:30Z",
  offline: false,
  mem_free_mb: 4000,
  disk_free_mb: 1,
  load_1m: 1,
  sessions: 2,
  quota_state: "ok",
  leases: {},
  idle_counts: {},
  ...over,
});
const ready = (rows: unknown[]): MachinesRead => ({ kind: "ready", data: parseAgentMachines({ machines: rows })! });
const body = (read: MachinesRead, over: Record<string, unknown> = {}) =>
  renderToStaticMarkup(createElement(MachinesBody, { read, nowMs: NOW, nameOf: (e: string) => e, pickedId: null, onPick: () => {}, onRetry: () => {}, ...over }));

const FIVE = [
  row("free", { host_label: "Free box", mem_total_mb: 16000, mem_free_mb: 12000, cpu_pct: 20, disk_busy_pct: 5, room_for: 4, room_limit: "ram" }),
  row("quota", { host_label: "Quota box", mem_total_mb: 16000, mem_free_mb: 3000, cpu_pct: 75, disk_busy_pct: 10, quota_state: "near_limit", room_for: 0, room_limit: "quota" }),
  row("disk", { host_label: "Disk box", mem_total_mb: 16000, mem_free_mb: 8000, cpu_pct: 30, disk_busy_pct: 95, room_for: 0, room_limit: "disk" }),
  row("off", { host_label: "Old box", offline: true, reported_at: "2026-11-30T11:48:00Z" }),
  row("bare", {}),
];

describe("the Machines panel (MCAP-3)", () => {
  it("lists the machines in order: room first, no figure next, offline last and muted", () => {
    const out = body(ready(FIVE));
    const ids = [...out.matchAll(/data-machine-row="([^"]+)"/g)].map((m) => m[1]);
    expect(ids).toEqual(["free", "disk", "quota", "bare", "off"]);
    expect(out).toContain("Room for 4");
    expect(out).not.toContain("limited by");
    expect(out).toContain("Offline 12 min");
    expect(out).toContain('data-machine-offline=""');
  });
  it("draws three bars in the tone rule, and 'Not reported' for a figure that the box did not send", () => {
    const out = body(ready(FIVE));
    const tonesOf = (id: string) => {
      const part = out.slice(out.indexOf(`data-machine-row="${id}"`));
      const end = part.indexOf("</li>");
      return [...part.slice(0, end).matchAll(/data-machine-bar="([^"]+)" data-machine-tone="([^"]+)"/g)].map((m) => `${m[1]}:${m[2]}`);
    };
    expect(tonesOf("free")).toEqual(["CPU:ok", "RAM:ok", "Disk busy:ok"]);
    // CPU 75 warns, RAM 13000 of 16000 is 81 percent and warns, disk 10 is ok.
    expect(tonesOf("quota")).toEqual(["CPU:warning", "RAM:warning", "Disk busy:ok"]);
    // Disk 95 is critical, and critical uses the destructive tone.
    expect(tonesOf("disk")).toEqual(["CPU:ok", "RAM:ok", "Disk busy:critical"]);
    expect(tonesOf("bare")).toEqual(["CPU:none", "RAM:none", "Disk busy:none"]);
    expect(out).toContain("bg-destructive");
    expect(out).toContain("bg-warning");
    const bare = out.slice(out.indexOf('data-machine-row="bare"'));
    expect(bare.slice(0, bare.indexOf("</li>"))).toContain("Not reported");
  });
  it("shows the quota chip, with the warning tone for near_limit", () => {
    const out = body(ready(FIVE));
    expect(out).toContain("Quota near limit");
    expect(out).toContain("Quota ok");
    expect(out).toContain("bg-warning/10 text-warning");
  });
  it("shows the agent count and the owner name", () => {
    const out = body(ready([row("a", { host_label: "X", sessions: 1 })]), { nameOf: () => "Ana Rao" });
    expect(out).toContain("1 agent<");
    expect(out).toContain("Ana Rao");
  });
  it("marks the picked row, and says loading, failure and empty in plain words", () => {
    expect(body(ready(FIVE), { pickedId: "disk" })).toMatch(/data-machine-row="disk"/);
    expect(body({ kind: "error" })).toContain("The machines could not be read");
    expect(body({ kind: "loading" })).toContain('aria-busy="true"');
    expect(body(ready([]))).toContain("No machine reports yet.");
  });
});

describe("the Machines dock (MCAP-3)", () => {
  it("draws the title, the copy, a close button and the rows, with no scrim, on a screen with the dock", () => {
    const out = renderToStaticMarkup(
      createElement(MachinesAside, { read: ready(FIVE), nowMs: NOW, nameOf: (e: string) => e, pickedId: null, onPick: () => {}, onRetry: () => {}, onClose: () => {} }),
    );
    expect(out).toContain('data-agent-dock="machines"');
    expect(out).toContain("Your machines. An admin sees every machine in the organization.");
    expect(out).toContain("Close the machines");
    expect(out).toContain('data-machine-row="free"');
    expect(out).not.toContain("backdrop");
  });
});

describe("the Machines button on the map (MCAP-3)", () => {
  const lenses = (over: Partial<AgentLensesProps> = {}) =>
    renderToStaticMarkup(
      createElement(AgentLenses, { read: { kind: "ready", map: fleet() }, onOpenTask: () => {}, emptyCopy: "None.", nowMs: NOW, phone: false, viewerEmail: BEN.email, ...over }),
    );
  it("hides the button when the read answers 404 (the flag is off)", () => {
    expect(lenses({ machinesRead: { kind: "off" } })).not.toContain("data-agent-machines-button");
    expect(lenses({ machinesRead: { kind: "loading" } })).not.toContain("data-agent-machines-button");
  });
  it("shows 'Machines (n)' when the read is ready, on the desktop and on the phone", () => {
    const read = ready(FIVE);
    expect(lenses({ machinesRead: read })).toContain("Machines (5)");
    expect(lenses({ machinesRead: read, phone: true })).toContain("Machines (5)");
  });
  it("keeps the button after a failed read, with no count", () => {
    const out = lenses({ machinesRead: { kind: "error" } });
    expect(out).toContain("data-agent-machines-button");
    expect(out).not.toContain("Machines (");
  });
});

describe("a row click lights the agents of the machine (MCAP-3, rule 4)", () => {
  const map = mapOf([
    session("a1", { host: "Free box", host_kind: "computer", host_source: "reported" }),
    session("a2", { host: "Free box", host_kind: "computer", host_source: "reported" }),
    session("a3", { host: "Other", host_kind: "computer", host_source: "reported" }),
  ]);
  const model = buildLensModel(map, new Map(), { email: "ana@x.test" });
  const selection = machineSelection(model.byId.get("a1")!);
  it("lights the cards of the agents of the machine while the panel shows it", () => {
    expect([...selectionNodeIds(model, selection, true)].sort()).toEqual(["s:a1", "s:a2"]);
  });
  it("lights the agents of that member on that label, also for a padded host, and not another member", () => {
    const m2 = buildLensModel(
      mapOf([
        session("a1", { host: "Free box", host_kind: "computer", host_source: "reported" }),
        session("a2", { host: " free box ", host_kind: "computer", host_source: "reported" }),
        session("b1", { person: "ben@x.test", host: "Free box", host_kind: "computer", host_source: "reported" }),
      ]),
      new Map(),
      { email: "ana@x.test" },
    );
    const sel = machineSelection(m2.byId.get("a1")!);
    const picked = { member_email: "ana@x.test", host_label: "FREE BOX" };
    expect([...selectionNodeIds(m2, sel, true, picked)].sort()).toEqual(["s:a1", "s:a2"]);
  });
  it("lights nothing once the panel is closed, and the ring of one node stays null for a machine", () => {
    expect(selectionNodeIds(model, selection, false).size).toBe(0);
    expect(selectionNodeId(selection)).toBeNull();
  });
  it("lights the one node of another selection as before, and nothing for no selection", () => {
    expect([...selectionNodeIds(model, { kind: "session", id: "a3" }, true)]).toEqual(["s:a3"]);
    expect(selectionNodeIds(model, null, true).size).toBe(0);
  });
});


describe("a picked machine dims the other cards (MCAP-3)", () => {
  it("dims every node but the lit agents, and nothing when no machine is picked", async () => {
    const { isDimmed } = await import("./AgentGraphLens");
    const lit = new Set(["s:a1", "s:a2"]);
    expect(isDimmed("s:a3", null, lit)).toBe(true);
    expect(isDimmed("p:ana", null, lit)).toBe(true);
    expect(isDimmed("s:a1", null, lit)).toBe(false);
    expect(isDimmed("s:a3", null, new Set())).toBe(false);
    expect(isDimmed("s:a3", null, undefined)).toBe(false);
    // The hover dim still works as before.
    expect(isDimmed("s:a3", new Set(["s:a1"]), undefined)).toBe(true);
  });
});

describe("one line for each figure (MCAP-3)", () => {
  it("puts the value in the tone colour on the line of its own bar, and draws no caption below the bar", () => {
    const out = body(ready(FIVE));
    const line = (id: string, label: string) => {
      const part = out.slice(out.indexOf(`data-machine-row="${id}"`));
      const at = part.indexOf(`data-machine-bar="${label}"`);
      return part.slice(at, part.indexOf("</span></span></span>", at) + 30);
    };
    expect(line("disk", "Disk busy")).toMatch(/text-destructive[^>]*>95%|text-destructive[^>]*>94%/);
    expect(line("quota", "CPU")).toMatch(/text-warning[^>]*>75%/);
    expect(line("free", "CPU")).not.toMatch(/text-warning|text-destructive/);
    expect(line("bare", "CPU")).toContain("Not reported");
    expect(line("disk", "Disk busy")).toContain('aria-label="Disk busy"');
    expect(line("disk", "Disk busy")).toContain('aria-valuenow="95"');
    expect(out).not.toContain("text-[11px] text-muted-foreground\"><span>CPU</span>");
  });
});

/* ── LIMIT-1c (task 4704, §3.12.20) ─────────────────────────────────────── */

const RESETS = "2026-11-30T15:30:00+00:00";
const limit = (kind: string, over: Record<string, unknown> = {}) => ({
  kind,
  since: "2026-11-30T11:00:00+00:00",
  resets_at: null,
  account_masked: "a***@example.com",
  lanes: ["lane-1"],
  ...over,
});
/** The markup of one row of the panel. */
const rowOf = (out: string, id: string) => {
  const part = out.slice(out.indexOf(`data-machine-row="${id}"`));
  return part.slice(0, part.indexOf("</li>"));
};
const words = (html: string) => html.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ");

describe("the Claude limit badge of a machine row (LIMIT-1c)", () => {
  const rows = [
    row("sub", { host_label: "VJ PC", limits: [limit("subscription", { resets_at: RESETS })] }),
    row("credits", { host_label: "gcp-box", limits: [limit("api_credits", { account_masked: "o***@example.com" })] }),
    row("open", { host_label: "open-box", limits: [limit("subscription", { account_masked: null })] }),
    row("empty", { host_label: "empty-box", limits: [] }),
    row("nulled", { host_label: "null-box", limits: null }),
    row("absent", { host_label: "old-box" }),
  ];
  const out = body(ready(rows));

  it("says the limit, the reset time on the viewer's clock and the masked account, in the destructive tone", () => {
    const one = rowOf(out, "sub");
    expect(words(one)).toContain(`Claude limit reached, resets ${resetClock(RESETS, NOW)}`);
    expect(words(one)).toContain("a***@example.com");
    expect(one).toContain('data-machine-limit="subscription"');
    expect(one).toContain("bg-destructive/10 text-destructive");
  });
  it("says 'API credits out' for an empty credit balance", () => {
    const one = rowOf(out, "credits");
    expect(words(one)).toContain("API credits out");
    expect(words(one)).toContain("o***@example.com");
    expect(one).not.toContain("Claude limit reached");
  });
  it("says 'Claude limit reached' alone with no reset time, and no account line with no account", () => {
    const one = rowOf(out, "open");
    expect(words(one)).toContain("Claude limit reached");
    expect(one).not.toContain("resets");
    expect(one).not.toContain("data-machine-limit-account");
  });
  it("draws no badge with an empty list, a null or no field", () => {
    for (const id of ["empty", "nulled", "absent"]) {
      expect(rowOf(out, id), id).not.toContain("data-machine-limit");
    }
    expect(body(ready(FIVE))).not.toContain("data-machine-limit");
  });
  it("keeps the badge of an offline machine outside the dim of the row", () => {
    const one = rowOf(body(ready([row("off", { offline: true, limits: [limit("api_credits")] })])), "off");
    const badge = one.slice(one.indexOf("data-machine-limits"), one.indexOf("data-machine-bar"));
    expect(badge).toContain('data-machine-limit="api_credits"');
    // The block of the badge comes after the dimmed head, and holds no dim of its own.
    expect(badge.slice(0, badge.indexOf("API credits out"))).not.toContain("opacity");
    expect(one.slice(0, one.indexOf("data-machine-limits"))).toContain("opacity-60");
  });
  it("draws the box's text as text", () => {
    const evil = body(ready([row("e", { limits: [limit("subscription", { account_masked: "<img src=x>" })] })]));
    expect(evil).toContain("&lt;img src=x&gt;");
    expect(evil).not.toContain("<img src=x>");
  });
});

describe("the limit fields as untrusted data (LIMIT-1c)", () => {
  const limitsOf = (value: unknown) => parseAgentMachines({ machines: [row("a", { limits: value })] })!.machines[0].limits;

  it("keeps the two known kinds, one of each, credits first", () => {
    const got = limitsOf([limit("subscription"), limit("api_credits"), limit("subscription", { account_masked: "z***@x" }), limit("other"), 7, null]);
    expect(got?.map((l) => `${l.kind}:${l.account_masked}`)).toEqual(["api_credits:a***@example.com", "subscription:a***@example.com"]);
  });
  it("reads a bad value as unknown", () => {
    expect(limitsOf("nope")).toBeNull();
    expect(limitsOf({})).toBeNull();
    expect(parseAgentMachines({ machines: [row("a")] })!.machines[0].limits).toBeUndefined();
    const [one] = limitsOf([limit("subscription", { resets_at: "soon", account_masked: 3, lanes: ["a", 4, ""], since: 1 })])!;
    expect(one).toEqual({ kind: "subscription", since: null, resets_at: null, account_masked: null, lanes: ["a"] });
  });
  it("writes the reset time in the zone of the viewer, with the day for another day", () => {
    expect(resetClock("2026-11-30T04:00:00Z", NOW, "Asia/Kolkata")).toBe("09:30");
    expect(resetClock("2026-11-30T04:00:00Z", Date.parse("2026-11-30T03:00:00Z"), "UTC")).toBe("04:00");
    expect(resetClock("2026-12-03T04:00:00Z", NOW, "Asia/Kolkata")).toBe("3 Dec 09:30");
    expect(resetClock(null, NOW)).toBeNull();
    expect(limitWords({ kind: "subscription", resets_at: "2026-11-30T04:00:00Z" }, NOW, "Asia/Kolkata")).toBe("Claude limit reached, resets 09:30");
    expect(limitWords({ kind: "api_credits", resets_at: RESETS }, NOW)).toBe("API credits out");
  });
});

describe("a machine that needs a sign-in (FLEET-3)", () => {
  const limitsOf = (value: unknown) => parseAgentMachines({ machines: [row("a", { limits: value })] })!.machines[0].limits;

  it("shows the badge 'Needs a sign-in' and the account, with no reset time", () => {
    const out = rowOf(body(ready([row("so", { host_label: "VJ PC", limits: [limit("signed_out", { sign_in: ["claude"] })] })])), "so");
    expect(words(out)).toContain("Needs a sign-in");
    expect(out).toContain('data-machine-limit="signed_out"');
    expect(out).toContain('title="Needs a sign-in: Claude, account a***@example.com"');
    expect(out).not.toContain("resets");
    expect(out).toContain("bg-destructive/10 text-destructive");
  });
  it("keeps the three kinds in the server order, and the known sign-ins sorted", () => {
    const got = limitsOf([limit("subscription"), limit("signed_out", { sign_in: ["metorite", "x", "claude"] }), limit("api_credits")]);
    expect(got?.map((l) => l.kind)).toEqual(["api_credits", "signed_out", "subscription"]);
    expect(got?.[1].sign_in).toEqual(["claude", "metorite"]);
    expect(got?.[2]).not.toHaveProperty("sign_in");
    expect(limitWords({ kind: "signed_out", resets_at: RESETS }, NOW)).toBe("Needs a sign-in");
  });
  it("joins the sign-ins of two records on one node", () => {
    const records = parseAgentMachines({
      machines: [
        row("a", { host_label: "VJ PC", limits: [limit("signed_out", { sign_in: ["metorite"] })] }),
        row("b", { host_label: "vj pc", limits: [limit("signed_out", { sign_in: ["claude"] })] }),
      ],
    })!.machines;
    const [one] = limitsOfSessions(records, [{ person: "Ana@x.test", host: " vj pc " }]);
    expect(one.sign_in).toEqual(["claude", "metorite"]);
  });
});

describe("the limits of a machine node (LIMIT-1c)", () => {
  const records = (rows: unknown[]) => parseAgentMachines({ machines: rows })!.machines;
  const on = [{ person: "Ana@x.test", host: " vj pc " }];

  it("takes the limits of the record of the same member and label only", () => {
    const got = limitsOfSessions(
      records([
        row("mine", { host_label: "VJ PC", limits: [limit("subscription", { lanes: ["no-such-lane"] })] }),
        row("ben", { host_label: "VJ PC", member_email: "ben@x.test", limits: [limit("api_credits")] }),
        row("other", { host_label: "elsewhere", limits: [limit("api_credits")] }),
        row("bare", { limits: [limit("api_credits")] }),
      ]),
      on,
    );
    expect(got.map((l) => l.kind)).toEqual(["subscription"]);
  });
  it("gives one badge for each kind, with both accounts and the later reset", () => {
    const [one, ...rest] = limitsOfSessions(
      records([
        row("a", { host_label: "VJ PC", limits: [limit("subscription", { resets_at: RESETS, account_masked: "b***@x" })] }),
        row("b", { host_label: "vj pc", limits: [limit("subscription", { resets_at: "2026-11-30T13:00:00Z", account_masked: "a***@x" })] }),
      ]),
      on,
    );
    expect(rest).toEqual([]);
    expect(one.account_masked).toBe("a***@x, b***@x");
    expect(one.resets_at).toBe(RESETS);
  });
  it("gives no reset time when one record of the kind has none, and nothing with no limit", () => {
    const both = records([
      row("a", { host_label: "VJ PC", limits: [limit("subscription", { resets_at: RESETS })] }),
      row("b", { host_label: "VJ PC", limits: [limit("subscription")] }),
    ]);
    expect(limitsOfSessions(both, on)[0].resets_at).toBeNull();
    expect(limitsOfSessions(records([row("a", { host_label: "VJ PC" })]), on)).toEqual([]);
  });
});

describe("a repeated read (LIMIT-1c)", () => {
  const good = ready([row("a", { limits: [limit("api_credits")] })]);

  it("keeps the rows after a failed read, and drops their limits", () => {
    const kept = afterRead(good, { kind: "error" });
    expect(kept.kind).toBe("ready");
    expect(body(kept)).toContain('data-machine-row="a"');
    expect(body(kept)).not.toContain("data-machine-limit");
  });
  it("takes each other answer as it is", () => {
    const next = ready([row("a")]);
    expect(afterRead(good, next)).toBe(next);
    expect(afterRead(good, { kind: "off" })).toEqual({ kind: "off" });
    expect(afterRead({ kind: "loading" }, { kind: "error" })).toEqual({ kind: "error" });
  });
});

/* ── FLEET-9b (task 5157, §3.14) ────────────────────────────────────────── */

const SWITCH = { at: "2026-11-30T09:15:00+00:00", from: "a***@example.com", to: "b***@example.com", test: "passed", state: "passed" };
const switched = (over: Record<string, unknown> = {}, rowOver: Record<string, unknown> = {}) =>
  rowOf(body(ready([row("s", { host_label: "VJ PC", last_switch: { ...SWITCH, ...over }, ...rowOver })])), "s");

describe("the last switch of a machine row (FLEET-9b)", () => {
  it("shows the time, both masked names, the state and the test result", () => {
    const out = words(switched());
    expect(out).toContain(`Last switch at ${resetClock(SWITCH.at, NOW)}`);
    expect(out).toContain("From a***@example.com to b***@example.com");
    expect(out).toContain("Switch passed");
    expect(out).toContain("Test call passed");
    expect(switched()).toContain("bg-success/10 text-success");
  });
  it("gives each test word its own text", () => {
    expect(words(switched({ test: "failed" }))).toContain("Test call failed");
    expect(words(switched({ test: "not_run" }))).toContain("Test call not run");
    expect(switched({ test: "failed" })).not.toContain("bg-success");
    expect(switched({ test: "not_run" })).not.toContain("bg-success");
  });
  it("never reads a failed switch as a success, also with a passed test call", () => {
    const out = switched({ state: "failed", test: "passed" });
    expect(words(out)).toContain("Switch failed");
    expect(out).toContain("bg-destructive/10 text-destructive");
    expect(out).not.toContain("bg-success");
    expect(words(out)).not.toContain("Switch passed");
  });
  it("says plain words for each unknown value", () => {
    const out = words(switched({ at: null, from: null, test: "maybe", state: null }));
    expect(out).toContain("Last switch, time not reported");
    expect(out).toContain("From an account not reported to b***@example.com");
    expect(out).toContain("Switch state unknown");
    expect(out).toContain("Test result unknown");
    expect(out).not.toMatch(/null|undefined|Invalid Date|maybe/);
    expect(words(switched({ at: "soon" }))).toContain("time not reported");
  });
  it("leaves the card unchanged with no record, and reads a record with nothing to show as none", () => {
    const card = (over: Record<string, unknown>) => body(ready([row("s", over)]));
    expect(card({ last_switch: null })).toBe(card({}));
    expect(card({})).not.toContain("data-machine-switch");
    const empty = { at: null, from: null, to: null, test: null, state: null };
    for (const bad of [empty, { ...empty, to: "" }, { ...empty, at: "soon" }, "x", 4, [SWITCH]]) {
      expect(parseAgentMachines({ machines: [row("s", { last_switch: bad })] })!.machines[0].last_switch).toBeNull();
      expect(card({ last_switch: bad })).toBe(card({}));
    }
  });
  it("shows the state only when the server holds back both names (FORGE-W10b)", () => {
    const raw = switched({ from: null, to: null });
    const out = words(raw);
    expect(raw).toContain('data-machine-switch="passed"');
    expect(out).toContain(`Last switch at ${resetClock(SWITCH.at, NOW)}`);
    expect(out).toContain("Switch passed");
    expect(out).toContain("Test call passed");
    expect(out).not.toMatch(/From |null|undefined|\*\*\*@/);
    expect(switchAccountWords({ from: null, to: null })).toBeNull();
    // One name alone never prints `null`.
    expect(words(switched({ to: null }))).toContain("From a***@example.com to an account not reported");
    expect(words(switched({ to: "" }))).not.toMatch(/null|undefined/);
    // A limit with no name keeps its stop state and names no account.
    const spoken = limitSpoken({ kind: "signed_out", resets_at: null, account_masked: null, sign_in: ["claude"] }, NOW);
    expect(spoken).toBe("Needs a sign-in: Claude");
  });
  it("shows on an offline row, and keeps the row one button", () => {
    const out = switched({}, { offline: true });
    expect(out).toContain('data-machine-switch="passed"');
    const full = body(ready([row("s", { offline: true, last_switch: SWITCH })]));
    expect(full.match(/<button/g)).toHaveLength(1);
    expect(out.slice(out.indexOf("data-machine-switch"))).not.toMatch(/<(div|p|a|button|input)[ >]/);
  });
  it("dims the switch of an offline row, but not a failed one", () => {
    const block = (state: string) => {
      const out = switched({ state }, { offline: true });
      return out.slice(out.indexOf("data-machine-switch"), out.indexOf(">", out.indexOf("data-machine-switch")));
    };
    expect(block("passed")).toContain("opacity-60");
    expect(block("failed")).not.toContain("opacity-60");
  });
});

describe("the account part of the Machines panel (FLEET-11)", () => {
  const HASH = "0123456789ab";
  const acct = (id: string, over: Record<string, unknown> = {}) => ({
    id, provider: "claude", plan: "Max 5x", live: true,
    session_pct: 40, session_resets_at: "2026-11-30T15:00:00Z",
    weekly_pct: null, weekly_resets_at: null, usage_error: null, ...over,
  });
  const part = (out: string, id: string) => {
    const from = out.slice(out.indexOf(`data-machine-row="${id}"`));
    return from.slice(0, from.indexOf("</li>"));
  };
  const rows = [
    row("a", { host_label: "Alpha", room_for: 1, room_limit: "ram", accounts: [acct(HASH)] }),
    row("b", { host_label: "Beta", room_for: 3, room_limit: "ram", accounts: [acct(HASH)] }),
    row("c", { host_label: "Gamma", room_for: 2, room_limit: "ram", accounts: [acct("ba9876543210")] }),
    row("d", { host_label: "Delta", accounts: null }),
  ];
  it("warns on both rows that share a live account and not on the others", () => {
    const out = body(ready(rows));
    expect(part(out, "a")).toContain("data-machine-double-use");
    expect(part(out, "b")).toContain("data-machine-double-use");
    expect(part(out, "c")).not.toContain("data-machine-double-use");
    expect(part(out, "d")).not.toContain("data-machine-double-use");
    expect(out.split(ACCOUNT_DOUBLE_USE_TEXT).length - 1).toBe(2);
  });
  it("shows the live account, the use, the reset time, and Not reported for a missing list or figure", () => {
    const out = body(ready(rows));
    expect(part(out, "c")).toContain("Claude, Max 5x, ba9876543210");
    expect(part(out, "c")).toContain('data-machine-bar="5-hour"');
    expect(part(out, "c")).toContain("40%");
    expect(part(out, "c")).toContain("Resets ");
    const weekly = part(out, "c").slice(part(out, "c").indexOf('data-machine-bar="Weekly"'));
    expect(weekly).toContain("Not reported");
    expect(part(out, "d")).toMatch(/data-machine-account[^>]*>[\s\S]*Not reported/);
  });
  it("names the box with the most room above the rows, and draws no button for it", () => {
    const out = body(ready(rows));
    expect(out).toContain('data-machines-advice=""');
    expect(out).toContain("Most room: Beta, room for 3 more agents");
    expect(out.indexOf("data-machines-advice")).toBeLessThan(out.indexOf("data-machine-row"));
    expect(out).not.toMatch(/Start a lane|Assign/);
  });
  it("draws no advice when no box reports room", () => {
    expect(body(ready([row("x", {})]))).not.toContain("data-machines-advice");
  });
  it("draws a hostile plan or label as escaped text", () => {
    const out = body(ready([row("a", { host_label: "<img src=x onerror=1>", accounts: [acct(HASH, { plan: "<b>x" })] })]));
    expect(out).not.toContain("<img src=x");
    expect(out).toContain("&lt;img");
  });
});

describe("the masked account name on a machine row (FORGE-W10b)", () => {
  const acct = (over: Record<string, unknown> = {}) => ({
    id: "0123456789ab", provider: "claude", plan: "Max 5x", live: true,
    session_pct: 40, session_resets_at: "2026-11-30T15:00:00Z",
    weekly_pct: 47, weekly_resets_at: "2026-12-18T09:00:00Z", usage_error: null, ...over,
  });
  it("draws the masked name and the week for the live account with an initial", () => {
    const out = body(ready([row("a", { accounts: [acct({ initial: "v" })] })]));
    expect(out).toContain('data-machine-account-name=""');
    expect(out).toMatch(/Account v…@…, 47% of the week, resets 1[78] Dec/);
  });
  it("draws no name line with no initial, and the row stays as before", () => {
    const old = body(ready([row("a", { accounts: [acct()] })]));
    expect(old).not.toContain("data-machine-account-name");
    expect(old).toContain("Claude, Max 5x, 0123456789ab");
  });
  it("draws no name line for a machine whose accounts the server held back", () => {
    const out = body(ready([row("a", { accounts: null, accounts_at: null })]));
    expect(out).not.toContain("data-machine-account-name");
    expect(out).toMatch(/data-machine-account="not_reported"/);
  });
});

describe("the coding CLIs of a row (CLI-3a)", () => {
  const clis = [
    { agent: "claude", version: "2.1.357" },
    { agent: "codex", version: null },
    { agent: "custom:mine", version: "7.0" },
  ];
  it("names a known key, shows an unknown key as it is, and says when there is no version", () => {
    const out = body(ready([row("a", { host_label: "X", clis })]));
    expect(out).toContain("Coding CLIs");
    expect(out).toContain("Claude Code 2.1.357");
    expect(out).toContain("Codex CLI, version not reported");
    expect(out).toContain("custom:mine 7.0");
    expect(out).not.toMatch(/up to date|latest|Update now/i);
  });
  it("says that a CLI needs an update, only on the line of that CLI (CLI-4a)", () => {
    const old = [{ agent: "claude", version: "2.1.300", needs_update: "2.1.326" }, { agent: "codex", version: "0.40.0" }];
    const out = body(ready([row("a", { host_label: "X", clis: old })]));
    expect(out).toContain("Claude Code 2.1.300. Needs an update: 2.1.326 or newer.");
    expect(out).toContain(">Codex CLI 0.40.0<");
    const unknown = body(ready([row("a", { host_label: "X", clis: [{ ...old[0], needs_update: "unknown" }] })]));
    expect(unknown).toContain("Claude Code 2.1.300. Needs an update.<");
    expect(body(ready([row("a", { host_label: "X", clis })]))).not.toContain("Needs an update");
  });
  it("draws nothing with no key (the flag is off), a null or an empty list", () => {
    for (const over of [{}, { clis: null }, { clis: [] }]) {
      expect(body(ready([row("a", { host_label: "X", ...over })]))).not.toContain("data-machine-clis");
    }
  });
});
