/**
 * STU-CF-R2 fence: the marks and "Mira is working" follow the build thread of THIS app (verifier
 * finding F10).
 *
 * Mutation 1: make `buildRunning` true for any live run. "a run of another chat" turns red.
 * Mutation 2: drop the `onOwnSave` listener of `watchTurns`. "a file that the member saved" turns red.
 * Mutation 3: read the files of any chat run in `useTurnMarks`. "asks the build threads of the app" turns red.
 */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import type { FileMark } from "./ideShell";
import { buildRunning, watchTurns } from "./turnWatch";

type Files = Record<string, string>;

function rig(start: Files) {
  const threads = ["build-1"];
  let active = new Set<string>();
  let stored: Files = start;
  let server: Files = start;
  let marks: Record<string, FileMark> = {};
  let building = false;
  let check = () => {};
  let tick = () => {};
  let own: (was: Files, now: Files) => void = () => {};
  const stop = watchTurns({
    running: () => buildRunning(threads, active),
    subscribe: (fn) => { check = fn; return () => {}; },
    stored: () => stored,
    refresh: async () => { stored = server; return server; },
    onOwnSave: (fn) => { own = fn; return () => {}; },
    every: (fn) => { tick = fn; return () => { tick = () => {}; }; },
    marks: (m) => { marks = m; },
    building: (b) => { building = b; },
  });
  const settle = () => new Promise<void>((done) => setTimeout(done, 0));
  return {
    stop,
    run: async (...ids: string[]) => { active = new Set(ids); check(); await settle(); },
    agentWrites: async (next: Files) => { server = next; tick(); await settle(); },
    memberSaves: (next: Files) => { const was = stored; stored = next; server = next; own(was, next); },
    marks: () => marks,
    building: () => building,
  };
}

describe("the watch of a turn", () => {
  it("a run of another chat says nothing and marks nothing", async () => {
    const r = rig({ "a.ts": "1" });
    await r.run("some-other-chat");
    expect(r.building()).toBe(false);
    await r.agentWrites({ "a.ts": "2" });
    expect(r.marks()).toEqual({});
  });

  it("a run of the build thread says so and marks what Mira wrote", async () => {
    const r = rig({ "a.ts": "1" });
    await r.run("build-1", "some-other-chat");
    expect(r.building()).toBe(true);
    await r.agentWrites({ "a.ts": "2", "b.ts": "new" });
    expect(r.marks()).toEqual({ "a.ts": "changed", "b.ts": "new" });
    await r.run("some-other-chat");
    expect(r.building()).toBe(false);
    expect(r.marks()).toEqual({ "a.ts": "changed", "b.ts": "new" });
  });

  it("a file that the member saved is not marked, during a run and after it", async () => {
    const r = rig({ "a.ts": "1", "mine.ts": "1" });
    await r.run("build-1");
    r.memberSaves({ "a.ts": "1", "mine.ts": "edited by me" });
    await r.agentWrites({ "a.ts": "2", "mine.ts": "edited by me" });
    expect(r.marks()).toEqual({ "a.ts": "changed" });
    await r.run();
    r.memberSaves({ "a.ts": "then me", "mine.ts": "edited by me", "added.ts": "me" });
    expect(r.marks()).toEqual({});
  });

  it("asks the build threads of the app, through the public read of the sessions", () => {
    const hook = readFileSync(new URL("./useTurnMarks.ts", import.meta.url), "utf8");
    expect(hook).toContain('import { buildThreadsOf } from "@/lib/sessions";');
    expect(hook).toContain("buildRunning(buildThreadsOf(pkg), active)");
  });
});
