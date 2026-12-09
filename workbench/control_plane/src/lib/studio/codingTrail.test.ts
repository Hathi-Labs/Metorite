/**
 * STU-CHAT (task 5842): the gate of the coding trail, which rows open, the model's words between the
 * steps, and the Now line.
 *
 * Mutation: open the coding trail with the code-first fact off, or for a chat that is no build
 * thread. A case turns red.
 */
import { readFileSync } from "node:fs";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  CHECK_ERRORS,
  CHECK_RUNNING,
  FINISHED_TURN,
  NOW,
  PY_FAILED,
  READ_FILES,
  RUN_INSTALL,
  RUNNING_SEGMENTS,
  RUNNING_TURN,
  SAVE_NEW,
  SAVE_STOPPED,
  TURN_SEGMENTS,
} from "@/components/__fixtures__/trailEvents";
import { addBuildThread, bindChatScope, buildThreadPkg, subscribeBuildThreads } from "@/lib/sessions";
import {
  FLOW_HEAD_ID,
  codingSegments,
  codingStepOpens,
  codingTrailOf,
  nowLineOf,
  nowText,
} from "@/lib/studio/codingTrail";
import { registerIdeFileOpener, ideOpenerPkg, openInIde, __resetIdeOpenerForTests } from "@/lib/studio/ideFileOpener";

class MemoryStorage {
  private map = new Map<string, string>();
  getItem(k: string): string | null { return this.map.get(k) ?? null; }
  setItem(k: string, v: string): void { this.map.set(k, v); }
  removeItem(k: string): void { this.map.delete(k); }
}

describe("the gate: the code-first fact AND a build thread", () => {
  it("is on only when both hold", () => {
    expect(codingTrailOf(true, "pkg-a")).toEqual({ pkg: "pkg-a" });
    expect(codingTrailOf(false, "pkg-a")).toBeNull();
    expect(codingTrailOf(true, null)).toBeNull();
    expect(codingTrailOf(false, null)).toBeNull();
  });

  describe("a chat is a build thread when the dock linked it to an app", () => {
    beforeEach(() => {
      const storage = new MemoryStorage();
      vi.stubGlobal("window", { localStorage: storage });
      vi.stubGlobal("localStorage", storage);
      bindChatScope("m@x.test|org-1");
    });
    afterEach(() => {
      bindChatScope(null);
      vi.unstubAllGlobals();
    });

    it("names the app of a build thread, and null for any other chat", () => {
      addBuildThread("pkg-a", "t1");
      expect(buildThreadPkg("t1")).toBe("pkg-a");
      expect(buildThreadPkg("t2")).toBeNull();
      expect(buildThreadPkg(undefined)).toBeNull();
    });

    it("tells its listeners when a thread is linked, and when the namespace moves", () => {
      const heard = vi.fn();
      const stop = subscribeBuildThreads(heard);
      addBuildThread("pkg-a", "t1");
      expect(heard).toHaveBeenCalledTimes(1);
      bindChatScope("m@x.test|org-2");
      expect(heard).toHaveBeenCalledTimes(2);
      // Another org: the thread of org-1 is no build thread here.
      expect(buildThreadPkg("t1")).toBeNull();
      stop();
      addBuildThread("pkg-b", "t9");
      expect(heard).toHaveBeenCalledTimes(2);
    });

    it("reads nothing while no namespace is bound", () => {
      addBuildThread("pkg-a", "t1");
      bindChatScope(null);
      expect(buildThreadPkg("t1")).toBeNull();
    });
  });
});

describe("which rows of the coding trail open (D1, D3, D6)", () => {
  it("a diff, a check and a command open, also after they end", () => {
    for (const e of [SAVE_NEW, CHECK_ERRORS, RUN_INSTALL, PY_FAILED, CHECK_RUNNING]) {
      expect(codingStepOpens(e), e.id).toBe(true);
    }
  });

  it("a read keeps main's rule: open while it runs, closed when done", () => {
    expect(codingStepOpens(READ_FILES)).toBe(false);
    expect(codingStepOpens({ ...READ_FILES, status: "running", endedAt: undefined })).toBe(true);
  });

  it("a save that the member stopped has no diff to open", () => {
    expect(codingStepOpens(SAVE_STOPPED)).toBe(false);
  });
});

describe("the model's words sit between the steps (D2)", () => {
  it("each segment before a step goes into the trail, and the rest is the answer", () => {
    const { narration, answer } = codingSegments(TURN_SEGMENTS, FINISHED_TURN);
    expect(narration).toEqual(TURN_SEGMENTS.slice(0, 3).map((s) => s.text));
    expect(answer).toEqual(TURN_SEGMENTS.slice(3));
  });

  it("while a step runs, the words after it stay the answer until the next step starts", () => {
    const { narration, answer } = codingSegments(RUNNING_SEGMENTS, RUNNING_TURN);
    expect(narration).toEqual(RUNNING_SEGMENTS.map((s) => s.text));
    expect(answer).toEqual([]);
  });

  it("a turn with cards hands down only its head: the words stay in the answer", () => {
    const head = [{ id: FLOW_HEAD_ID, text: `${TURN_SEGMENTS[0].text}\n\n${TURN_SEGMENTS[1].text}` }];
    const { narration, answer } = codingSegments(head, FINISHED_TURN);
    expect(narration).toEqual([]);
    expect(answer).toEqual(head);
    // The id is MessageBubble's: a rename there must turn this red.
    const bubble = readFileSync(new URL("../../components/MessageBubble.tsx", import.meta.url), "utf8");
    expect(bubble).toContain(`id: "${FLOW_HEAD_ID}"`);
  });

  it("a turn with no segment cutoff keeps every segment as the answer", () => {
    const { narration, answer } = codingSegments(TURN_SEGMENTS, [{}, {}]);
    expect(narration).toEqual([]);
    expect(answer).toEqual(TURN_SEGMENTS);
  });
});

describe("the Now line (D5)", () => {
  it("names the running step and the seconds on it", () => {
    const line = nowLineOf(RUNNING_TURN, {}, NOW);
    expect(line).toEqual({ label: "Checking the screens", seconds: 4 });
    expect(nowText(line)).toBe("Checking the screens · 4 s");
  });

  it("with no step running, the phase, timed from the end of the last step", () => {
    const done = RUNNING_TURN.slice(0, 4);
    const last = Math.max(...done.map((e) => e.endedAt ?? 0));
    expect(nowLineOf(done, {}, last + 7_000)).toEqual({ label: "Thinking", seconds: 7 });
    expect(nowLineOf(done, { answerStarted: true }, last + 2_000).label).toBe("Writing the reply");
    expect(nowLineOf([], { firstLine: true }, NOW)).toEqual({ label: "Reading your message", seconds: null });
    expect(nowText({ label: "Thinking", seconds: null })).toBe("Thinking");
  });
});

describe("Open in editor reaches only the IDE of the same app (D6)", () => {
  afterEach(() => __resetIdeOpenerForTests());

  it("opens in the registered IDE, and refuses another app", () => {
    const opened: string[] = [];
    const stop = registerIdeFileOpener("pkg-a", (p) => opened.push(p));
    expect(ideOpenerPkg()).toBe("pkg-a");
    expect(openInIde("pkg-b", "x.tsx")).toBe(false);
    expect(openInIde("pkg-a", "screens/sales/index.tsx")).toBe(true);
    expect(opened).toEqual(["screens/sales/index.tsx"]);
    stop();
    expect(ideOpenerPkg()).toBeNull();
    expect(openInIde("pkg-a", "x.tsx")).toBe(false);
  });

  it("an old page that unmounts late does not remove the opener of the new one", () => {
    const stopOld = registerIdeFileOpener("pkg-a", () => {});
    registerIdeFileOpener("pkg-b", () => {});
    stopOld();
    expect(ideOpenerPkg()).toBe("pkg-b");
  });
});
