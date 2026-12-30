// "Connected computers" (task 7328): the grouping, the fold, the words of a
// Disconnect and "Remove all". `../components/ConnectedComputers.tsx` only
// draws what `computers.ts` decides.
//
// Mutations, each one red here:
// - group by the name of a sign-in, not by its runs;
// - leave an unused sign-in out of both lists;
// - call a sign-in unused that was made this week;
// - keep a computer in the main list when no agent works there now;
// - hide a quiet computer, or leave it out of the fold;
// - revoke a sign-in that was used since the page loaded;
// - stop at the first failed revoke, or say nothing about it.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { put } from "@/lib/dataCache";

import AgentsView from "../components/AgentsView";
import { MY_AGENTS_KEY, type AgentComputer, type AgentConnection } from "./agents";
import {
  LIST_NOT_READ_ALL,
  computerList,
  disconnectNote,
  foldWords,
  isLive,
  isUnused,
  quietWords,
  removeAllCopy,
  removePlan,
  removeTrouble,
  removeUnused,
  signInCount,
  statusWords,
} from "./computers";
import { listItems, machinePairs } from "./machinePair";

const NOW = Date.parse("2026-12-30T13:00:00Z");
const ago = (ms: number) => new Date(NOW - ms).toISOString();
const MIN = 60_000;
const HOUR = 60 * MIN;
const DAY = 24 * HOUR;

const on = (name: string | null, ms: number, sessions = 0): AgentComputer => ({
  name,
  last_used_at: ago(ms),
  sessions,
});

function row(id: string, over: Partial<AgentConnection> = {}, computers: AgentComputer[] = []): AgentConnection {
  const box = over.credential === "box";
  return {
    id,
    member_email: "priya@acme.example",
    client_name: "Claude Code",
    client_origin: box ? "urn:metorite:box" : "https://claude.ai",
    scopes: ["projects:read", "projects:write"],
    pinned_projects: [],
    include_personal: false,
    created_at: ago(60 * DAY),
    last_used_at: null,
    expires_at: ago(-30 * DAY),
    place: {
      name: "Claude Code",
      detail: null,
      starts: "when_open",
      starts_text: "",
      offer: false,
      order: 0,
      ...(computers.length ? { computers } : {}),
      ...(box ? {} : { program: over.client_name ?? "Claude Code" }),
    },
    ...over,
  };
}

const list = (rows: AgentConnection[], quickStart = false) =>
  computerList(listItems(rows, machinePairs(rows, quickStart), new Set()), NOW);
/** Every computer row, the live ones first. */
const all = (rows: AgentConnection[]) => [...list(rows).live, ...list(rows).quiet];
const names = (rows: { name: string }[]) => rows.map((c) => c.name);
const shape = (rows: AgentConnection[]) =>
  all(rows).map((c) => [c.name, c.items.length, c.sessions] as const);

describe("the grouping", () => {
  it("draws one sign-in on several computers once for each computer", () => {
    const home = row("home", { credential: "box", client_name: "metorite-home", last_used_at: ago(MIN) }, [
      on("aroh-dev-1", 2 * HOUR, 6),
      on("metorite-home", MIN, 1),
      on("metorite-vps", 3 * DAY),
    ]);
    expect(shape([home])).toEqual([
      ["metorite-home", 1, 1],
      ["aroh-dev-1", 1, 6],
      ["metorite-vps", 1, 0],
    ]);
  });

  it("puts several sign-ins of one computer in one row, by the lower-case name", () => {
    const rows = [
      row("a", { last_used_at: ago(HOUR) }, [on("Ingenuity", HOUR, 2)]),
      row("b", { last_used_at: ago(DAY) }, [on("ingenuity", 2 * HOUR, 1)]),
    ];
    const [computer] = all(rows);
    expect(all(rows)).toHaveLength(1);
    expect([computer.items.length, computer.sessions, computer.lastUsed]).toEqual([2, 3, ago(HOUR)]);
  });

  it("gives a sign-in with no computer name one row by its program", () => {
    const rows = [
      row("a", { last_used_at: ago(HOUR) }),
      row("b", { last_used_at: ago(2 * DAY) }, [on(null, 2 * DAY)]),
      row("c", { client_name: "Codex", last_used_at: ago(DAY) }),
    ];
    const got = all(rows);
    expect(got.map((c) => [c.name, c.byProgram, c.items.length])).toEqual([
      ["Claude Code", true, 2],
      ["Codex", true, 1],
    ]);
  });

  it("names a box or a machine that reported no run by its own name", () => {
    const box = row("box", { credential: "box", client_name: "Old VPS", last_used_at: ago(HOUR) });
    expect(all([box]).map((c) => [c.name, c.byProgram])).toEqual([["Old VPS", false]]);
  });

  it("does not name a computer that was last used more than 14 days ago", () => {
    const rows = [row("a", { last_used_at: ago(HOUR) }, [on("Old PC", 20 * DAY)])];
    expect(names(all(rows))).toEqual(["Claude Code"]);
  });

  it("keeps the live sessions that named no computer, beside the named ones", () => {
    const one = row("a", { last_used_at: ago(MIN) }, [on("Ingenuity", 10 * DAY), on(null, MIN, 3)]);
    expect(shape([one])).toEqual([
      ["Claude Code", 1, 3],
      ["Ingenuity", 1, 0],
    ]);
  });

  it("does not call a sign-in unused that was made this week", () => {
    const fresh = row("new", { created_at: ago(DAY) });
    expect(isUnused(fresh, NOW)).toBe(false);
    const [computer] = list([fresh]).quiet;
    expect(statusWords(computer, NOW)).toBe("No use recorded");
  });

  it("says when each computer worked", () => {
    expect(statusWords({ sessions: 6, lastUsed: ago(MIN) }, NOW)).toBe("Working now, 6 sessions");
    expect(statusWords({ sessions: 1, lastUsed: ago(MIN) }, NOW)).toBe("Working now, 1 session");
    expect(statusWords({ sessions: 0, lastUsed: ago(2 * HOUR) }, NOW)).toBe("Last used 2h ago");
    expect(statusWords({ sessions: 0, lastUsed: ago(-2 * MIN) }, NOW)).toBe("Last used just now");
    expect(statusWords({ sessions: 0, lastUsed: null }, NOW)).toBe("No use recorded");
  });
});

describe("live or not active", () => {
  const live = (over: Partial<Parameters<typeof isLive>[0]>) =>
    isLive({ sessions: 0, lastUsed: null, made: null, ...over }, NOW);

  it("is live while a session works, or for 30 minutes after the last use", () => {
    expect(live({ sessions: 1, lastUsed: ago(2 * HOUR) })).toBe(true);
    expect(live({ lastUsed: ago(30 * MIN) })).toBe(true);
    expect(live({ lastUsed: ago(31 * MIN) })).toBe(false);
    expect(live({})).toBe(false);
  });

  it("puts one sign-in in both lists when only one of its computers is live", () => {
    const one = row("home", { last_used_at: ago(MIN) }, [on("A", MIN, 2), on("B", 3 * HOUR)]);
    expect([names(list([one]).live), names(list([one]).quiet)]).toEqual([["A"], ["B"]]);
  });

  it("shows a sign-in that was made a moment ago, and drops it when no agent comes", () => {
    expect(names(list([row("new", { created_at: ago(MIN) })]).live)).toEqual(["Claude Code"]);
    expect(names(list([row("new", { created_at: ago(HOUR) })]).quiet)).toEqual(["Claude Code"]);
  });

  it("says that a new sign-in is why its row is live", () => {
    const rows = [row("new", { created_at: ago(5 * MIN) }), row("old", { last_used_at: ago(5 * DAY) })];
    const [computer] = list(rows).live;
    expect(statusWords(computer, NOW)).toBe("Connected 5m ago");
  });

  it("gives a use with no run to the one computer of the sign-in", () => {
    const one = row("b", { credential: "box", client_name: "Lab", last_used_at: ago(MIN) }, [on("PC", 3 * DAY)]);
    const got = list([one]);
    expect([names(got.live), got.live[0].lastUsed, names(got.quiet)]).toEqual([["PC"], ago(MIN), []]);
  });

  it("does not give a computer the use of a run that named none", () => {
    const working = row("a", { last_used_at: ago(MIN) }, [on("lap", 3 * DAY), on(null, MIN, 1)]);
    const ended = row("a", { last_used_at: ago(50 * MIN) }, [on("lap", 3 * DAY), on(null, 10 * MIN)]);
    for (const one of [working, ended]) {
      expect([names(list([one]).live), names(list([one]).quiet)]).toEqual([["Claude Code"], ["lap"]]);
    }
    expect(statusWords(list([ended]).live[0], NOW)).toBe("Last used 10m ago");
  });

  it("gives it a row of its own when the sign-in has several computers", () => {
    const one = row("b", { credential: "box", client_name: "Lab", last_used_at: ago(MIN) }, [on("A", 3 * DAY), on("B", 4 * DAY)]);
    const got = list([one]);
    expect([names(got.live), names(got.quiet)]).toEqual([["Lab"], ["A", "B"]]);
  });

  it("says what the fold holds", () => {
    expect(quietWords(2, 15)).toBe("2 from the last 14 days, 15 sign-ins not used for 14 days");
    expect(quietWords(2, 0)).toBe("2 from the last 14 days");
    expect(quietWords(0, 1)).toBe("1 sign-in not used for 14 days");
  });
});

/** The shape of the owner's list on 2026-12-30: 18 sign-ins, 3 in use, 6 never used. */
const OWNER = [
  row("home", { credential: "box", client_name: "metorite-home", last_used_at: ago(MIN) }, [
    on("metorite-home", MIN, 2),
    on("aroh-dev-1", 2 * MIN, 6),
  ]),
  row("pc", { last_used_at: ago(2 * HOUR) }, [on("Ingenuity", 2 * HOUR)]),
  row("web", { client_name: "Claude", last_used_at: ago(3 * DAY) }),
  ...Array.from({ length: 9 }, (_, i) => row(`old${i}`, { last_used_at: ago(20 * DAY) })),
  ...Array.from({ length: 6 }, (_, i) => row(`never${i}`)),
];

describe("the owner's list", () => {
  it("is two live computers, two quiet ones and 15 unused sign-ins", () => {
    const got = list(OWNER);
    expect(names(got.live)).toEqual(["metorite-home", "aroh-dev-1"]);
    expect(names(got.quiet)).toEqual(["Ingenuity", "Claude"]);
    expect(signInCount(got.unused)).toBe(15);
    expect(foldWords(signInCount(got.unused))).toBe("15 sign-ins not used for 14 days");
  });

  it("leaves no sign-in out of the three lists", () => {
    const got = list(OWNER);
    const rows = [...got.live, ...got.quiet].flatMap((c) => c.items);
    const seen = new Set([...rows, ...got.unused].map((i) => ("row" in i ? i.row.id : "")));
    expect([...seen].sort()).toEqual(OWNER.map((r) => r.id).sort());
  });

  it("counts the two tokens of a machine as two sign-ins", () => {
    const agent = row("a", { credential: "box", client_name: "Lab", created_at: ago(40 * DAY) });
    const runner = row("r", { credential: "box", client_name: "Lab", created_at: ago(40 * DAY), scopes: ["box:runner"] });
    const got = list([agent, runner], true);
    expect(got.unused).toHaveLength(1);
    expect(signInCount(got.unused)).toBe(2);
  });
});

describe("the words of a Disconnect", () => {
  const item = {
    row: row("home", { credential: "box", client_name: "metorite-home" }, [
      on("metorite-home", MIN),
      on("aroh-dev-1", HOUR),
      on("metorite-vps", 25 * DAY),
    ]),
  };

  it("names each other computer that loses access", () => {
    expect(disconnectNote(item, "metorite-home")).toBe(
      "This sign-in is also used on aroh-dev-1 and metorite-vps. Each of them loses access too.",
    );
    expect(disconnectNote({ row: row("x", {}, [on("A", MIN), on("B", MIN)]) }, "a")).toBe(
      "This sign-in is also used on B. It loses access too.",
    );
  });

  it("names them in the fold too, and says nothing when there is none", () => {
    expect(disconnectNote(item, null)).toBe(
      "This sign-in was used on metorite-home, aroh-dev-1 and metorite-vps. Each of them loses access too.",
    );
    expect(disconnectNote({ row: row("x", {}, [on("A", MIN)]) }, "A")).toBeNull();
  });
});

describe("Remove all", () => {
  const stale = (id: string) => row(id, { last_used_at: ago(20 * DAY) });
  const asked = [stale("a"), stale("b"), stale("c")];

  beforeEach(() => void vi.useFakeTimers({ now: NOW }));
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("keeps a sign-in that was used since the page loaded, and skips one that is gone", () => {
    const plan = removePlan(asked, [stale("a"), row("b", { last_used_at: ago(MIN) })], false, NOW);
    expect([plan.send, plan.kept, plan.gone].map((rows) => rows.map((r) => r.id))).toEqual([["a"], ["b"], ["c"]]);
  });

  it("keeps a use that is new, also when it is old", () => {
    // The stamp moved since the page loaded, so the sign-in is in use somewhere.
    const plan = removePlan([row("a", { last_used_at: ago(30 * DAY) })], [stale("a")], false, NOW);
    expect(plan.send).toEqual([]);
  });

  it("keeps both tokens of a machine when one of them was used", () => {
    const token = (id: string, scopes: string[], used: string | null) =>
      row(id, { credential: "box", client_name: "Lab", created_at: ago(40 * DAY), scopes, last_used_at: used });
    const scopes = ["projects:read", "projects:write"];
    const loaded = [token("a", scopes, null), token("r", ["box:runner"], null)];
    const plan = removePlan(loaded, [token("a", scopes, null), token("r", ["box:runner"], ago(MIN))], true, NOW);
    expect(plan.send).toEqual([]);
    expect(plan.kept).toHaveLength(2);
  });

  function server(connections: AgentConnection[] | null, failing: string[] = []) {
    const deleted: string[] = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (init?.method === "DELETE") {
        const id = url.split("/").pop()!;
        deleted.push(id);
        return new Response(null, { status: failing.includes(id) ? 500 : 204 });
      }
      if (!connections) return new Response("{}", { status: 500 });
      return Response.json({ connections });
    });
    return deleted;
  }

  it("revokes each one on the existing route, and tells the one that failed", async () => {
    const deleted = server(asked, ["b"]);
    const result = await removeUnused(asked, NOW);
    expect(deleted).toEqual(["a", "b", "c"]);
    expect(result.off).toEqual(["a", "c"]);
    expect(result.failed.map((r) => r.id)).toEqual(["b"]);
    expect(removeTrouble(result)).toBe("1 sign-in of Claude Code was not removed. Try again.");
  });

  it("says that a used one stays", async () => {
    server([stale("a"), stale("b"), row("c", { last_used_at: ago(MIN) })]);
    const result = await removeUnused(asked, NOW);
    expect(result.off).toEqual(["a", "b"]);
    expect(removeTrouble(result)).toBe("1 sign-in was used again, so it stays.");
  });

  it("sends nothing when the list does not read", async () => {
    const deleted = server(null);
    const result = await removeUnused(asked, NOW);
    expect(deleted).toEqual([]);
    expect(removeTrouble(result)).toBe(LIST_NOT_READ_ALL);
  });

  it("gives the count in the dialog", () => {
    expect(removeAllCopy(15).title).toBe("Remove 15 sign-ins?");
    expect(removeAllCopy(1).title).toBe("Remove 1 sign-in?");
  });
});

describe("the page", () => {
  beforeEach(() => void vi.useFakeTimers({ now: NOW }));
  afterEach(() => void vi.useRealTimers());

  const page = (connections: AgentConnection[]) => {
    put(MY_AGENTS_KEY, { connections, changeAccess: true, quickStart: false });
    return renderToStaticMarkup(createElement(AgentsView, { canManageOrg: false }));
  };

  it("draws only the live computers above the fold", () => {
    const [main, fold] = page(OWNER).split('data-testid="computers-quiet"');
    expect(main.match(/data-computer="[^"]*"/g)).toEqual(['data-computer="metorite-home"', 'data-computer="aroh-dev-1"']);
    expect(main).not.toContain("Last used 2h ago");
    expect(fold.match(/data-computer="[^"]*"/g)).toEqual(['data-computer="Ingenuity"', 'data-computer="Claude"']);
    expect(fold).toContain("2 from the last 14 days, 15 sign-ins not used for 14 days");
  });

  it("says so when nothing is live, and shows no row", () => {
    const [main, fold] = page([row("pc", { last_used_at: ago(2 * HOUR) }, [on("Ingenuity", 2 * HOUR)])]).split(
      'data-testid="computers-quiet"',
    );
    expect(main).toContain("No computer is in use now.");
    expect(main).not.toContain("computer-row");
    expect(fold).toContain('data-computer="Ingenuity"');
  });

  it("shows a warning of a quiet box on the closed line", () => {
    const box = (over: Partial<AgentConnection>) =>
      page([row("b", { credential: "box", client_name: "Lab", last_used_at: ago(2 * HOUR), ...over })]);
    const line = (html: string) => html.split('data-testid="computers-quiet"')[1].split("hidden")[0];
    expect(line(box({ expires_at: ago(-2 * DAY) }))).toContain("Expires soon");
    expect(line(box({}))).not.toContain("Expires soon");
  });

  it("draws the computers and one fold, and keeps each sign-in in the page", () => {
    const html = page(OWNER);
    expect(html.match(/data-testid="computer-row"/g)).toHaveLength(4);
    expect(html).toContain("Working now, 6 sessions");
    expect(html).toContain("15 sign-ins not used for 14 days");
    expect(html).toContain("Remove all");
    for (const one of OWNER) expect(html).toContain(`data-agent-id="${one.id}"`);
    expect(html).toContain("No use recorded");
    expect(html.toLowerCase()).not.toContain("token refresh");
  });

  it("says Disconnect on a computer and Remove in the fold", () => {
    const html = page(OWNER);
    const [used, unused] = html.split('data-testid="computers-unused"');
    expect(used).toContain('aria-label="Disconnect claude.ai"');
    expect(used).not.toContain('aria-label="Remove claude.ai"');
    expect(unused).toContain('aria-label="Remove claude.ai"');
    expect(unused).not.toContain('aria-label="Disconnect claude.ai"');
  });
});
