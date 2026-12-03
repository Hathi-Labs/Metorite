/**
 * The beats of `useAction` (`DESIGN_SYSTEM.md` §12, CRM-U17b-1).
 *
 * The suite runs in `node` with no DOM, so it drives `createActionRunner`,
 * which holds every rule. The undo half runs against the real stack
 * arithmetic of `lib/undo.ts` and its `createUndoRunner`, the gate that
 * `UndoProvider` mounts. Fake timers hold the 300 ms rule.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  type ActionHost,
  PENDING_DELAY_MS,
  PENDING_HOLD_MS,
  SAVED_MS,
  SAVED_UNDO_MS,
  UNDO_FAILED,
  createActionRunner,
} from "./useAction";
import { FAILURE_FALLBACK } from "./failureWords";
import { EMPTY_UNDO, type UndoEntry, type UndoStack, createUndoRunner, record } from "./undo";

/** A host on the real stack rules, as `UndoProvider` wires them. */
function stackHost() {
  let stack: UndoStack = EMPTY_UNDO;
  const runner = createUndoRunner({
    read: () => stack,
    write: (next) => {
      stack = next;
    },
    busy: () => {},
  });
  const host: ActionHost = {
    record: (entry) => {
      stack = record(stack, entry);
    },
    undoEntry: (entry) => runner.undoEntry(entry),
  };
  return { host, stack: () => stack, ctrlZ: () => runner.undo() };
}

/** A write that settles when the test says so. */
function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

describe("the 300 ms pending (M2)", () => {
  it("a write shows no pending before 300 ms, and pending after it", async () => {
    const { host } = stackHost();
    const runner = createActionRunner(host);
    const w = deferred<string>();
    const done = runner.run({ write: () => w.promise });
    expect(runner.get().phase).toBe("running");
    expect(runner.get().pending).toBe(false);
    await vi.advanceTimersByTimeAsync(PENDING_DELAY_MS - 1);
    expect(runner.get().pending).toBe(false);
    await vi.advanceTimersByTimeAsync(1);
    expect(runner.get().pending).toBe(true);
    w.resolve("ok");
    await vi.advanceTimersByTimeAsync(PENDING_HOLD_MS);
    expect(await done).toEqual({ status: "done", value: "ok" });
  });

  it("a fast write never turns pending", async () => {
    const runner = createActionRunner(stackHost().host);
    const seen: boolean[] = [];
    runner.subscribe(() => seen.push(runner.get().pending));
    await runner.run({ write: async () => 1 });
    await vi.advanceTimersByTimeAsync(PENDING_DELAY_MS * 2);
    expect(seen).not.toContain(true);
  });

  it("a pending that showed stays for the hold, so it never flickers", async () => {
    const runner = createActionRunner(stackHost().host);
    const w = deferred<number>();
    const done = runner.run({ write: () => w.promise });
    await vi.advanceTimersByTimeAsync(PENDING_DELAY_MS + 50);
    w.resolve(1);
    await vi.advanceTimersByTimeAsync(PENDING_HOLD_MS - 51);
    expect(runner.get().pending).toBe(true);
    await vi.advanceTimersByTimeAsync(1);
    await done;
    expect(runner.get().phase).toBe("done");
  });
});

describe("Saved", () => {
  it("a write that lands shows done, then goes idle after SAVED_MS and keeps saved for the fade", async () => {
    const runner = createActionRunner(stackHost().host);
    await runner.run({ write: async () => "x" });
    expect(runner.get()).toMatchObject({ phase: "done", saved: true, error: null, canUndo: false });
    await vi.advanceTimersByTimeAsync(SAVED_MS - 1);
    expect(runner.get().phase).toBe("done");
    await vi.advanceTimersByTimeAsync(1);
    expect(runner.get()).toMatchObject({ phase: "idle", saved: true });
  });
});

describe("Undo through the one stack (lib/undo.ts)", () => {
  it("records the entry in the stack, and the Undo runs it through the gate", async () => {
    const s = stackHost();
    const runner = createActionRunner(s.host);
    let hidden = false;
    const entry: UndoEntry = {
      label: "hid Won",
      undo: () => {
        hidden = false;
      },
      redo: () => {
        hidden = true;
      },
    };
    await runner.run({
      write: async () => {
        hidden = true;
      },
      undo: entry,
    });
    expect(s.stack().past.map((e) => e.label)).toEqual(["hid Won"]);
    expect(runner.get()).toMatchObject({ phase: "done", canUndo: true, undoLabel: "hid Won" });
    // The Undo of a reversible write stays open for the success toast time.
    await vi.advanceTimersByTimeAsync(SAVED_MS);
    expect(runner.get().canUndo).toBe(true);

    const out = await runner.undo();
    expect(out.status).toBe("done");
    expect(hidden).toBe(false);
    // The stack moved the way Ctrl+Z moves it.
    expect(s.stack().past).toEqual([]);
    expect(s.stack().future.map((e) => e.label)).toEqual(["hid Won"]);
    expect(runner.get()).toMatchObject({ phase: "idle", canUndo: false, saved: false });
  });

  it("Ctrl+Z undoes the same entry, because the write recorded it in the shared stack", async () => {
    const s = stackHost();
    const runner = createActionRunner(s.host);
    let value = "old";
    await runner.run({
      write: async () => {
        value = "new";
        return "new";
      },
      undo: (result) => ({
        label: `set ${result}`,
        undo: () => {
          value = "old";
        },
        redo: () => {
          value = "new";
        },
      }),
    });
    await s.ctrlZ();
    expect(value).toBe("old");
  });

  it("Ctrl+Z closes the Undo of the mark, so it never offers an undo that ran", async () => {
    const s = stackHost();
    const runner = createActionRunner(s.host);
    let undone = 0;
    await runner.run({ write: async () => 1, undo: { label: "x", undo: () => void (undone += 1), redo: () => {} } });
    expect(runner.get().canUndo).toBe(true);
    await s.ctrlZ();
    expect(undone).toBe(1);
    expect(runner.get()).toMatchObject({ phase: "idle", canUndo: false, saved: false });
    expect((await runner.undo()).status).toBe("skipped");
    expect(undone).toBe(1);
  });

  it("a throwing undo builder costs the Undo only, and nothing writes twice", async () => {
    const s = stackHost();
    const runner = createActionRunner(s.host);
    let writes = 0;
    const out = await runner.run({
      write: async () => {
        writes += 1;
        return 1;
      },
      undo: () => {
        throw new Error("no id");
      },
    });
    expect(out).toEqual({ status: "done", value: 1 });
    expect(runner.get()).toMatchObject({ phase: "done", saved: true, canUndo: false, error: null });
    expect((await runner.retry()).status).toBe("skipped");
    expect(writes).toBe(1);
    expect(s.stack().past).toEqual([]);
  });

  it("the Undo closes after SAVED_UNDO_MS", async () => {
    const runner = createActionRunner(stackHost().host);
    await runner.run({ write: async () => 1, undo: { label: "x", undo: () => {}, redo: () => {} } });
    await vi.advanceTimersByTimeAsync(SAVED_UNDO_MS);
    expect(runner.get()).toMatchObject({ phase: "idle", canUndo: false });
    expect((await runner.undo()).status).toBe("skipped");
  });

  it("a failed undo shows its words and Try again runs the undo again", async () => {
    const s = stackHost();
    const runner = createActionRunner(s.host);
    let tries = 0;
    await runner.run({
      write: async () => 1,
      undo: {
        label: "x",
        undo: () => {
          tries += 1;
          if (tries === 1) throw new Error("Gateway error 502");
        },
        redo: () => {},
      },
    });
    await runner.undo();
    expect(runner.get()).toMatchObject({ phase: "failed", error: UNDO_FAILED });
    await runner.retry();
    expect(tries).toBe(2);
    expect(runner.get().phase).toBe("idle");
  });
});

describe("a failure: the rollback, the words and the kept input", () => {
  it("rolls the optimistic value back, keeps the input, and never shows a raw status", async () => {
    const runner = createActionRunner(stackHost().host);
    const input = { draft: "Renamed stage" };
    let shown = "Old stage";
    const out = await runner.run({
      write: async () => {
        throw new Error("Gateway error 500");
      },
      optimistic: {
        apply: () => {
          shown = input.draft;
        },
        rollback: () => {
          shown = "Old stage";
        },
      },
    });
    expect(shown).toBe("Old stage");
    expect(input.draft).toBe("Renamed stage");
    expect(out).toEqual({ status: "failed", error: FAILURE_FALLBACK });
    expect(runner.get()).toMatchObject({ phase: "failed", error: FAILURE_FALLBACK, saved: false });
  });

  it("uses the caller's words for a failure that says nothing", async () => {
    const runner = createActionRunner(stackHost().host);
    await runner.run({
      write: async () => {
        throw {};
      },
      failure: "Could not save the stage. Try again.",
    });
    expect(runner.get().error).toBe("Could not save the stage. Try again.");
  });

  it("records no undo for a write that failed", async () => {
    const s = stackHost();
    const runner = createActionRunner(s.host);
    await runner.run({
      write: async () => {
        throw new Error("No.");
      },
      undo: { label: "x", undo: () => {}, redo: () => {} },
    });
    expect(s.stack().past).toEqual([]);
  });
});

describe("Retry", () => {
  it("runs the same write again, and a success clears the error", async () => {
    const runner = createActionRunner(stackHost().host);
    let calls = 0;
    let applied = 0;
    await runner.run({
      write: async () => {
        calls += 1;
        if (calls === 1) throw new Error("The name is taken.");
        return "ok";
      },
      optimistic: { apply: () => (applied += 1), rollback: () => {} },
    });
    expect(runner.get().error).toBe("The name is taken.");
    const out = await runner.retry();
    expect(out).toEqual({ status: "done", value: "ok" });
    expect(calls).toBe(2);
    expect(applied).toBe(2);
    expect(runner.get()).toMatchObject({ phase: "done", error: null });
  });

  it("does nothing when the last act did not fail", async () => {
    const runner = createActionRunner(stackHost().host);
    expect((await runner.retry()).status).toBe("skipped");
    await runner.run({ write: async () => 1 });
    expect((await runner.retry()).status).toBe("skipped");
  });
});

describe("one submit for each intent (M3)", () => {
  it("a second call while the write runs starts no second write", async () => {
    const runner = createActionRunner(stackHost().host);
    const w = deferred<number>();
    let calls = 0;
    const spec = {
      write: () => {
        calls += 1;
        return w.promise;
      },
    };
    const first = runner.run(spec);
    const second = await runner.run(spec);
    expect(second).toEqual({ status: "skipped" });
    expect(calls).toBe(1);
    w.resolve(7);
    expect(await first).toEqual({ status: "done", value: 7 });
    // After it lands, the next press writes again.
    const again = runner.run(spec);
    expect(calls).toBe(2);
    await again;
    expect(runner.get().phase).toBe("done");
  });

  it("a press during the pending hold is still the same submit", async () => {
    const runner = createActionRunner(stackHost().host);
    const w = deferred<number>();
    const first = runner.run({ write: () => w.promise });
    await vi.advanceTimersByTimeAsync(PENDING_DELAY_MS);
    w.resolve(1);
    await vi.advanceTimersByTimeAsync(10);
    expect((await runner.run({ write: async () => 2 })).status).toBe("skipped");
    await vi.advanceTimersByTimeAsync(PENDING_HOLD_MS);
    await first;
  });
});

describe("the hook holds no second undo stack", () => {
  const source = readFileSync(fileURLToPath(new URL("./useAction.ts", import.meta.url)), "utf-8");

  it("records through useUndo from UndoProvider", () => {
    expect(source).toMatch(/import \{ useUndo \} from "@\/components\/UndoProvider"/);
    expect(source).toContain("const { record, undoEntry } = useUndo();");
    expect(source).toContain("runner.setHost({ record, undoEntry })");
  });

  it("builds no stack of its own", () => {
    expect(source).not.toMatch(/\bEMPTY_UNDO\b|\bstepBack\b|\bcreateUndoRunner\b|\bpast:\s*\[/);
  });
});
