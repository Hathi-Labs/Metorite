// The poll of the Connect a box dialog (BOX-ON-1, task 4779). No DOM: the runner is
// node, and the clock is fake. Every rule of the header of `boxSeen.ts` has a case
// that fails when the rule breaks. The mutation for each is in the case comment.
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AgentsError, type AgentConnection } from "./agents";
import {
  BOX_CONNECTED_NOTE,
  BOX_KEEP_NOTE,
  BOX_KEEP_TEXT,
  BOX_NOW_NOTE,
  BOX_CONNECTED_TEXT,
  BOX_SEEN_EVERY_MS,
  BOX_SEEN_GIVE_UP_MS,
  BOX_STOPPED_TEXT,
  BOX_TIMEOUT_TEXT,
  BOX_WAITING_TEXT,
  stampMoved,
  watchBoxSeen,
  type BoxSeenState,
} from "./boxSeen";

const ID = "7f0c1b9e-0000-4000-8000-000000000001";
const T0 = "2026-12-01T10:00:00+00:00";
const T1 = "2026-12-01T10:05:00+00:00";

function row(over: Partial<AgentConnection> = {}): AgentConnection {
  return {
    id: ID,
    member_email: "a@x.test",
    client_name: "build-server",
    client_origin: "urn:metorite:box",
    scopes: ["projects:read"],
    pinned_projects: [],
    include_personal: false,
    created_at: T0,
    last_used_at: null,
    expires_at: "2027-01-01T00:00:00+00:00",
    credential: "box",
    ...over,
  };
}

/** A list that answers from a queue, then repeats its last answer. */
function answers(...queue: Array<AgentConnection[] | null | Error>) {
  let i = 0;
  const fetchRows = vi.fn(async () => {
    const next = queue[Math.min(i, queue.length - 1)];
    i += 1;
    if (next instanceof Error) throw next;
    return next;
  });
  return fetchRows;
}

function start(
  fetchRows: () => Promise<AgentConnection[] | null>,
  extra: Partial<Parameters<typeof watchBoxSeen>[0]> = {},
) {
  const states: BoxSeenState[] = [];
  const stop = watchBoxSeen({
    connectionId: ID,
    rotate: false,
    onState: (s) => states.push(s),
    fetchRows,
    isHidden: () => false,
    ...extra,
  });
  return { states, stop };
}

const tick = async (ms: number) => {
  await vi.advanceTimersByTimeAsync(ms);
};

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("a new box", () => {
  it("reads at once, then every 5 seconds, and says Connected at the first stamp", async () => {
    // Mutation: poll every 1 s, or only after the first wait: the counts below fail.
    const fetchRows = answers([row()], [row()], [row({ last_used_at: T1 })]);
    const { states } = start(fetchRows);
    await tick(0);
    expect(fetchRows).toHaveBeenCalledTimes(1);
    await tick(BOX_SEEN_EVERY_MS - 1);
    expect(fetchRows).toHaveBeenCalledTimes(1);
    await tick(1);
    expect(fetchRows).toHaveBeenCalledTimes(2);
    expect(states).toEqual([]);
    await tick(BOX_SEEN_EVERY_MS);
    expect(states).toEqual(["connected"]);
  });

  it("stops at the first connected answer", async () => {
    // Mutation: keep scheduling after "connected": the count after the wait grows.
    const fetchRows = answers([row({ last_used_at: T1 })]);
    const { states } = start(fetchRows);
    await tick(0);
    expect(states).toEqual(["connected"]);
    await tick(10 * BOX_SEEN_EVERY_MS);
    expect(fetchRows).toHaveBeenCalledTimes(1);
    expect(states).toEqual(["connected"]);
  });

  it("keeps waiting while the row is not in the list, or has no stamp", async () => {
    const fetchRows = answers([], [row({ id: "another" })], [row()]);
    const { states } = start(fetchRows);
    await tick(3 * BOX_SEEN_EVERY_MS);
    expect(states).toEqual([]);
    expect(fetchRows.mock.calls.length).toBeGreaterThanOrEqual(3);
  });

  it("reads the row of its own connection id, and no other row", async () => {
    // Mutation: take the first row, or any row with a stamp.
    const other = row({ id: "another", last_used_at: T1 });
    const { states } = start(answers([other, row()]));
    await tick(2 * BOX_SEEN_EVERY_MS);
    expect(states).toEqual([]);
  });
});

describe("a rotation", () => {
  it("takes the stamp of the first read as its reference", async () => {
    // Mutation: treat any non-null stamp as connected for a rotation.
    const fetchRows = answers([row({ last_used_at: T0 })], [row({ last_used_at: T0 })], [row({ last_used_at: T1 })]);
    const { states } = start(fetchRows, { rotate: true });
    await tick(0);
    expect(states).toEqual([]);
    await tick(BOX_SEEN_EVERY_MS);
    expect(states).toEqual([]);
    await tick(BOX_SEEN_EVERY_MS);
    expect(states).toEqual(["connected"]);
  });

  it("makes the first read even in a hidden tab", async () => {
    const fetchRows = answers([row({ last_used_at: T0 })]);
    start(fetchRows, { rotate: true, isHidden: () => true });
    await tick(0);
    expect(fetchRows).toHaveBeenCalledTimes(1);
  });

  it("a row with no stamp at the reference counts the first stamp as a call", async () => {
    const { states } = start(answers([row()], [row({ last_used_at: T1 })]), { rotate: true });
    await tick(BOX_SEEN_EVERY_MS);
    expect(states).toEqual(["connected"]);
  });
});

describe("a caller with its own sign (FORGE-8d-1)", () => {
  const isSeen = (r: AgentConnection) => r.place?.offer === true && r.place.starts === "now";
  const place = { name: "x", detail: null, starts: "now", starts_text: "", offer: true, order: 0 };

  it("a stamp that moves is no proof, and only the sign ends the poll", async () => {
    // Mutation: read the stamp too when `isSeen` is there.
    const fetchRows = answers(
      [row()],
      [row({ last_used_at: T0, place: { ...place, offer: false } })],
      [row({ last_used_at: T1, place: { ...place, offer: false } })],
      [row({ last_used_at: T1, place: { ...place, starts: "offline" } })],
      [row({ id: "another", place }), row({ last_used_at: T1 })],
      [row({ last_used_at: T1, place })],
    );
    const { states } = start(fetchRows, { isSeen });
    await tick(4 * BOX_SEEN_EVERY_MS);
    expect(fetchRows).toHaveBeenCalledTimes(5);
    expect(states).toEqual([]);
    await tick(BOX_SEEN_EVERY_MS);
    expect(states).toEqual(["connected"]);
  });

  it("gives each own row that is not the sign to onRow, and never the last one (FORGE-8f)", async () => {
    // Mutation: call `onRow` before `isSeen`, or for a row of another connection.
    const got: unknown[] = [];
    const fetchRows = answers([row({ id: "another", place })], [row({ last_used_at: T0 })], [row({ last_used_at: T1, place })]);
    const { states } = start(fetchRows, { isSeen, onRow: (r) => got.push(r && r.last_used_at) });
    await tick(2 * BOX_SEEN_EVERY_MS);
    expect(got).toEqual([T0]);
    expect(states).toEqual(["connected"]);
  });

  it("ends as stopped when the row was there and is gone, so a revoked machine never reads as connected", async () => {
    // Mutation: drop `hadRow`. A new row that is not in the first list then stops the check.
    const got: unknown[] = [];
    const fetchRows = answers([], [row({ last_used_at: T0 })], []);
    const { states } = start(fetchRows, { isSeen, onRow: (r) => got.push(r && r.last_used_at) });
    await tick(2 * BOX_SEEN_EVERY_MS);
    expect(states).toEqual([]);
    await tick(BOX_SEEN_EVERY_MS);
    expect(got).toEqual([T0, null]);
    expect(states).toEqual(["stopped"]);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("one answer without the row ends nothing, and two that are not in a row end nothing (task 7041)", async () => {
    // A damaged answer reads as an empty list. Mutation: never set `misses` back to 0.
    const got: unknown[] = [];
    const fetchRows = answers([row({ last_used_at: T0 })], [], [row({ last_used_at: T0 })], [], [row({ last_used_at: T1, place })]);
    const { states } = start(fetchRows, { isSeen, onRow: (r) => got.push(r && r.last_used_at) });
    await tick(3 * BOX_SEEN_EVERY_MS);
    expect(states).toEqual([]);
    await tick(BOX_SEEN_EVERY_MS);
    expect(got).toEqual([T0, T0]);
    expect(states).toEqual(["connected"]);
  });

  it("a revoke at the ten minutes gets its second read, and a fault then ends the check (task 7041)", async () => {
    // Mutation: end as `timeout` with one miss, or read again with no bound.
    for (const [last, state, reads] of [["gone", "stopped", 3], ["fault", "timeout", 3]] as const) {
      let hidden = false;
      let n = 0;
      const fetchRows = vi.fn(async () => {
        n += 1;
        if (n === 1) return [row({ last_used_at: T0 })];
        if (n > 2 && last === "fault") throw new Error("no answer");
        return [];
      });
      const { states } = start(fetchRows, { isSeen, isHidden: () => hidden });
      await tick(0);
      hidden = true;
      await tick(BOX_SEEN_GIVE_UP_MS + 3 * BOX_SEEN_EVERY_MS);
      expect(states).toEqual([state]);
      expect(fetchRows).toHaveBeenCalledTimes(reads);
      expect(vi.getTimerCount()).toBe(0);
    }
  });

  it("stop() ends it, and the ten minutes hold", async () => {
    const { stop } = start(answers([row()]), { isSeen });
    await tick(0);
    stop();
    expect(vi.getTimerCount()).toBe(0);
    const { states } = start(answers([row({ last_used_at: T1 })]), { isSeen });
    await tick(BOX_SEEN_GIVE_UP_MS);
    expect(states).toEqual(["timeout"]);
  });
});

describe("stampMoved", () => {
  it("compares two server stamps, never the clock of the browser", () => {
    expect(stampMoved(null, null)).toBe(false);
    expect(stampMoved(T1, null)).toBe(true);
    expect(stampMoved(T0, T0)).toBe(false);
    expect(stampMoved(T1, T0)).toBe(true);
    expect(stampMoved(T0, T1)).toBe(false);
    expect(stampMoved("not a date", null)).toBe(false);
  });
});

describe("the bounds", () => {
  it("gives up after 10 minutes, says so, and makes no more request", async () => {
    // Mutation: no give-up (the poll runs forever), or a state other than timeout.
    const fetchRows = answers([row()]);
    const { states } = start(fetchRows);
    await tick(BOX_SEEN_GIVE_UP_MS - 1);
    expect(states).toEqual([]);
    await tick(1);
    expect(states).toEqual(["timeout"]);
    const calls = fetchRows.mock.calls.length;
    expect(calls).toBe(BOX_SEEN_GIVE_UP_MS / BOX_SEEN_EVERY_MS);
    await tick(60 * 60_000);
    expect(fetchRows).toHaveBeenCalledTimes(calls);
    expect(states).toEqual(["timeout"]);
  });

  it("makes one request at a time", async () => {
    // Mutation: setInterval in place of a timer that starts after the answer.
    let release: (rows: AgentConnection[]) => void = () => undefined;
    const fetchRows = vi.fn(
      () =>
        new Promise<AgentConnection[]>((resolve) => {
          release = resolve;
        }),
    );
    start(fetchRows);
    await tick(5 * 60_000);
    expect(fetchRows).toHaveBeenCalledTimes(1);
    release([row()]);
    await tick(BOX_SEEN_EVERY_MS);
    expect(fetchRows).toHaveBeenCalledTimes(2);
  });

  it("makes no request while the tab is hidden, and goes on when it shows", async () => {
    // Mutation: ignore isHidden.
    let hidden = false;
    const fetchRows = answers([row()]);
    start(fetchRows, { isHidden: () => hidden });
    await tick(0);
    expect(fetchRows).toHaveBeenCalledTimes(1);
    hidden = true;
    await tick(10 * BOX_SEEN_EVERY_MS);
    expect(fetchRows).toHaveBeenCalledTimes(1);
    hidden = false;
    await tick(BOX_SEEN_EVERY_MS);
    expect(fetchRows).toHaveBeenCalledTimes(2);
  });

  it("the ten minutes run on the wall clock, in a hidden tab too", async () => {
    let hidden = false;
    const { states } = start(answers([row()]), { isHidden: () => hidden });
    await tick(0);
    hidden = true;
    await tick(BOX_SEEN_GIVE_UP_MS);
    expect(states).toEqual(["timeout"]);
  });

  it("a hidden tab gets one last read before it gives up", async () => {
    // Mutation: give up with no read, or go on after the last one.
    const fetchRows = answers([row()], [row({ last_used_at: T1 })]);
    const { states } = start(fetchRows, { isHidden: () => true });
    await tick(BOX_SEEN_GIVE_UP_MS);
    expect(states).toEqual(["connected"]);
    expect(fetchRows).toHaveBeenCalledTimes(2);
    const dead = vi.fn(async (): Promise<AgentConnection[]> => Promise.reject(new Error("no network")));
    const second = start(dead, { isHidden: () => true });
    await tick(2 * BOX_SEEN_GIVE_UP_MS);
    expect(second.states).toEqual(["timeout"]);
    expect(dead).toHaveBeenCalledTimes(2);
  });

  it("stop() ends it: no timer, no request, no state, also for an answer in flight", async () => {
    // Mutation: stop() that does not clear the timer, or onState after stop.
    let release: (rows: AgentConnection[]) => void = () => undefined;
    const fetchRows = vi.fn(
      () =>
        new Promise<AgentConnection[]>((resolve) => {
          release = resolve;
        }),
    );
    const { states, stop } = start(fetchRows);
    await tick(0);
    stop();
    release([row({ last_used_at: T1 })]);
    await tick(BOX_SEEN_GIVE_UP_MS);
    expect(fetchRows).toHaveBeenCalledTimes(1);
    expect(states).toEqual([]);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("stop() between two reads leaves no timer", async () => {
    const fetchRows = answers([row()]);
    const { stop } = start(fetchRows);
    await tick(BOX_SEEN_EVERY_MS);
    stop();
    expect(vi.getTimerCount()).toBe(0);
    await tick(BOX_SEEN_GIVE_UP_MS);
    expect(fetchRows).toHaveBeenCalledTimes(2);
  });
});

describe("a failed request", () => {
  it.each([401, 403])("a %s stops the poll with a plain state", async (status) => {
    // Mutation: retry on 401 or 403.
    const fetchRows = answers(new AgentsError(`The list did not load (${status}).`, status));
    const { states } = start(fetchRows);
    await tick(10 * BOX_SEEN_EVERY_MS);
    expect(states).toEqual(["stopped"]);
    expect(fetchRows).toHaveBeenCalledTimes(1);
  });

  it("the flag-off answer (null) stops the poll", async () => {
    const { states } = start(answers(null));
    await tick(BOX_SEEN_EVERY_MS);
    expect(states).toEqual(["stopped"]);
  });

  it.each([
    ["a 500", new AgentsError("The list did not load (500).", 500)],
    ["a 503", new AgentsError("The list did not load (503).", 503)],
    ["a network fault", new TypeError("Failed to fetch")],
  ])("%s does not crash, and the next read still runs", async (_name, err) => {
    // Mutation: let the error out of the timer, or end the poll on any error.
    const fetchRows = answers(err, err, [row({ last_used_at: T1 })]);
    const { states } = start(fetchRows);
    await tick(2 * BOX_SEEN_EVERY_MS);
    expect(states).toEqual(["connected"]);
  });

  it("an error with a token in its text never reaches the state", async () => {
    // The state is one of four words. Mutation: pass err.message to onState.
    const fake = "mbt" + "_" + "x".repeat(43);
    const { states } = start(answers(new Error(`boom ${fake}`), new AgentsError(fake, 403)));
    await tick(3 * BOX_SEEN_EVERY_MS);
    expect(JSON.stringify(states)).not.toContain(fake);
    expect(states).toEqual(["stopped"]);
  });
});

describe("the request", () => {
  it("is the one list of the member, with no token, no header and no body", async () => {
    // Mutation: add a token or a query to the call.
    const fake = "mbt" + "_" + "y".repeat(43);
    const calls: Array<[unknown, RequestInit | undefined]> = [];
    vi.stubGlobal("fetch", async (input: unknown, init?: RequestInit) => {
      calls.push([input, init]);
      return new Response(JSON.stringify({ connections: [row({ last_used_at: T1 })] }), { status: 200 });
    });
    const states: BoxSeenState[] = [];
    watchBoxSeen({ connectionId: ID, rotate: false, onState: (s) => states.push(s), isHidden: () => false });
    await tick(0);
    expect(states).toEqual(["connected"]);
    expect(calls).toEqual([["/api/agent-access/connections", { cache: "no-store" }]]);
    expect(JSON.stringify(calls)).not.toContain(fake);
    expect(JSON.stringify(calls)).not.toContain("mbt_");
  });

  it("a 401 from the real list function stops the poll", async () => {
    vi.stubGlobal("fetch", async () => new Response("{}", { status: 401 }));
    const states: BoxSeenState[] = [];
    watchBoxSeen({ connectionId: ID, rotate: false, onState: (s) => states.push(s), isHidden: () => false });
    await tick(BOX_SEEN_EVERY_MS);
    expect(states).toEqual(["stopped"]);
  });
});

describe("the words", () => {
  it("say what is true, and promise no agent run", () => {
    expect(BOX_WAITING_TEXT).toBe("Waiting for the box...");
    expect(BOX_CONNECTED_TEXT).toBe("Connected, seen just now");
    expect(BOX_TIMEOUT_TEXT).toBe(
      "Still waiting. You can close this dialog. The box shows in the list when it connects.",
    );
    expect(BOX_STOPPED_TEXT).toContain("You can close this dialog");
    // Step 5 of the dialog holds the Agents map line, so the note says it once less.
    expect(BOX_CONNECTED_NOTE).toBe("The box called the server with its token.");
    expect(BOX_CONNECTED_NOTE).not.toMatch(/agent starts|Agents map|run/i);
    // A plain Rotate claims a call, not a Connected box.
    expect(BOX_KEEP_TEXT).toBe("The box called the server");
    expect(BOX_KEEP_NOTE).toContain("can come from the old token");
    expect(BOX_KEEP_NOTE).toContain("The new token is in use after you run the connect command again.");
    expect(BOX_NOW_NOTE).not.toContain("24 hours");
  });
});

describe("the files", () => {
  const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf8");

  it("boxSeen.ts takes no token, and the dialog files log nothing", () => {
    // Mutation: a `token` field on the options, or a console call.
    const poll = read("./boxSeen.ts");
    const opts = poll.slice(poll.indexOf("export interface WatchBoxSeenOptions"), poll.indexOf("/** The status of a refused"));
    expect(opts).not.toMatch(/token/i);
    for (const rel of ["./boxSeen.ts", "../components/BoxSeen.tsx", "../components/BoxConnect.tsx"]) {
      expect(read(rel)).not.toMatch(/console\.|localStorage|sessionStorage/);
    }
    expect(read("../components/BoxSeen.tsx")).not.toMatch(/\bissued\b|\.token\b/);
  });

  it("the poll is the only timer of the Connect a box dialog", () => {
    // Mutation: a setTimeout in BoxConnect.tsx, BoxSeen.tsx or box.ts.
    expect(read("./boxSeen.ts")).toMatch(/setTimeout\(/);
    expect(read("./boxSeen.ts")).not.toMatch(/setInterval/);
    for (const rel of ["../components/BoxConnect.tsx", "../components/BoxSeen.tsx", "./box.ts"]) {
      expect(read(rel)).not.toMatch(/setInterval|setTimeout/);
    }
  });
});
