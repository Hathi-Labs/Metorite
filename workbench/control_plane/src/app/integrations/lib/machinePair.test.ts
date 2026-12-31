// The two tokens of one machine (FORGE-8d-3, task 6932). No DOM: the runner is
// node. Spec: `metorite_forge.md` §14.2, P1 to P14. The drawing and the wiring
// are in `../components/MachinePair.test.tsx`.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { AgentConnection, AgentPlace } from "./agents";
import { lastUsedLabel, rotateBoxToken, rotateBoxTokenOutcome } from "./box";
import {
  CONNECT_COMMAND,
  LIST_NOT_READ,
  NEW_PAIR_MS,
  PAIR_CHANGED,
  ROTATE_BOTH_TIP,
  TRY_AGAIN,
  freeLock,
  idsOf,
  isRunnerToken,
  listItems,
  lostWords,
  machineName,
  machinePairs,
  machineRevokeCopy,
  machineRow,
  oldTokenWords,
  retryRunner,
  revokePair,
  rotateOne,
  rotatePair,
  rotatedSeenWords,
  runnerAlone,
  takeLock,
  tokenRevokeCopy,
  twinNote,
  type NewTokens,
} from "./machinePair";

const place = (over: Partial<AgentPlace> = {}): AgentPlace => ({
  name: "My PC",
  detail: "Server",
  starts: "now",
  starts_text: "Starts right away",
  offer: true,
  order: 0,
  ...over,
});
const row = (id: string, over: Partial<AgentConnection> = {}): AgentConnection => ({
  id,
  member_email: "priya@acme.example",
  client_name: "My PC",
  client_origin: "urn:metorite:box",
  scopes: ["projects:read", "projects:write"],
  pinned_projects: ["p1"],
  include_personal: false,
  created_at: "2026-12-27T10:00:00+00:00",
  last_used_at: null,
  expires_at: "2027-03-27T10:00:00+00:00",
  credential: "box",
  last_seen_addr: null,
  addr_changed_at: null,
  ...over,
});
const agentRow = (over: Partial<AgentConnection> = {}, id = "a") => row(id, over);
const runnerRow = (over: Partial<AgentConnection> = {}, id = "r") =>
  row(id, { scopes: ["box:runner"], pinned_projects: [], created_at: "2026-12-27T10:00:01+00:00", ...over });

const hidden = (to?: string) => place({ offer: false, ...(to ? { same_as: to } : {}) });
const USED = "2026-12-27T11:00:00+00:00";
/** A machine as the server names it after the first call: the agent row points to the runner row. */
const LIVE = [
  agentRow({ place: hidden("r"), last_used_at: USED }),
  runnerRow({ place: place(), last_used_at: USED }),
];
const FRESH = [agentRow({ place: hidden() }), runnerRow({ place: hidden() })];
const ids = (rows: AgentConnection[], quickStart = true) =>
  machinePairs(rows, quickStart).map((p) => [p.agent.id, p.runner.id]);

afterEach(() => vi.unstubAllGlobals());

describe("the pair (P1)", () => {
  it("takes the link of the server, in either direction", () => {
    // Mutation: read `same_as` of the agent row only.
    expect(ids(LIVE)).toEqual([["a", "r"]]);
    const silent = [agentRow({ place: place(), last_used_at: USED }), runnerRow({ place: hidden("a"), last_used_at: USED })];
    expect(ids(silent)).toEqual([["a", "r"]]);
    expect(ids([...silent].reverse())).toEqual([["a", "r"]]);
  });

  it("takes the link of an order claim, with two names", () => {
    const two = [agentRow({ client_name: "Builder", place: hidden("r"), last_used_at: USED }), LIVE[1]];
    expect(ids(two)).toEqual([["a", "r"]]);
  });

  it("takes a new pair that never called, and one whose box token called", () => {
    expect(ids(FRESH)).toEqual([["a", "r"]]);
    expect(ids([agentRow({ last_used_at: USED }), runnerRow()])).toEqual([["a", "r"]]);
    // The name pairs as the server pairs it: spaces and case say nothing.
    expect(ids([agentRow({ client_name: "  my   pc " }), runnerRow()])).toEqual([["a", "r"]]);
  });

  it("takes nothing with quick_start off", () => {
    // Mutation: drop the first line of `machinePairs`.
    expect(ids(LIVE, false)).toEqual([]);
    expect(ids(FRESH, false)).toEqual([]);
  });

  it.each<[string, AgentConnection[]]>([
    ["two box tokens on one runner", [...LIVE, agentRow({ place: hidden("r") }, "a2")]],
    // Two names, so the rule of one press says nothing. Only the count of links refuses.
    ["two order claims on one runner", [agentRow({ client_name: "Builder", place: hidden("r"), last_used_at: USED }), ...LIVE]],
    ["two order claims with two other names", [agentRow({ client_name: "Builder", place: hidden("r") }), agentRow({ client_name: "Spare", place: hidden("r") }, "a2"), LIVE[1]]],
    [
      "an old and a new runner token of one machine",
      [
        agentRow({ place: hidden("r2"), last_used_at: USED }),
        runnerRow({ place: hidden("r2"), last_used_at: USED }),
        runnerRow({ place: place(), last_used_at: USED }, "r2"),
      ],
    ],
    ["a link to an id that is not in the list", [agentRow({ place: hidden("x") }), runnerRow()]],
    [
      "a target that points on to a third row",
      [agentRow({ place: hidden("r"), last_used_at: USED }), runnerRow({ place: hidden("z"), last_used_at: USED })],
    ],
    ["a plain box and a health reporter that called", [agentRow({ last_used_at: USED }), runnerRow({ last_used_at: USED })]],
    ["a third box token with the name", [...FRESH, agentRow({ scopes: ["projects:read"] }, "b")]],
    ["a new pair that a third row points to", [...FRESH, agentRow({ client_name: "Old", place: hidden("a") }, "b")]],
    ["two names and no link", [agentRow(), runnerRow({ client_name: "My laptop" })]],
    ["an editor sign-in with the name", [agentRow({ credential: "oauth" }), runnerRow()]],
    ["an editor sign-in with a link", [agentRow({ credential: "oauth", place: hidden("r") }), LIVE[1]]],
    ["a row with no kind", [agentRow({ credential: undefined, place: hidden("r") }), LIVE[1]]],
    ["a row of another member", [agentRow({ member_email: "sam@acme.example", place: hidden("r") }), LIVE[1]]],
    ["a new row of another member", [agentRow({ member_email: "sam@acme.example" }), runnerRow()]],
    ["a box token that may not change tasks", [agentRow({ scopes: ["projects:read"], place: hidden("r") }), LIVE[1]]],
    ["a box token that may not read tasks", [agentRow({ scopes: ["projects:write"], place: hidden("r") }), LIVE[1]]],
    [
      "a box token that holds the runner scope too",
      [agentRow({ scopes: ["projects:read", "projects:write", "box:runner"], place: hidden("r") }), LIVE[1]],
    ],
    [
      "a runner token with a second scope",
      [LIVE[0], runnerRow({ scopes: ["box:runner", "projects:read"], place: place(), last_used_at: USED })],
    ],
    ["two runner tokens", [runnerRow({ place: hidden("r") }, "r9"), LIVE[1]]],
  ])("takes nothing for %s", (_, rows) => {
    expect(ids(rows)).toEqual([]);
    expect(ids([...rows].reverse())).toEqual([]);
  });

  // The server gives `same_as` for two equal names too. So with one name the link
  // proves no more than the name, and a plain box of another server has that name.
  const S1 = runnerRow({ client_name: "vps", place: place(), last_used_at: USED }, "s1");
  const A1 = agentRow({ client_name: "vps", place: hidden("s1"), last_used_at: USED }, "a1");
  const A2 = agentRow(
    { client_name: "VPS", created_at: "2026-12-27T15:00:00+00:00", place: hidden("s1"), last_used_at: USED },
    "a2",
  );
  it.each<[string, AgentConnection[]]>([
    ["the first box token was revoked alone", [S1, A2]],
    ["the first box token never called, so it has no link", [S1, { ...A1, last_used_at: null, place: hidden() }, A2]],
    [
      "the same, with the second server made in the 2 minutes",
      [S1, { ...A1, last_used_at: null, place: hidden() }, { ...A2, created_at: S1.created_at }],
    ],
    ["the runner token is silent, and the link points to the other server", [{ ...S1, place: hidden("a2") }, { ...A2, place: place() }]],
    ["one time has no zone", [S1, { ...A1, created_at: "2026-12-27T10:00:00" }]],
  ])("never pairs another server by one name: %s", (_, rows) => {
    // Mutation: return true from `linked` for each link.
    expect(ids(rows)).toEqual([]);
    expect(ids([...rows].reverse())).toEqual([]);
  });
  it("keeps the link of one name for the two rows of one press, and of two names at any time", () => {
    expect(ids([S1, A1])).toEqual([["a1", "s1"]]);
    expect(ids([S1, { ...A2, client_name: "Builder" }])).toEqual([["a2", "s1"]]);
  });

  it("wants the two rows of one press: 2 minutes at most, and a zone on both times", () => {
    const at = (ms: number) => new Date(Date.parse("2026-12-27T10:00:00Z") + ms).toISOString();
    const made = (a: string, r: string) => ids([agentRow({ created_at: a }), runnerRow({ created_at: r })]);
    expect(made(at(0), at(NEW_PAIR_MS))).toHaveLength(1);
    expect(made(at(NEW_PAIR_MS), at(0))).toHaveLength(1);
    // Mutation: drop Math.abs, or the limit.
    expect(made(at(0), at(NEW_PAIR_MS + 1))).toEqual([]);
    expect(made(at(NEW_PAIR_MS + 1), at(0))).toEqual([]);
    expect(made("2026-12-27T10:00:00", at(0))).toEqual([]);
    expect(made(at(0), "2026-12-27T10:00:00")).toEqual([]);
    expect(made("yesterday", at(0))).toEqual([]);
  });

  it("finds each of two machines, and never mixes them", () => {
    const other = [
      agentRow({ client_name: "Server", place: hidden("r2"), last_used_at: USED }, "a2"),
      runnerRow({ client_name: "Server", place: place({ name: "Server" }), last_used_at: USED }, "r2"),
    ];
    expect(ids([...LIVE, ...other])).toEqual([
      ["a", "r"],
      ["a2", "r2"],
    ]);
  });
});

describe("the list", () => {
  const rows = [row("editor", { credential: "oauth" }), LIVE[1], row("other", { client_name: "Other" }), LIVE[0]];
  const pairs = machinePairs(rows, true);
  const shape = (gone: string[] = [], p = pairs) =>
    listItems(rows, p, new Set(gone)).map((i) => ("pair" in i ? `${i.pair.agent.id}+${i.pair.runner.id}` : i.row.id));

  it("draws the pair one time, at the place of its first row", () => {
    expect(shape()).toEqual(["editor", "a+r", "other"]);
  });
  it("draws each row alone with no pair", () => {
    expect(shape([], [])).toEqual(["editor", "r", "other", "a"]);
  });
  it("leaves the partner alone when one token is gone", () => {
    expect(shape(["r"])).toEqual(["editor", "other", "a"]);
    expect(shape(["a", "r"])).toEqual(["editor", "other"]);
  });
});

describe("the one row (P2)", () => {
  const NOW = Date.parse("2026-12-27T12:00:00Z");
  const pair = {
    agent: agentRow({ client_name: "Given", expires_at: "2027-02-01T00:00:00+00:00", last_used_at: "2026-12-27T09:00:00+00:00" }),
    runner: runnerRow({ place: place({ name: "Ingenuity" }), last_used_at: USED }),
  };

  it("has the name of the runner place, else the name of the member", () => {
    expect(machineName(pair)).toBe("Ingenuity");
    expect(machineName({ ...pair, runner: runnerRow({ client_name: "Mine" }) })).toBe("Mine");
  });

  it("has the id and the grant of the box token, and the earlier end date", () => {
    // Mutation: spread the runner row. The chips are then of the wrong token.
    const one = machineRow(pair, NOW);
    expect(one.id).toBe("a");
    expect(one.scopes).toEqual(["projects:read", "projects:write"]);
    expect(one.pinned_projects).toEqual(["p1"]);
    expect(one.client_name).toBe("Ingenuity");
    expect(one.expires_at).toBe("2027-02-01T00:00:00+00:00");
    expect(one.last_used_at).toBe(USED);
    expect(lastUsedLabel()).toBe("Last used");
    const swapped = { agent: pair.agent, runner: { ...pair.runner, expires_at: "2027-01-01T00:00:00+00:00" } };
    expect(machineRow(swapped, NOW).expires_at).toBe("2027-01-01T00:00:00+00:00");
  });

  it("carries the new address of either token, and none of an old one", () => {
    const moved = { last_seen_addr: "203.0.113.7", addr_changed_at: "2026-12-27T11:30:00+00:00" };
    for (const which of ["agent", "runner"] as const) {
      const one = machineRow({ ...pair, [which]: { ...pair[which], ...moved } }, NOW);
      expect(one.last_seen_addr).toBe("203.0.113.7");
      expect(one.addr_changed_at).toBe(moved.addr_changed_at);
    }
    const old = { ...pair.runner, ...moved, addr_changed_at: "2026-12-01T00:00:00+00:00" };
    expect(machineRow({ ...pair, runner: old }, NOW).addr_changed_at).toBeNull();
  });
});

describe("a runner token alone (P13)", () => {
  it("is a runner token that the server offers, with no pair and quick_start on", () => {
    const alone = runnerRow({ place: place() });
    expect(runnerAlone(alone, [], true)).toBe(true);
    expect(runnerAlone(alone, [], false)).toBe(false);
    expect(runnerAlone(LIVE[1], machinePairs(LIVE, true), true)).toBe(false);
    // A plain health reporter is never offered, and it keeps its panel of today.
    expect(runnerAlone(runnerRow({ place: hidden() }), [], true)).toBe(false);
    expect(runnerAlone(runnerRow(), [], true)).toBe(false);
    expect(runnerAlone(agentRow({ place: place() }), [], true)).toBe(false);
    expect(isRunnerToken(row("x", { credential: "oauth", scopes: ["box:runner"] }))).toBe(false);
  });
});

describe("the note of an administrator", () => {
  const rows = [agentRow(), runnerRow({ client_name: "my pc" }), agentRow({ client_name: "Other" }, "o")];
  it("says that another token with this name stays live, for this member only", () => {
    expect(twinNote(rows[0], rows, true)).toContain("stays live");
    expect(twinNote(rows[1], rows, true)).toContain("stays live");
    expect(twinNote(rows[2], rows, true)).toBeNull();
    expect(twinNote(rows[0], [rows[0], runnerRow({ member_email: "sam@acme.example" })], true)).toBeNull();
    expect(twinNote(rows[0], [rows[0], agentRow({ credential: "oauth" }, "e")], true)).toBeNull();
  });
  it("says nothing with quick_start off", () => {
    expect(twinNote(rows[0], rows, false)).toBeNull();
  });
});

describe("the lock (P8)", () => {
  it("takes both ids or none", () => {
    const held = new Set<string>();
    expect(takeLock(held, ["a", "r"])).toBe(true);
    expect(takeLock(held, ["a", "r"])).toBe(false);
    // Mutation: hold the first id only.
    expect(takeLock(held, ["r"])).toBe(false);
    expect(takeLock(held, ["x", "a"])).toBe(false);
    expect(held.has("x")).toBe(false);
    freeLock(held, ["a", "r"]);
    expect(takeLock(held, ["r"])).toBe(true);
  });
});

// ── The requests ───────────────────────────────────────────────────────────

type Answer = { status: number; json?: unknown } | "drop";
interface Call {
  at: string;
  body: Record<string, unknown> | null;
}

/** A server. `answers` maps "METHOD path" to its answers in order. The last one stays. */
function server(rows: AgentConnection[] | (() => Answer), answers: Record<string, Answer[]> = {}, quickStart = true) {
  const calls: Call[] = [];
  const used: Record<string, number> = {};
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const at = `${init.method ?? "GET"} ${url.replace("/api/agent-access/", "")}`;
    const body = init.body ? (JSON.parse(init.body as string) as Record<string, unknown>) : null;
    calls.push({ at, body });
    const list = answers[at];
    let answer: Answer | undefined;
    if (list) {
      const n = (used[at] = (used[at] ?? 0) + 1);
      answer = list[Math.min(n, list.length) - 1];
    }
    if (!answer) {
      if (at === "GET connections") {
        answer = typeof rows === "function" ? rows() : { status: 200, json: { connections: rows, quick_start: quickStart } };
      } else if (at.startsWith("DELETE")) answer = { status: 204 };
      else if (at.endsWith("/check")) answer = { status: 200, json: { ticket: "t" } };
      else {
        const id = at.split("/")[1];
        answer = { status: 200, json: { token: `mbt_new_${id}`, connection_id: id, name: "My PC", scopes: [], expires_at: "2027-03-27T00:00:00Z" } };
      }
    }
    if (answer === "drop") throw new TypeError("fetch failed");
    return new Response(answer.status === 204 ? null : JSON.stringify(answer.json ?? {}), { status: answer.status });
  });
  return { calls, writes: () => calls.filter((c) => !c.at.startsWith("GET")).map((c) => c.at) };
}
const pair = { agent: LIVE[0], runner: LIVE[1] };
const IDS = idsOf(pair);
const CHECK = "POST box-tokens/check";
const ROT_A = "POST box-tokens/a/rotate";
const ROT_R = "POST box-tokens/r/rotate";
const REFUSED: Answer = { status: 404, json: { detail: { error: "not_found" } } };
const DOWN: Answer = { status: 503, json: { error: "unavailable" } };

describe("look again before each act (P5)", () => {
  const cases: [string, AgentConnection[] | (() => Answer), string][] = [
    ["the read fails", () => ({ status: 500 }), LIST_NOT_READ],
    ["the network drops", () => "drop", LIST_NOT_READ],
    ["the switch is off now", () => ({ status: 200, json: { connections: LIVE, quick_start: false } }), PAIR_CHANGED],
    ["agent access is off", () => ({ status: 404 }), LIST_NOT_READ],
    ["one token is gone", [LIVE[0]], PAIR_CHANGED],
    ["the list is empty", [], PAIR_CHANGED],
    ["another runner token took the place", [agentRow({ place: hidden("r2"), last_used_at: USED }), runnerRow({ place: place() }, "r2")], PAIR_CHANGED],
  ];
  it.each(cases)("sends nothing when %s", async (_, rows, message) => {
    const s = server(rows);
    expect(await rotatePair(pair, false)).toEqual({ ok: false, message, sent: false });
    const revoked = await revokePair(IDS);
    expect(revoked).toMatchObject({ done: false, off: [], half: false, begun: false, message });
    expect(s.writes()).toEqual([]);
    expect(s.calls).toHaveLength(2);
  });
});

describe("revoke both (P6 and P7)", () => {
  it("revokes the runner token first, then the box token", async () => {
    const s = server(LIVE);
    expect(await revokePair(IDS)).toMatchObject({ done: true, off: ["r", "a"], message: null });
    expect(s.writes()).toEqual(["DELETE connections/r", "DELETE connections/a"]);
  });

  it("counts a token that is gone already as done", async () => {
    server(LIVE, { "DELETE connections/r": [REFUSED], "DELETE connections/a": [REFUSED] });
    expect((await revokePair(IDS)).done).toBe(true);
  });

  it.each<[string, Answer, string]>([
    ["refused", { status: 403 }, "The runner token did not stop"],
    ["lost", "drop", "can still work"],
    ["down", { status: 502 }, "can still work"],
  ])("does not send the box token when the runner token is %s", async (_, answer, words) => {
    const s = server(LIVE, { "DELETE connections/r": [answer] });
    const out = await revokePair(IDS);
    expect(out).toMatchObject({ done: false, off: [], half: false, begun: true });
    expect(out.message).toContain(words);
    expect(out.message).toContain("The box token was not touched".slice(4));
    expect(out.message).not.toMatch(/revoked/i);
    expect(s.writes()).toEqual(["DELETE connections/r"]);
  });

  it.each<[Answer, string]>([
    [{ status: 403 }, "one token still works"],
    ["drop", "one token can still work"],
  ])("says that the machine stopped and one token works, then sends only that one", async (answer, words) => {
    let rows = LIVE;
    const s = server(() => ({ status: 200, json: { connections: rows, quick_start: true } }), {
      "DELETE connections/a": [answer, { status: 204 }],
    });
    const half = await revokePair(IDS);
    expect(half).toMatchObject({ done: false, off: ["r"], half: true, begun: true });
    expect(half.message).toContain("The machine stopped");
    expect(half.message).toContain(words);
    expect(half.message).not.toMatch(/revoked/i);
    rows = [LIVE[0]];
    const before = s.calls.length;
    expect(await revokePair(IDS, half)).toMatchObject({ done: true, off: ["r", "a"], message: null });
    // The list again, then the one token. Mutation: skip the read, or start from the runner again.
    expect(s.calls.slice(before).map((c) => c.at)).toEqual(["GET connections", "DELETE connections/a"]);
    expect(machineRevokeCopy(true).title).toBe("Revoke the token that is left?");
  });

  it("goes on after a lost answer that did stop the runner token", async () => {
    let rows = LIVE;
    server(() => ({ status: 200, json: { connections: rows, quick_start: true } }), {
      "DELETE connections/r": ["drop", REFUSED],
    });
    const first = await revokePair(IDS);
    rows = [LIVE[0]];
    expect((await revokePair(IDS, first)).done).toBe(true);
  });

  it("never reads an empty list as revoked", async () => {
    // Mutation: count a token that the list does not show as off.
    let rows = LIVE;
    const s = server(() => ({ status: 200, json: { connections: rows, quick_start: true } }), {
      "DELETE connections/a": [{ status: 503 }],
    });
    const half = await revokePair(IDS);
    rows = [];
    const again = await revokePair(IDS, half);
    expect(again.done).toBe(false);
    expect(s.writes().at(-1)).toBe("DELETE connections/a");
  });

  it("keeps what it knows when the second read fails", async () => {
    let up = true;
    const s = server(() => (up ? { status: 200, json: { connections: LIVE, quick_start: true } } : { status: 500 }), {
      "DELETE connections/a": [{ status: 503 }],
    });
    const half = await revokePair(IDS);
    up = false;
    const sent = s.writes().length;
    expect(await revokePair(IDS, half)).toEqual({ ...half, message: LIST_NOT_READ });
    expect(s.writes()).toHaveLength(sent);
  });

  it("names both tokens and the start of agents in the confirm", () => {
    const { title, body } = machineRevokeCopy(false);
    expect(title).toBe("Disconnect this machine?");
    expect(body).toContain("Both tokens of this machine stop at once.");
    expect(body).toContain("No agent starts there");
    expect(tokenRevokeCopy("agent").body).toContain("The runner token stays.");
    expect(tokenRevokeCopy("runner").body).toContain("The box token stays");
  });
});

describe("rotate both (P8 and P9)", () => {
  let memory = new Set<string>();
  beforeEach(() => void (memory = new Set()));
  const good = async (now: boolean) => {
    const out = await rotatePair(pair, now, memory);
    if (!out.ok) throw new Error(out.message);
    return out.tokens;
  };

  it.each([false, true])("sends the box token first, with the same days and now=%s for both", async (now) => {
    const s = server(LIVE);
    const tokens = await good(now);
    expect(s.calls.map((c) => c.at)).toEqual(["GET connections", CHECK, ROT_A, CHECK, ROT_R]);
    const posts = s.calls.filter((c) => c.body).map((c) => c.body!);
    for (const body of posts) expect(body).toMatchObject({ days: 90, now });
    expect(tokens.agent?.token).toBe("mbt_new_a");
    expect(tokens.runner?.token).toBe("mbt_new_r");
    expect(tokens).toMatchObject({ name: "My PC", now, trouble: null, ids: IDS });
  });

  it.each<[string, Record<string, Answer[]>, string]>([
    ["the check says no", { [CHECK]: [REFUSED] }, "This connection no longer exists."],
    ["the check is down", { [CHECK]: [DOWN] }, "Metorite did not answer."],
    ["the check drops", { [CHECK]: ["drop"] }, "Metorite did not answer."],
    ["the rotation says no", { [ROT_A]: [{ status: 409, json: { detail: { error_description: "Not now." } } }] }, "Not now."],
  ])("sends no runner token when %s, and says that nothing changed", async (_, answers, why) => {
    const s = server(LIVE, answers);
    const out = await rotatePair(pair, false);
    expect(out).toMatchObject({ ok: false, sent: true });
    if (out.ok) return;
    expect(out.message).toBe(`Nothing changed. ${why}${why.startsWith("This") ? " Refresh the list." : ""}`);
    expect(s.writes().filter((w) => w === ROT_R)).toEqual([]);
    expect(s.writes().filter((w) => w === CHECK)).toHaveLength(1);
  });

  it.each<[string, Answer, boolean]>([
    ["says no", { status: 409, json: { detail: { error_description: "Not now." } } }, false],
    ["is lost", "drop", true],
    ["comes back broken", { status: 200, json: {} }, true],
  ])("keeps the new box token when the runner answer %s", async (_, answer, lost) => {
    const s = server(LIVE, { [ROT_R]: [answer, { status: 200, json: { token: "mbt_second", connection_id: "r", name: "My PC", scopes: [], expires_at: "2027-03-27T00:00:00Z" } }] });
    const tokens = await good(true);
    expect(tokens.agent?.token).toBe("mbt_new_a");
    expect(tokens.runner).toBeNull();
    expect(tokens.trouble?.lost).toBe(lost);
    if (lost) expect(tokens.trouble?.message).toBe(lostWords("runner", true, TRY_AGAIN));
    else expect(tokens.trouble?.message).toBe("The runner token did not change. Not now.");

    // "Try again" sends the runner token only. Mutation: rotate the pair again.
    const before = s.calls.length;
    const next = await retryRunner(tokens, memory);
    expect(s.calls.slice(before).map((c) => c.at)).toEqual(["GET connections", CHECK, ROT_R]);
    expect(s.calls.at(-1)!.body).toMatchObject({ days: 90, now: true });
    expect(next.agent?.token).toBe("mbt_new_a");
    expect(next.runner?.token).toBe("mbt_second");
    expect(next.trouble).toBeNull();
  });

  it("says that nothing changed only when that is true: never of the runner after a lost answer", async () => {
    server(LIVE, { [CHECK]: [{ status: 200, json: { ticket: "t" } }, { status: 200, json: { ticket: "t" } }, DOWN], [ROT_R]: ["drop"] });
    const tokens = await good(false);
    const next = await retryRunner(tokens, memory);
    // The second try was refused, but the first one can still have changed the token.
    expect(next.trouble?.lost).toBe(true);
    expect(next.trouble?.message).toContain("may have changed");
    expect(next.trouble?.message).not.toContain("did not change");
  });

  it("keeps the box token when the list of the second try fails or differs", async () => {
    let rows: AgentConnection[] | null = LIVE;
    const s = server(() => (rows ? { status: 200, json: { connections: rows, quick_start: true } } : { status: 500 }), {
      [ROT_R]: [{ status: 409, json: {} }],
    });
    const tokens = await good(false);
    const sent = s.writes().length;
    for (const next of [null, [LIVE[0]]]) {
      rows = next;
      const out = await retryRunner(tokens, memory);
      expect(out.agent?.token).toBe("mbt_new_a");
      expect(out.trouble?.message).toContain("sent");
      expect(out.trouble?.message).toContain("The runner token did not change.");
      expect(out.trouble?.message).not.toContain("Close this, and look");
    }
    expect(s.writes()).toHaveLength(sent);
  });

  it("does nothing on a second try with no pair, or with both tokens there", async () => {
    const s = server(LIVE);
    const both = await good(false);
    const n = s.calls.length;
    expect(await retryRunner(both, memory)).toBe(both);
    const alone: NewTokens = { ...both, agent: null, ids: null };
    expect(await retryRunner(alone, memory)).toBe(alone);
    expect(s.calls).toHaveLength(n);
  });
});

describe("a lost answer (P10)", () => {
  it.each<[string, Answer]>([
    ["drops", "drop"],
    ["is a 502", { status: 502, json: {} }],
    ["has no token", { status: 200, json: { ok: true } }],
  ])("is never sent again by itself when it %s", async (_, answer) => {
    const s = server(LIVE, { [ROT_A]: [answer] });
    const out = await rotatePair(pair, false);
    // Mutation: a retry in `rotateBoxTokenOutcome`, or the runner token after a lost box token.
    expect(s.calls.map((c) => c.at)).toEqual(["GET connections", CHECK, ROT_A]);
    expect(out.ok).toBe(false);
    if (out.ok) return;
    expect(out.message).toContain("the box token may have changed");
    expect(out.message).toContain("A new Rotate stops the token on the machine at once, until you give the machine the new one.");
    expect(out.message).toContain("The runner token did not change.");
    expect(out.message).not.toContain("Nothing changed");
  });

  it("knows a lost answer from a refusal and from a check that failed", async () => {
    const outcome = async (answers: Record<string, Answer[]>) => {
      server(LIVE, answers);
      return rotateBoxTokenOutcome("a", { now: false });
    };
    expect(await outcome({})).toMatchObject({ lost: false, status: 200, result: { ok: true } });
    expect(await outcome({ [CHECK]: ["drop"] })).toMatchObject({ lost: false, status: null });
    expect(await outcome({ [CHECK]: [DOWN] })).toMatchObject({ lost: false, status: 503 });
    expect(await outcome({ [CHECK]: [{ status: 200, json: {} }] })).toMatchObject({ lost: false });
    expect(await outcome({ [ROT_A]: [REFUSED] })).toMatchObject({ lost: false, status: 404 });
    expect(await outcome({ [ROT_A]: [DOWN] })).toMatchObject({ lost: true, status: 503 });
    expect(await outcome({ [ROT_A]: ["drop"] })).toMatchObject({ lost: true, status: null });
    expect(await outcome({ [ROT_A]: [{ status: 200, json: {} }] })).toMatchObject({ lost: true });
  });

  it("gives the same result as before through rotateBoxToken", async () => {
    server(LIVE, { [ROT_A]: [REFUSED] });
    expect(await rotateBoxToken("a", { now: true })).toEqual({
      ok: false,
      off: false,
      message: "This connection no longer exists. Refresh the list.",
    });
  });

  it("adds that the token may have stopped, after Rotate now", () => {
    expect(lostWords("runner", true, "Try again")).toContain("may have stopped already");
    expect(lostWords("runner", false, "Try again")).not.toContain("may have stopped already");
  });
});

describe("a good rotation after a lost one (P10)", () => {
  const LATE = "The token on the machine may have stopped already. Give the machine the new one now.";
  const words = (t: NewTokens) => oldTokenWords(t);

  it("never says 24 hours of the runner token after Try again", async () => {
    // Mutation: drop `late` from the answer of `retryRunner`.
    server(LIVE, { [ROT_R]: ["drop", { status: 200, json: { token: "mbt_second", connection_id: "r", name: "My PC", scopes: [], expires_at: "2027-03-27T00:00:00Z" } }] });
    const lost = new Set<string>();
    const first = await rotatePair(pair, false, lost);
    if (!first.ok) throw new Error(first.message);
    expect([...lost]).toEqual(["r"]);
    const next = await retryRunner(first.tokens, lost);
    expect(next.runner?.token).toBe("mbt_second");
    expect(next.late).toEqual(["runner"]);
    expect(words(next)).toContain("The runner token on the machine may have stopped already.");
    expect(words(next)).toContain("The old box token works for 24 hours at most.");
    expect(words(next)).not.toContain("The old tokens work");
    expect(lost.size).toBe(0);
  });

  it("remembers a lost box token until the next Rotate, and then forgets it", async () => {
    const s = server(LIVE, { [ROT_A]: ["drop", undefined as unknown as Answer] });
    const lost = new Set<string>();
    expect((await rotatePair(pair, false, lost)).ok).toBe(false);
    expect([...lost]).toEqual(["a"]);
    const second = await rotatePair(pair, false, lost);
    if (!second.ok) throw new Error(second.message);
    expect(second.tokens.late).toEqual(["agent"]);
    expect(words(second.tokens)).toContain("The box token on the machine may have stopped already.");
    const third = await rotatePair(pair, false, lost);
    if (!third.ok) throw new Error(third.message);
    expect(third.tokens.late).toEqual([]);
    expect(s.writes().filter((w) => w === ROT_R)).toHaveLength(2);
  });

  it("remembers a lost runner token when the dialog closes, and a runner token alone", async () => {
    server(LIVE, { [ROT_R]: ["drop", undefined as unknown as Answer] });
    const lost = new Set<string>();
    const first = await rotateOne("r", false, lost);
    expect(first).toMatchObject({ late: false, out: { lost: true } });
    const second = await rotateOne("r", false, lost);
    expect(second).toMatchObject({ late: true, out: { lost: false } });
    if (!second.out.result.ok) throw new Error("no token");
    const alone: NewTokens = { name: "n", now: false, agent: null, runner: second.out.result.value, ids: null, trouble: null, late: ["runner"] };
    expect(words(alone)).toBe(LATE);
  });

  it("keeps the lost fact after a refusal", async () => {
    server(LIVE, { [ROT_R]: ["drop", REFUSED, undefined as unknown as Answer] });
    const lost = new Set<string>();
    await rotateOne("r", false, lost);
    await rotateOne("r", false, lost);
    expect((await rotateOne("r", false, lost)).late).toBe(true);
  });
});

describe("the words of the dialog (P11 and P12)", () => {
  const token = { token: "mbt_x", connection_id: "r", name: "n", scopes: [], expires_at: "" };
  it("gives two fixed commands", () => {
    expect(CONNECT_COMMAND).toEqual({ agent: "foreman connect", runner: "foreman connect --runner" });
  });
  it("says that a Rotate before the machine has the last tokens stops its tokens", () => {
    expect(ROTATE_BOTH_TIP).toContain("If the machine does not have the tokens of the last Rotate yet, its tokens stop at once.");
    const said = "If the machine did not get the tokens of the last Rotate, its tokens stopped already.";
    expect(oldTokenWords({ now: false, agent: token, runner: token, late: [] })).toContain(said);
    expect(oldTokenWords({ now: true, agent: token, runner: token, late: [] })).not.toContain(said);
  });
  it("speaks only of the tokens that changed", () => {
    expect(oldTokenWords({ now: false, agent: token, runner: token, late: [] })).toContain("The old tokens work for 24 hours at most.");
    expect(oldTokenWords({ now: true, agent: token, runner: token, late: [] })).toContain("The old tokens stopped.");
    expect(oldTokenWords({ now: true, agent: token, runner: null, late: [] })).toContain("The old box token stopped.");
    expect(oldTokenWords({ now: false, agent: null, runner: token, late: [] })).toContain("The old runner token works for 24 hours at most.");
  });
  it("claims a call only after a plain Rotate, and the runner token after Rotate now", () => {
    const keep = rotatedSeenWords(false);
    expect(keep.connected).toBe("The machine called");
    expect(keep.note).toContain("can come from the old runner token");
    const now = rotatedSeenWords(true);
    expect(now.connected).toBe("The new runner token works");
    for (const w of [keep, now]) expect(w.note).toContain("This check does not see the box token.");
  });
});
