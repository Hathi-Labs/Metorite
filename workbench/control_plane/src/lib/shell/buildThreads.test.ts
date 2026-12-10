// The build threads of the assistant dock (STU-CF-R2, owner 2026-12-07).
//
// R7 fence `studio-build-threads`: the dock shows ONE build thread of the app while the IDE builds it, lists only that app's
// threads, hides every build thread from the regular chat, gives the regular chat back on leave, and reads "Building · name".

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { addBuildThread, bindChatScope, buildThreadIds, buildThreadsOf, type ChatSession } from "@/lib/sessions";
import { __resetAssistantForTests, assistantState, setAssistantBuild, setAssistantSession } from "@/lib/shell/assistant";
import { buildTitle, pickBuildThread, visibleSessions } from "@/lib/shell/buildThreads";

class MemoryStorage {
  private map = new Map<string, string>();
  getItem(k: string): string | null { return this.map.get(k) ?? null; }
  setItem(k: string, v: string): void { this.map.set(k, v); }
  removeItem(k: string): void { this.map.delete(k); }
}

const row = (id: string, updatedAt: string, extra: Partial<ChatSession> = {}): ChatSession => ({
  id, name: id, agentName: "orchestrator", createdAt: updatedAt, updatedAt, messageCount: 2, ...extra,
});

beforeEach(() => {
  const storage = new MemoryStorage();
  vi.stubGlobal("window", { localStorage: storage });
  vi.stubGlobal("localStorage", storage);
  bindChatScope("m@x.test|org-1");
  __resetAssistantForTests();
});
afterEach(() => {
  bindChatScope(null);
  vi.unstubAllGlobals();
});

describe("the link of an app to its threads", () => {
  it("keeps the newest first, and each id once", () => {
    addBuildThread("pkg-a", "t1");
    addBuildThread("pkg-a", "t2");
    addBuildThread("pkg-a", "t1");
    addBuildThread("pkg-b", "t3");
    expect(buildThreadsOf("pkg-a")).toEqual(["t1", "t2"]);
    expect(buildThreadsOf("pkg-none")).toEqual([]);
    expect([...buildThreadIds()].sort()).toEqual(["t1", "t2", "t3"]);
  });
});

describe("which chats the dock lists", () => {
  const all = [row("reg1", "2026-12-01T10:00:00Z"), row("a1", "2026-12-02T10:00:00Z"), row("a2", "2026-12-03T10:00:00Z"), row("b1", "2026-12-03T11:00:00Z")];
  const threads = { of: ["a1", "a2"], all: new Set(["a1", "a2", "b1"]) };
  it("a build lists only the threads of its app", () => {
    expect(visibleSessions(all, { pkg: "a", name: "A" }, threads).map((s) => s.id)).toEqual(["a1", "a2"]);
  });
  it("the regular list holds no build thread of any app", () => {
    expect(visibleSessions(all, null, threads).map((s) => s.id)).toEqual(["reg1"]);
  });
  it("reopens the newest thread that is not archived, with no age rule", () => {
    expect(pickBuildThread(all, ["a1", "a2"])?.id).toBe("a2");
    expect(pickBuildThread([row("a2", "2026-12-03T10:00:00Z", { archivedAt: "x" }), all[1]], ["a1", "a2"])?.id).toBe("a1");
    expect(pickBuildThread(all, ["zz"])).toBeNull();
  });
});

describe("the header", () => {
  it("reads Building · name", () => {
    expect(buildTitle("Estimate")).toBe("Building · Estimate");
    expect(buildTitle("  «X»  ")).toBe("Building · X");
    expect(buildTitle("")).toBe("Building");
  });
});

describe("the store", () => {
  it("entering a build clears the choice and keeps the regular chat, leaving gives it back", () => {
    setAssistantSession("regular-1");
    setAssistantBuild({ pkg: "a", name: "A" });
    expect(assistantState().sessionId).toBeNull();
    expect(assistantState().build).toEqual({ pkg: "a", name: "A" });
    setAssistantSession("a-thread");
    setAssistantBuild(null);
    expect(assistantState().sessionId).toBe("regular-1");
    expect(assistantState().build).toBeNull();
  });
  it("a move from one app to another keeps the first regular chat", () => {
    setAssistantSession("regular-1");
    setAssistantBuild({ pkg: "a", name: "A" });
    setAssistantSession("a-thread");
    setAssistantBuild({ pkg: "b", name: "B" });
    expect(assistantState().sessionId).toBeNull();
    setAssistantBuild(null);
    expect(assistantState().sessionId).toBe("regular-1");
  });
  it("a new name of the same app keeps its thread", () => {
    setAssistantSession("regular-1");
    setAssistantBuild({ pkg: "a", name: "" });
    setAssistantSession("a-thread");
    setAssistantBuild({ pkg: "a", name: "Estimate" });
    expect(assistantState().sessionId).toBe("a-thread");
    expect(assistantState().build?.name).toBe("Estimate");
  });
});
