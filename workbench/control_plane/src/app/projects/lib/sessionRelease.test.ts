/**
 * The release of a session on the Agents map (WS-MCP SW-62 item 4, task 4137).
 *
 * - `releaseOffered` shows "Release all runs" only when the org has it on and
 *   no open run of the session works.
 * - A 409 of the route for runs that wait becomes a second question with
 *   their count. The confirmed call sends `confirm: true`.
 * - The session read carries `can_release` through the parser.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { AgentSessionRelease } from "../components/AgentSessionRelease";
import { ProjectsApiError } from "./api";
import { parseAgentMap } from "./agentMap";
import { run, session } from "./agentLensesFixtures";
import { type SessionRead, sessionRead } from "./agentSessionReads";
import {
  NOTHING_RELEASED,
  SESSION_RELEASE_COPY,
  openRuns,
  releaseAftermath,
  releaseAsk,
  releaseDone,
  releaseOffered,
  releaseWaitBody,
  runRelease,
  waitingOf,
} from "./sessionRelease";

const ready = (runs: unknown[], canRelease = true): SessionRead => {
  const map = parseAgentMap({
    sessions: [session("s1", { state: "quiet" })],
    runs,
    lines: [],
    count: runs.length,
    truncated: false,
    viewer: "member",
    can_release: canRelease,
  });
  return sessionRead(map, "s1");
};

describe("the session read carries the flag", () => {
  it("reads can_release only when it is true", () => {
    const on = ready([run("r1", "s1")]);
    expect(on.kind === "ready" && on.canRelease).toBe(true);
    const off = ready([run("r1", "s1")], false);
    expect(off.kind === "ready" && "canRelease" in off).toBe(false);
  });
});

describe("releaseOffered: the button's visibility rule", () => {
  it("offers it for a session whose open runs are all quiet", () => {
    expect(releaseOffered(ready([run("r1", "s1", { state: "stale", quiet: true }), run("r2", "s1", { state: "stale", quiet: true })]))).toBe(true);
  });
  it("offers it when a run waits on a person, so the route asks first", () => {
    expect(releaseOffered(ready([run("r1", "s1", { state: "stale", quiet: true }), run("r2", "s1", { state: "awaiting" })]))).toBe(true);
  });
  it("counts an ended run as no obstacle, and an ended session as nothing to release", () => {
    expect(releaseOffered(ready([run("r1", "s1", { state: "stale", quiet: true }), run("r2", "s1", { state: "completed" })]))).toBe(true);
    expect(releaseOffered(ready([run("r1", "s1", { state: "released" }), run("r2", "s1", { state: "completed" })]))).toBe(false);
  });
  it("never offers it while a run works or parks", () => {
    expect(releaseOffered(ready([run("r1", "s1", { state: "stale", quiet: true }), run("r2", "s1", { state: "working" })]))).toBe(false);
    expect(releaseOffered(ready([run("r1", "s1", { state: "waiting", waiting_on: "ci" })]))).toBe(false);
  });
  it("never offers it with the flag off, or before the read is ready", () => {
    expect(releaseOffered(ready([run("r1", "s1", { state: "stale", quiet: true })], false))).toBe(false);
    expect(releaseOffered({ kind: "loading" })).toBe(false);
    expect(releaseOffered({ kind: "error" })).toBe(false);
    expect(releaseOffered(undefined)).toBe(false);
  });
  it("counts the open runs only", () => {
    const read = ready([run("r1", "s1", { state: "stale", quiet: true }), run("r2", "s1", { state: "released" })]);
    expect(read.kind === "ready" && openRuns(read.runs).map((r) => r.run_id)).toEqual(["r1"]);
  });
});

describe("the button draws by the rule", () => {
  const html = (read: SessionRead) =>
    renderToStaticMarkup(createElement(AgentSessionRelease, { sessionId: "s1", name: "lane-1", read }));
  it("draws the button for a quiet session", () => {
    expect(html(ready([run("r1", "s1", { state: "stale", quiet: true })]))).toContain(SESSION_RELEASE_COPY.button);
  });
  it("draws nothing for a working session", () => {
    expect(html(ready([run("r1", "s1", { state: "working" })]))).toBe("");
  });
});

describe("the words", () => {
  it("says how many runs, and that it cannot be undone", () => {
    const ask = releaseAsk(5, "lane-1");
    expect(ask.body).toContain("the 5 open runs of lane-1");
    expect(ask.body).toContain("You cannot undo this.");
    expect(ask.body).toContain("Each task goes to To Do when work started on it, else back to where it was.");
    expect(ask.confirmLabel).toBe("Release 5 runs");
    expect(releaseAsk(1, "lane-1").confirmLabel).toBe("Release 1 run");
  });
  it("names how many runs wait", () => {
    expect(releaseWaitBody(2)).toBe("2 runs of this session wait on a person. Release them too?");
    expect(releaseWaitBody(1)).toBe("1 run of this session waits on a person. Release it too?");
  });
  it("says what the release did", () => {
    expect(releaseDone({ released: 5, skipped: 0, waiting: 0 })).toBe("Released 5 runs.");
    expect(releaseDone({ released: 2, skipped: 1, waiting: 0 })).toBe("Released 2 runs. 1 run stayed open.");
  });
});

describe("the 409 path", () => {
  const wait409 = new ProjectsApiError("2 of these runs wait.", 409, { error: "runs_wait", waiting: 2, message: "2 of these runs wait." });
  it("reads the count of a 409 for runs that wait, and nothing else", () => {
    expect(waitingOf(wait409)).toBe(2);
    expect(waitingOf(new ProjectsApiError("Held.", 409, { error: "task_held" }))).toBeNull();
    expect(waitingOf(new ProjectsApiError("Not Found", 404, "Not Found"))).toBeNull();
    expect(waitingOf(new Error("x"))).toBeNull();
  });
  it("asks again with the count, then sends confirm", async () => {
    const call = vi
      .fn()
      .mockRejectedValueOnce(wait409)
      .mockResolvedValueOnce({ released: 3, skipped: 0, waiting: 2 });
    const first = await runRelease(call, "s1", { confirm: false, projectId: "p1" });
    expect(first).toEqual({ kind: "ask", waiting: 2 });
    expect(call).toHaveBeenLastCalledWith("s1", { confirm: false, projectId: "p1" });
    const second = await runRelease(call, "s1", { confirm: true, projectId: "p1" });
    expect(second).toEqual({ kind: "done", result: { released: 3, skipped: 0, waiting: 2 } });
    expect(call).toHaveBeenLastCalledWith("s1", { confirm: true, projectId: "p1" });
  });
  it("turns any other failure into a line that says what to do next", async () => {
    const call = vi.fn().mockRejectedValue(new ProjectsApiError("Not Found", 404, "Not Found"));
    expect(await runRelease(call, "s1", { confirm: false })).toEqual({
      kind: "error",
      message: "Could not release the runs. Not Found. Try again.",
    });
    // A confirmed call that meets a 409 again does not ask a third time.
    const again = vi.fn().mockRejectedValue(wait409);
    expect((await runRelease(again, "s1", { confirm: true })).kind).toBe("error");
  });
});

describe("what follows an outcome", () => {
  it("a release that ended runs is a success toast, and the map reads again", () => {
    expect(releaseAftermath({ kind: "done", result: { released: 3, skipped: 1, waiting: 0 } })).toEqual({
      toast: "Released 3 runs. 1 run stayed open.",
      failure: null,
      ask: null,
      reread: true,
    });
  });
  it("a release that ended no run is no success: no toast, a line that says who can end them", () => {
    const next = releaseAftermath({ kind: "done", result: { released: 0, skipped: 3, waiting: 0 } });
    expect(next.toast).toBeNull();
    expect(next.failure).toBe(NOTHING_RELEASED);
    expect(NOTHING_RELEASED).toContain("an admin");
    expect(next.reread).toBe(true);
  });
  it("a failure keeps a line and reads the map again, because some runs may have ended", () => {
    expect(releaseAftermath({ kind: "error", message: "Could not release the runs. Try again." })).toEqual({
      toast: null,
      failure: "Could not release the runs. Try again.",
      ask: null,
      reread: true,
    });
  });
  it("a 409 asks again and reads nothing", () => {
    expect(releaseAftermath({ kind: "ask", waiting: 2 })).toEqual({ toast: null, failure: null, ask: 2, reread: false });
  });
});
