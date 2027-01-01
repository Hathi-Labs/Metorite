/**
 * One drag, one message, one Undo (WS-39 EM-7). The server half of the same
 * steps is `tests/unit/test_projects_milestone_rows_r8.py`.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";

import { type DropIo, type DropPlan, type DropRow, RACE_DETAILS, dropIntoMilestone } from "./milestoneDrop";
import { milestoneDropRefusal } from "./milestoneGroups";
import { eligibleTasks } from "./planView";
import { createVersionLedger } from "./taskUndo";

const stale = () => Object.assign(new Error("412"), { status: 412 });

function world(over: Partial<DropIo> = {}, row = { status_id: "s0", parent_task_id: null as string | null }) {
  const log: string[] = [];
  let version: string | null = null;
  let sharedVersion: string | null = null;
  let readVersion: string | null = null;
  const later = (a: string | null, b: string | null) =>
    Number((a ?? "v0").slice(1)) >= Number((b ?? "v0").slice(1)) ? a : b;
  const current = { ...row } as { status_id: string; parent_task_id: string | null };
  const io: DropIo = {
    put: async () => {
      log.push("put");
      const from = current.parent_task_id;
      current.parent_task_id = "m2";
      return { text: "1 task is in “Handover”.", from, moved: from !== "m2", version: "v-put" };
    },
    move: async (parent, ifMatch) => {
      log.push(`move ${parent} ${ifMatch}`);
      current.parent_task_id = parent;
      return { updated_at: "v-move" };
    },
    patch: async (payload, ifMatch) => {
      log.push(`patch ${JSON.stringify(payload)} ${ifMatch}`);
      current.status_id = String(payload.status_id);
      return { ...current, updated_at: "v-patch" };
    },
    read: async () => ({ ...current, updated_at: "v-read" }),
    writeStatus: async (id, status) => {
      log.push(`writeStatus ${id} ${status}`);
    },
    version: () => version,
    shared: () => sharedVersion,
    moveVersion: () => (readVersion ? later(readVersion, version) : version),
    noteRead: (v) => {
      if (v) readVersion = v;
    },
    note: (v, chained) => {
      if (v) version = v;
      if (v && chained) sharedVersion = v;
    },
    ...over,
  };
  return { io, log, current };
}

const names: Record<string, string> = { s0: "Backlog", s1: "In progress", s2: "In review" };
const titles: Record<string, string> = { m1: "Site ready", m2: "Handover", m9: "Inspection" };

function plan(over: Partial<DropPlan> = {}): DropPlan {
  return {
    task: { id: "t1", title: "Paint", status_id: "s0", parent_task_id: null },
    to: { id: "m2", title: "Handover" },
    from: null,
    fromArchived: false,
    patch: { status_id: "s1" },
    statusName: (id) => names[id] ?? null,
    titleOf: (id) => titles[id] ?? null,
    ...over,
  };
}

const outOf: Partial<DropPlan> = {
  task: { id: "t1", title: "Paint", status_id: "s0", parent_task_id: "m1" },
  to: null,
  from: { id: "m1", title: "Site ready", projectId: "p" },
};

describe("a drag into a milestone that also changes the status", () => {
  it("writes the milestone first, and says both in one message", async () => {
    const { io, log } = world({});
    const result = await dropIntoMilestone(plan(), io);
    expect(log).toEqual(["put", 'patch {"status_id":"s1"} null']);
    expect(result.message).toEqual({
      variant: "success",
      title: "1 task is in “Handover”. Status: In progress.",
    });
  });

  it("undoes the status first, then the milestone, and never the plan door", async () => {
    const { io, log, current } = world({});
    const result = await dropIntoMilestone(plan(), io);
    log.length = 0;
    await expect(result.undo?.()).resolves.toMatchObject({
      variant: "success",
      title: "Undone. “Paint” is back with no milestone.",
      done: true,
    });
    expect(log).toEqual(['patch {"status_id":"s0"} v-patch', "move null v-patch"]);
    expect(current).toEqual({ status_id: "s0", parent_task_id: null });
  });
});

describe("a drag out of a milestone that also changes the status", () => {
  it("puts both back, in the reverse order", async () => {
    const { io, log, current } = world({}, { status_id: "s0", parent_task_id: "m1" });
    const result = await dropIntoMilestone(plan(outOf), io);
    expect(log).toEqual(["move null v-read", 'patch {"status_id":"s1"} null']);
    expect(result.message.title).toBe("Took “Paint” out of “Site ready”. Status: In progress.");
    log.length = 0;
    await expect(result.undo?.()).resolves.toMatchObject({
      title: "Undone. “Paint” is back in “Site ready”.",
      done: true,
    });
    expect(log).toEqual(['patch {"status_id":"s0"} v-patch', "move m1 v-patch"]);
    expect(current).toEqual({ status_id: "s0", parent_task_id: "m1" });
  });
});

describe("what was saved, when a write fails", () => {
  it("writes nothing after a refused milestone", async () => {
    const patch = vi.fn();
    const { io } = world({
      put: async () => {
        throw new Error("You cannot change that milestone.");
      },
      patch,
    });
    const result = await dropIntoMilestone(plan(), io);
    expect(result).toMatchObject({ moved: false, undo: null });
    expect(patch).not.toHaveBeenCalled();
  });

  it("says that the milestone is saved and the status is not", async () => {
    const { io, log } = world({
      patch: async () => {
        throw new Error("The status is gone.");
      },
    });
    const result = await dropIntoMilestone(plan(), io);
    expect(result.message).toEqual({
      variant: "error",
      title: "“Paint” is now in “Handover”. The status did not change: The status is gone.",
    });
    // Only the plan wrote the task. The move door takes it back, on the version
    // that the plan left.
    log.length = 0;
    await result.undo?.();
    expect(log).toEqual(["move null v-put"]);
  });
});

describe("another person wrote on the task", () => {
  it("leaves a task that somebody moved, and says where it stays", async () => {
    const { io, log, current } = world();
    const result = await dropIntoMilestone(plan(), io);
    current.parent_task_id = "m9";
    log.length = 0;
    await expect(result.undo?.()).resolves.toEqual({
      variant: "error",
      title:
        "“Paint” changed after your move, so nothing was undone. "
        + "It stays where it is now, with status In progress.",
      done: false,
    });
    expect(log).toEqual([]);
  });

  it("moves nothing when the server refuses the status write", async () => {
    let calls = 0;
    const { io, log } = world({
      patch: async () => {
        calls += 1;
        if (calls > 1) throw stale();
        return { status_id: "s1", updated_at: "v-patch" };
      },
    });
    const result = await dropIntoMilestone(plan(), io);
    log.length = 0;
    await expect(result.undo?.()).resolves.toMatchObject({ done: false });
    expect(log.filter((line) => line.startsWith("move"))).toEqual([]);
  });

  it("says what is back when only the milestone is refused", async () => {
    const { io } = world({
      move: async () => {
        throw stale();
      },
    });
    const result = await dropIntoMilestone(plan(), io);
    await expect(result.undo?.()).resolves.toMatchObject({
      title: "The status is back. “Paint” changed after your move, so it stays in “Handover”.",
      done: false,
    });
  });
});

describe("a drop with no other field", () => {
  it("undoes through the move door, on the version that the plan left", async () => {
    const { io, log } = world();
    const result = await dropIntoMilestone(plan({ patch: null }), io);
    log.length = 0;
    await result.undo?.();
    expect(log).toEqual(["move null v-put"]);
  });

  it("offers no Undo from an archived milestone", async () => {
    const { io } = world();
    const result = await dropIntoMilestone(plan({ fromArchived: true }), io);
    expect(result.undo).toBeNull();
    expect(result.message.title).toContain("The old milestone is archived, so there is no Undo.");
  });

  it("gives back a milestone of another project through the move door", async () => {
    const { io, log } = world({}, { status_id: "s0", parent_task_id: "far" });
    const result = await dropIntoMilestone(
      plan({
        ...outOf,
        patch: null,
        task: { id: "t1", title: "Paint", status_id: "s0", parent_task_id: "far" },
        from: { id: "far", title: "Far", projectId: null },
      }),
      io,
    );
    log.length = 0;
    await expect(result.undo?.()).resolves.toMatchObject({ done: true });
    expect(log).toEqual(["move far v-move"]);
  });
});

describe("a task of an archived milestone", () => {
  const task = {
    id: "t1",
    title: "Paint",
    project_id: "p",
    parent_task_id: "old",
    milestone: { archived: true, direct: true },
  } as never;

  it("goes into a live milestone, by the dialog and by the drag", () => {
    const live = new Set(["m1"]);
    expect(eligibleTasks([task], live).ids).toEqual(["t1"]);
    expect(milestoneDropRefusal(task, "m1", live)).toBeNull();
  });
});

// The row on screen says M1 and Backlog. A teammate has moved the task to M9
// and to In review since. Undo puts back what OUR write replaced.
const oldRow: DropPlan["task"] = {
  id: "t1",
  title: "Paint",
  status_id: "s0",
  parent_task_id: "m1",
};
const teammate = { status_id: "s2", parent_task_id: "m9" };

describe("the row on screen is old", () => {
  it("puts the task back where the server had it, into a milestone", async () => {
    const { io, current } = world({}, { ...teammate });
    const result = await dropIntoMilestone(
      plan({ task: oldRow, from: { id: "m1", title: "Site ready", projectId: "p" } }), io,
    );
    await expect(result.undo?.()).resolves.toMatchObject({
      title: "Undone. “Paint” is back in “Inspection”.",
      done: true,
    });
    expect(current).toEqual(teammate);
  });

  it("takes the old milestone from the plan door, which saw it last", async () => {
    const { io, current, log } = world({
      // The teammate writes between our read and our plan.
      put: async () => ({ text: "Put.", from: "m9", moved: true, version: "v-put" }),
    }, { status_id: "s0", parent_task_id: "m1" });
    const result = await dropIntoMilestone(plan({ task: oldRow }), io);
    current.parent_task_id = "m2";
    log.length = 0;
    await result.undo?.();
    expect(log).toContain("move m9 v-patch");
  });

  it("puts both back, out of a milestone, and sends the version it read", async () => {
    const { io, current, log } = world({}, { ...teammate });
    const result = await dropIntoMilestone(plan({ ...outOf, task: oldRow }), io);
    expect(log[0]).toBe("move null v-read");
    await expect(result.undo?.()).resolves.toMatchObject({
      title: "Undone. “Paint” is back in “Inspection”.",
      done: true,
    });
    expect(current).toEqual(teammate);
  });

  it("writes nothing when the task cannot be read", async () => {
    const put = vi.fn();
    const { io } = world({
      put,
      read: async () => {
        throw new Error("Failed to fetch");
      },
    });
    const result = await dropIntoMilestone(plan(), io);
    expect(result).toMatchObject({ moved: false, undo: null });
    expect(result.message.title).toBe("The connection dropped. Try again.");
    expect(put).not.toHaveBeenCalled();
  });

  // Task 7427: it said only "Failed to fetch".
  const proxy = (status: number, text: string) => Object.assign(new Error(text), { status });
  const lostAnswers = [
    new TypeError("Failed to fetch"),
    proxy(502, "Projects gateway unreachable: TimeoutError: The operation was aborted due to timeout"),
    proxy(504, "Metorite is busy or updating. Wait a moment and try again."),
  ];
  it.each(lostAnswers)("says that the move can be in when its answer is lost (%s)", async (err) => {
    const { io } = world({ put: async () => { throw err; } });
    const result = await dropIntoMilestone(plan(), io);
    expect(result).toMatchObject({ moved: false, undo: null });
    expect(result.message.title).toBe(
      "The answer did not arrive, so “Paint” can be in “Handover” already. Look at the board, and then try again.",
    );
  });

  it("keeps the words of a refusal, a long one too", async () => {
    const words = `The step (500) is closed. ${"It has a long reason. ".repeat(20)}`.trim();
    const { io } = world({ put: async () => { throw proxy(422, words); } });
    expect((await dropIntoMilestone(plan(), io)).message.title).toBe(words);
  });

  it("says that the status can be changed when the second answer is lost", async () => {
    const { io } = world({ patch: async () => { throw lostAnswers[0]; } });
    expect((await dropIntoMilestone(plan(), io)).message.title).toBe(
      "“Paint” is now in “Handover”. The answer did not arrive, so the status can be changed already.",
    );
  });
});

describe("Redo", () => {
  async function undone(over: Partial<DropIo> = {}) {
    let version = "u1";
    const made = world(over);
    made.io.read = async () => ({ ...made.current, updated_at: version });
    const result = await dropIntoMilestone(plan({ patch: null }), made.io);
    const answer = await result.undo!();
    made.log.length = 0;
    return { ...made, answer, write: (v: string) => (version = v) };
  }

  it("does the drop again when nobody wrote since", async () => {
    const { answer, log } = await undone();
    await expect(answer.redo!()).resolves.toMatchObject({ moved: true });
    expect(log).toEqual(["put"]);
  });

  it("refuses when somebody moved the task", async () => {
    const { answer, log, current } = await undone();
    current.parent_task_id = "m9";
    await expect(answer.redo!()).resolves.toMatchObject({
      moved: false,
      message: {
        title: "“Paint” changed after the Undo, so it was not done again.",
      },
    });
    expect(log).toEqual([]);
  });

  it("refuses when somebody wrote on the task", async () => {
    const { answer, log, write } = await undone();
    write("u2");
    await expect(answer.redo!()).resolves.toMatchObject({ moved: false });
    expect(log).toEqual([]);
  });
});

describe("a network fault does not use up the Undo", () => {
  const offline = () => new Error("Failed to fetch");
  const failOnce = <A extends unknown[], R>(real: (...a: A) => Promise<R>) => {
    let failed = false;
    return async (...a: A): Promise<R> => {
      if (!failed) {
        failed = true;
        throw offline();
      }
      return real(...a);
    };
  };

  async function dropped() {
    const made = world();
    const result = await dropIntoMilestone(plan(), made.io);
    made.log.length = 0;
    return { ...made, result };
  }

  const said = {
    read: "Nothing was undone. The connection dropped. Try again.",
    patch: "The answer did not arrive, so the status can be back already. Try Undo again.",
    move: "The status is back. The answer did not arrive, so “Paint” can be back already. Try Undo again.",
  };
  for (const step of ["read", "patch", "move"] as const) {
    it(`throws when the ${step} fails, and goes through on the next try`, async () => {
      const { io, log, current, result } = await dropped();
      io[step] = failOnce(io[step] as never) as never;
      await expect(result.undo?.()).rejects.toThrow(new Error(said[step]));
      await expect(result.undo?.()).resolves.toMatchObject({ done: true });
      expect(current).toEqual({ status_id: "s0", parent_task_id: null });
      // The status is written back once, also after a fault of the move.
      expect(log.filter((line) => line.startsWith("patch"))).toHaveLength(1);
    });
  }

  async function withSubtask(fault: Error) {
    const made = world({
      patch: async () => ({
        status_id: "s1",
        updated_at: "v-patch",
        subtask_changes: [{ task_id: "c1", from_status_id: "s0", to_status_id: "s1" }],
      }),
    });
    let failed = false;
    const written: string[] = [];
    made.io.read = async (id) => (
      id === "c1"
        ? { status_id: written.includes("c1") ? "s0" : "s1", updated_at: "c" }
        : { ...made.current, status_id: written.includes("t1") ? "s0" : made.current.status_id }
    );
    const result = await dropIntoMilestone(plan({ includeSubtasks: true }), made.io);
    made.current.status_id = "s1";
    made.io.writeStatus = async (id) => {
      if (id === "c1" && !failed) {
        failed = true;
        throw fault;
      }
      written.push(id);
    };
    made.log.length = 0;
    return { ...made, result, written };
  }

  it("keeps the step when a subtask fails, and the next try finishes it", async () => {
    const { result, written, log } = await withSubtask(offline());
    await expect(result.undo?.()).rejects.toThrow("so a part of the status change can be back");
    expect(log.filter((line) => line.startsWith("move"))).toEqual([]);
    await expect(result.undo?.()).resolves.toMatchObject({ done: true });
    expect(written).toEqual(["t1", "c1"]);
    expect(log).toContain("move null v-patch");
  });

  it("finishes when the server refuses a subtask, and says so", async () => {
    const { result } = await withSubtask(Object.assign(new Error("Not yours."), { status: 403 }));
    await expect(result.undo?.()).resolves.toMatchObject({ done: true, variant: "error" });
  });

  it("names no text of the browser when a subtask cannot be read", async () => {
    const made = world();
    const result = await dropIntoMilestone(plan({ includeSubtasks: false }), made.io);
    const read = made.io.read;
    let calls = 0;
    // The first read is the one of the Undo itself. The cascade reads next.
    made.io.read = async (id) => {
      calls += 1;
      if (calls > 1) throw offline();
      return read(id);
    };
    await expect(result.undo?.()).rejects.toThrow(
      new Error("Not all of the status change was undone. The connection dropped. Try again."),
    );
  });

  it("keeps a Redo that a busy server stopped, and ends one that it refused", async () => {
    const fault = (status: number) => Object.assign(new Error("Not now."), { status });
    const { io, result } = await dropped();
    const answer = await result.undo?.();
    const put = io.put;
    io.put = async () => { throw fault(503); };
    await expect(answer?.redo?.()).rejects.toThrow("Not now.");
    io.put = async () => { throw offline(); };
    await expect(answer?.redo?.()).rejects.toThrow("The answer did not arrive");
    io.put = put;
    await expect(answer?.redo?.()).resolves.toMatchObject({ moved: true });

    const other = await dropped();
    const second = await other.result.undo?.();
    other.io.put = async () => { throw fault(403); };
    await expect(second?.redo?.()).resolves.toMatchObject({ moved: false, undo: null });
  });

  it.each([
    [null, "success", "“Paint” is in “Handover” already. This step has no more Undo."],
    [
      { status_id: "s1" }, "error",
      "“Paint” is in “Handover” already, but the status was not done again. This step has no more Undo.",
    ],
  ] as const)("says that a Redo is in when its first answer was lost (patch %j)", async (patch, variant, title) => {
    const { io } = world();
    const result = await dropIntoMilestone(plan({ patch }), io);
    const answer = await result.undo?.();
    const put = io.put;
    io.put = async () => { await put(); throw offline(); };
    await expect(answer?.redo?.()).rejects.toThrow("The answer did not arrive");
    await expect(answer?.redo?.()).resolves.toEqual({
      moved: true, message: { variant, title }, undo: null,
    });
  });

  it("names no text of the browser when a Redo cannot read the task", async () => {
    const { io, result } = await dropped();
    const answer = await result.undo?.();
    io.read = async () => { throw offline(); };
    await expect(answer?.redo?.()).rejects.toThrow(
      new Error("Nothing was done again. The connection dropped. Try again."),
    );
  });

  it("throws when a status with subtasks cannot be written back", async () => {
    const { io, result } = await (async () => {
      const made = world();
      const dropped2 = await dropIntoMilestone(plan({ includeSubtasks: false }), made.io);
      return { io: made.io, result: dropped2 };
    })();
    io.writeStatus = async () => {
      throw offline();
    };
    await expect(result.undo?.()).rejects.toThrow("The answer did not arrive");
  });
});

// A server with versions: If-Match is checked, and each write moves it. *lose*
// names a write that the server takes and whose answer gets lost.
function server(row: { status_id: string; parent_task_id: string | null }) {
  let v = 0;
  let lose = "";
  const made = world({}, row);
  const { current, io, log } = made;
  const answer = (name: string) => {
    if (lose !== name) return;
    lose = "";
    throw new Error("Failed to fetch");
  };
  const check = (ifMatch: string | null) => {
    if (ifMatch !== null && ifMatch !== `v${v}`) throw stale();
  };
  io.read = async () => ({ ...current, updated_at: `v${v}` });
  io.put = async () => {
    const from = current.parent_task_id;
    current.parent_task_id = "m2";
    v += 1;
    return { text: "Put.", from, moved: from !== "m2", version: `v${v}` };
  };
  io.patch = async (payload, ifMatch) => {
    check(ifMatch);
    log.push(`patch ${String(payload.status_id)}`);
    current.status_id = String(payload.status_id);
    v += 1;
    answer("patch");
    return { ...current, updated_at: `v${v}` };
  };
  io.move = async (parent, ifMatch) => {
    check(ifMatch);
    log.push(`move ${parent}`);
    current.parent_task_id = parent;
    v += 1;
    answer("move");
    return { updated_at: `v${v}` };
  };
  io.writeStatus = async (_id, status, ifMatch) => {
    await io.patch({ status_id: status }, ifMatch);
  };
  return {
    ...made,
    lose: (name: string) => (lose = name),
    teammate: (over: Partial<typeof current>) => {
      Object.assign(current, over);
      v += 1;
    },
  };
}

const start = { status_id: "s0", parent_task_id: null };

describe("a lost answer is not another person", () => {
  async function dropped(over: Partial<DropPlan> = {}) {
    const made = server({ ...start });
    const result = await dropIntoMilestone(plan(over), made.io);
    made.log.length = 0;
    return { ...made, result };
  }

  for (const includeSubtasks of [undefined, false]) {
    it(`finishes after a lost status answer (subtasks ${String(includeSubtasks)})`, async () => {
      const made = await dropped({ includeSubtasks });
      made.lose("patch");
      await expect(made.result.undo?.()).rejects.toThrow("The answer did not arrive");
      await expect(made.result.undo?.()).resolves.toMatchObject({ done: true });
      expect(made.current).toEqual(start);
      expect(made.log).toEqual(["patch s0", "move null"]);
    });
  }

  it("says that it is undone after a lost move answer", async () => {
    const made = await dropped();
    made.lose("move");
    await expect(made.result.undo?.()).rejects.toThrow("The answer did not arrive");
    await expect(made.result.undo?.()).resolves.toMatchObject({
      title: "Undone. “Paint” is back with no milestone.",
      done: true,
    });
    expect(made.log).toEqual(["patch s0", "move null"]);
  });

  it("still stops at a real change after a write that was never taken", async () => {
    const made = await dropped();
    const patch = made.io.patch;
    made.io.patch = async () => {
      made.io.patch = patch;
      throw new Error("Failed to fetch");
    };
    await expect(made.result.undo?.()).rejects.toThrow("The answer did not arrive");
    made.teammate({});
    await expect(made.result.undo?.()).resolves.toMatchObject({ done: false });
    expect(made.current).toEqual({ status_id: "s1", parent_task_id: "m2" });
  });
});

describe("a refusal of the server ends the step", () => {
  const refusal = (status: number) => async () => {
    throw Object.assign(new Error("The project is archived."), { status });
  };

  for (const step of ["read", "patch", "move"] as const) {
    for (const status of [404, 409]) {
      it(`a ${status} of the ${step} does not throw, and says what stayed`, async () => {
        const made = world();
        const result = await dropIntoMilestone(plan(), made.io);
        made.io[step] = refusal(status);
        const answer = await result.undo!();
        expect(answer.done).toBe(false);
        expect(answer.title).toContain("The project is archived.");
      });
    }
  }

  it("ends a plain move Undo and the subtask Undo too", async () => {
    const one = world();
    const plain = await dropIntoMilestone(plan({ patch: null }), one.io);
    one.io.move = refusal(409);
    await expect(plain.undo?.()).resolves.toMatchObject({
      done: false,
      title: "Nothing was undone. “Paint” stays in “Handover”. The project is archived.",
    });

    const two = world();
    const cascade = await dropIntoMilestone(plan({ includeSubtasks: false }), two.io);
    two.io.writeStatus = refusal(404);
    await expect(cascade.undo?.()).resolves.toMatchObject({ done: false });
  });

  it("keeps the step at a 429", async () => {
    const made = world();
    const result = await dropIntoMilestone(plan(), made.io);
    made.io.patch = refusal(429);
    await expect(result.undo?.()).rejects.toThrow("The project is archived.");
  });
});

// Each single-card drag undoes through one path, so two steps chain: our own
// writes never read as another person.
describe("two drags of one card, then Undo, Redo and Undo again", () => {
  type Step = { to: string | null; status?: string };
  const cases: [string, string | null, Step, Step][] = [
    ["M1 to M2 to M9", "m1", { to: "m2" }, { to: "m9" }],
    ["into, then out", null, { to: "m2" }, { to: null }],
    ["out, then in", "m1", { to: null }, { to: "m2" }],
    ["a status, then none", null, { to: "m2", status: "s1" }, { to: "m9" }],
    ["none, then a status", null, { to: "m2" }, { to: "m9", status: "s1" }],
    ["out with a status, then in", "m1", { to: null, status: "s1" }, { to: "m2" }],
  ];

  async function chain(first: string | null, steps: Step[], between = () => {}) {
    const made = server({ status_id: "s0", parent_task_id: first });
    const states = [{ ...made.current }];
    const results = [];
    for (const step of steps) {
      // The plan door of the fake puts the task in the milestone of this step.
      const from = made.current.parent_task_id;
      let version = "";
      const io: DropIo = {
        ...made.io,
        put: async () => {
          const before = made.current.parent_task_id;
          await made.io.move(step.to, null);
          version = (await made.io.read("t1")).updated_at!;
          return { text: "Put.", from: before, moved: before !== step.to, version };
        },
      };
      results.push(await dropIntoMilestone(plan({
        task: { id: "t1", title: "Paint", status_id: made.current.status_id, parent_task_id: from },
        to: step.to ? { id: step.to, title: titles[step.to] } : null,
        patch: step.status ? { status_id: step.status } : null,
      }), io));
      states.push({ ...made.current });
      between();
    }
    return { made, states, results };
  }

  for (const [name, first, one, two] of cases) {
    it(name, async () => {
      const { made, states, results } = await chain(first, [one, two]);
      const [a, b] = results;
      const undoB = await b.undo!();
      expect(undoB.done, undoB.title).toBe(true);
      expect(made.current).toEqual(states[1]);
      const undoA = await a.undo!();
      expect(undoA.done, undoA.title).toBe(true);
      expect(made.current).toEqual(states[0]);

      const redoA = await undoA.redo!();
      expect(redoA.moved, redoA.message.title).toBe(true);
      const redoB = await undoB.redo!();
      expect(redoB.moved, redoB.message.title).toBe(true);
      expect(made.current).toEqual(states[2]);

      const againB = await redoB.undo!();
      expect(againB.done, againB.title).toBe(true);
      const againA = await redoA.undo!();
      expect(againA.done, againA.title).toBe(true);
      expect(made.current).toEqual(states[0]);
    });
  }

  it("stops when another person writes between the two Undo steps", async () => {
    const { made, results } = await chain("m1", [{ to: "m2" }, { to: "m9" }]);
    await results[1].undo!();
    made.teammate({});
    await expect(results[0].undo!()).resolves.toMatchObject({ done: false });
    expect(made.current.parent_task_id).toBe("m2");
  });
});

describe("a version that was only read", () => {
  it("serves the next move, and never enters the shared ledger", async () => {
    const made = server({ ...start });
    const result = await dropIntoMilestone(plan(), made.io);
    made.lose("patch");
    await expect(result.undo?.()).rejects.toThrow();
    // A teammate renames the task before the second try.
    made.teammate({});
    const theirs = (await made.io.read("t1")).updated_at;
    await expect(result.undo?.()).resolves.toMatchObject({ done: true });
    const held = made.io.version();
    expect(held).not.toBe(theirs);
    expect(held).not.toBe((await made.io.read("t1")).updated_at);
  });
});

describe("the two race texts of the server", () => {
  const source = (file: string) => readFileSync(
    join(__dirname, "../../../../../../apps/services/gateway/gateway/routes/projects", file),
    "utf8",
  );
  const pinned = (file: string, name: string) =>
    new RegExp(`^${name} = \\(\\s*"([^"]+)"\\s*\\)`, "m").exec(source(file))?.[1];

  it("are the strings that the server sends", () => {
    expect(RACE_DETAILS).toEqual([
      pinned("core.py", "TASK_RACE_DETAIL"),
      pinned("tree.py", "TREE_RACE_DETAIL"),
    ]);
  });

  for (const detail of RACE_DETAILS) {
    it(`keeps the step at: ${detail}`, async () => {
      const made = world();
      const result = await dropIntoMilestone(plan(), made.io);
      const patch = made.io.patch;
      made.io.patch = async () => {
        made.io.patch = patch;
        throw Object.assign(new Error(detail), { status: 409 });
      };
      await expect(result.undo?.()).rejects.toThrow("Nothing was undone.");
      await expect(result.undo?.()).resolves.toMatchObject({ done: true });
    });
  }
});

describe("the message after a lost answer", () => {
  for (const [name, patch, lost, words] of [
    ["status", { status_id: "s1" }, "patch", "so the status can be back already. Try Undo again."],
    ["move", null, "move", "so “Paint” can be back already. Try Undo again."],
  ] as const) {
    it(`never says that nothing was undone (${name})`, async () => {
      const made = server({ ...start });
      const result = await dropIntoMilestone(plan({ patch }), made.io);
      made.lose(lost);
      const said = await result.undo!().then(() => "", (err: Error) => err.message);
      expect(said).toContain(`The answer did not arrive, ${words}`);
      expect(said).not.toContain("Nothing was undone");
    });
  }
});

// P2 of the last review. A rename of this member (A to B) is a step with the
// shared ledger. A teammate renames to C. Then the member drags the card. The
// older step must still get its 412, and not write A over C.
describe("a teammate who wrote before the drag stays safe from an older step", () => {
  type Row = { title: string; status_id: string; parent_task_id: string | null };

  function realWorld(start: Partial<Row>) {
    const row: Row = { title: "B", status_id: "s0", parent_task_id: null, ...start };
    let v = 1;
    // The server's rule: a token older than the last field change is a 412.
    let fieldsAt = 1;
    const stamp = () => `2026-12-31T00:00:0${v}+00:00`;
    const at = (token: string) => Number(token.slice(18, 19));
    const check = (ifMatch: string | null) => {
      if (ifMatch !== null && at(ifMatch) < fieldsAt) throw stale();
    };
    const wrote = () => {
      v += 1;
      fieldsAt = v;
      return stamp();
    };
    const shared = createVersionLedger();
    const drag = createVersionLedger();
    shared.note("t1", stamp());
    const newest = () => {
      const all = createVersionLedger();
      all.note("t1", shared.get("t1"));
      all.note("t1", drag.get("t1"));
      return all.get("t1");
    };
    const read = createVersionLedger();
    const io: DropIo = {
      put: async () => {
        const from = row.parent_task_id;
        row.parent_task_id = "m2";
        return { text: "Put.", from, moved: true, version: wrote() };
      },
      move: async (parent, ifMatch) => {
        check(ifMatch);
        row.parent_task_id = parent;
        return { updated_at: wrote() };
      },
      patch: async (payload, ifMatch) => {
        check(ifMatch);
        Object.assign(row, payload);
        return { ...row, updated_at: wrote() };
      },
      read: async () => ({ ...row, updated_at: stamp() }),
      writeStatus: async (_id, status, ifMatch) => io.patch({ status_id: status }, ifMatch),
      shared: () => shared.get("t1"),
      version: newest,
      note: (version, chained) => {
        drag.note("t1", version);
        if (chained) shared.note("t1", version);
      },
      moveVersion: () => {
        read.note("t1", newest());
        return read.get("t1");
      },
      noteRead: (version) => read.note("t1", version),
    };
    return {
      io,
      row,
      /** The older step: it puts the title back to A, on the shared version. */
      olderUndo: async () => {
        await io.patch({ title: "A" }, shared.get("t1"));
      },
      teammate: () => {
        row.title = "C";
        wrote();
      },
    };
  }

  const drops: [string, Partial<Row>, Partial<DropPlan>][] = [
    ["a drag into a milestone", {}, { patch: null }],
    ["a drag with a status", {}, {}],
    ["a drag with a status and its subtasks", {}, { includeSubtasks: false }],
    ["a drag out", { parent_task_id: "m1" }, { ...outOf, patch: null }],
    ["a drag out with a status", { parent_task_id: "m1" }, { ...outOf, patch: { status_id: "s1" } }],
  ];

  for (const [name, start, over] of drops) {
    it(`${name}: the older step gets its 412, and the drag still undoes`, async () => {
      const made = realWorld(start);
      made.teammate();
      const result = await dropIntoMilestone(plan(over), made.io);
      const answer = await result.undo!();
      expect(answer.done, answer.title).toBe(true);
      expect(made.row.parent_task_id).toBe(start.parent_task_id ?? null);
      expect(made.row.status_id).toBe("s0");
      await expect(made.olderUndo()).rejects.toMatchObject({ status: 412 });
      expect(made.row.title).toBe("C");
    });

    it(`${name}: with no other person, the older step goes through`, async () => {
      const made = realWorld(start);
      const result = await dropIntoMilestone(plan(over), made.io);
      await result.undo!();
      await made.olderUndo();
      expect(made.row.title).toBe("A");
    });
  }

  it("a teammate between the drag and its Undo stops the older step too", async () => {
    const made = realWorld({});
    const result = await dropIntoMilestone(plan({ includeSubtasks: false }), made.io);
    made.teammate();
    await result.undo!();
    await expect(made.olderUndo()).rejects.toMatchObject({ status: 412 });
    expect(made.row.title).toBe("C");
  });
});

describe("the old milestone after the drag", () => {
  const moved = async (old: () => Promise<{ status_id: string; archived_at?: string }>) => {
    const made = world({}, { status_id: "s0", parent_task_id: "m1" });
    const read = made.io.read;
    made.io.read = async (id) => (id === "m1" ? old() : read(id));
    const result = await dropIntoMilestone(plan(outOf), made.io);
    made.log.length = 0;
    return { ...made, result };
  };

  it("gives nothing back to a milestone that somebody archived", async () => {
    const { result, log } = await moved(async () => ({ status_id: "s0", archived_at: "2026-12-31" }));
    await expect(result.undo!()).resolves.toEqual({
      variant: "error",
      title:
        "The status is back. The old milestone is archived, so there is no Undo. "
        + "“Paint” stays with no milestone.",
      done: false,
    });
    expect(log.filter((line) => line.startsWith("move"))).toEqual([]);
  });

  it("keeps the step when the old milestone cannot be read", async () => {
    let fail = true;
    const { result, log } = await moved(async () => {
      if (fail) throw Object.assign(new Error("Busy."), { status: 503 });
      return { status_id: "s0" };
    });
    await expect(result.undo!()).rejects.toThrow("Try Undo again.");
    expect(log.filter((line) => line.startsWith("move"))).toEqual([]);
    fail = false;
    await expect(result.undo!()).resolves.toMatchObject({ done: true });
    expect(log).toContain("move m1 v-patch");
  });
});

// Each Undo and Redo step of a drag ends, or can succeed later. None writes a
// field whose current value is not ours.
describe("no step stays for ever, and none writes over another person", () => {
  const fail = (status?: number) => Object.assign(new Error("Refused."), { status });
  const START = { status_id: "s0", parent_task_id: "m1" as string | null, title: "Paint" };
  type Row = typeof START;

  /** Drag from M1 to M2, then what happens, then the step. */
  async function dragged(withStatus: boolean) {
    const made = server({ ...START });
    const row = made.current as Row;
    let oldMilestone: () => Promise<DropRow> = async () => ({ status_id: "s0" });
    let taskFault: { status?: number; times: number } | null = null;
    const read = made.io.read;
    made.io.read = async (id) => {
      if (id === "m1") return oldMilestone();
      if (taskFault && taskFault.times > 0) {
        taskFault.times -= 1;
        throw fail(taskFault.status);
      }
      return read(id);
    };
    const result = await dropIntoMilestone(
      plan({ ...(withStatus ? {} : { patch: null }), from: { id: "m1", title: "Site ready", projectId: "p" },
        task: { id: "t1", title: "Paint", status_id: "s0", parent_task_id: "m1" } }),
      made.io,
    );
    made.log.length = 0;
    return {
      ...made,
      row,
      result,
      old: (next: () => Promise<DropRow>) => (oldMilestone = next),
      task: (status: number | undefined, times: number) => (taskFault = { status, times }),
    };
  }
  type Made = Awaited<ReturnType<typeof dragged>>;

  const events: [string, (made: Made) => void][] = [
    ["the old milestone is deleted", (m) => m.old(async () => { throw fail(404); })],
    ["the old milestone is hidden", (m) => m.old(async () => { throw fail(403); })],
    ["the old milestone is archived", (m) => m.old(async () => ({ status_id: "s0", archived_at: "x" }))],
    ["a teammate sets the status", (m) => m.teammate({ status_id: "s2" })],
    ["a teammate renames", (m) => m.teammate({ title: "Theirs" } as never)],
    ["a 503 on the old milestone", (m) => {
      let times = 1;
      m.old(async () => {
        if (times-- > 0) throw fail(503);
        return { status_id: "s0" };
      });
    }],
    ["a 503 on the task", (m) => m.task(503, 1)],
    ["a lost answer of the move", (m) => m.lose("move")],
    ["a lost answer of the status", (m) => m.lose("patch")],
    ["the task is deleted", (m) => m.task(404, 99)],
  ];

  for (const withStatus of [false, true]) {
    for (const [name, happens] of events) {
      it(`${name} (${withStatus ? "with" : "no"} status): Undo and Redo end`, async () => {
        const made = await dragged(withStatus);
        happens(made);
        const theirs = { status: made.row.status_id, title: made.row.title };
        let answer;
        for (let tries = 0; !answer && tries < 3; tries += 1) {
          answer = await made.result.undo!().catch(() => undefined);
        }
        expect(answer, "the step never ended").toBeDefined();
        // What a teammate wrote stays.
        if (name.startsWith("a teammate")) expect(made.row.title).toBe(theirs.title);
        if (name === "a teammate sets the status") expect(made.row.status_id).toBe("s2");
        if (!answer!.done) return;
        expect(made.row.parent_task_id).toBe("m1");
        let again;
        for (let tries = 0; !again && tries < 3; tries += 1) {
          again = await answer!.redo!().catch(() => undefined);
        }
        expect(again, "the Redo never ended").toBeDefined();
        if (name === "a teammate sets the status") expect(made.row.status_id).toBe("s2");
      });
    }
  }

  for (const status of [503, 404]) {
    it(`a ${status} of the read ${status === 503 ? "keeps" : "ends"} the Redo`, async () => {
      const made = await dragged(false);
      const answer = await made.result.undo!();
      made.task(status, 1);
      made.log.length = 0;
      if (status === 503) await expect(answer.redo!()).rejects.toThrow("Refused.");
      else await expect(answer.redo!()).resolves.toMatchObject({ moved: false, undo: null });
      expect(made.log).toEqual([]);
    });
  }
});

describe("an old milestone that is gone ends the step", () => {
  for (const status of [404, 403]) {
    it(`a ${status} ends it, without its name, and the older step runs`, async () => {
      const made = server({ status_id: "s0", parent_task_id: null });
      const read = made.io.read;
      made.io.read = async (id) => {
        if (id === "m2") throw Object.assign(new Error("Not found."), { status });
        return read(id);
      };
      const older = await dropIntoMilestone(plan({ patch: null }), made.io);
      const top = await dropIntoMilestone(plan({
        patch: null,
        to: { id: "m9", title: "Inspection" },
        from: { id: "m2", title: "Handover", projectId: "p" },
        task: { id: "t1", title: "Paint", status_id: "s0", parent_task_id: "m2" },
      }), { ...made.io, put: async () => {
        await made.io.move("m9", null);
        return { text: "Put.", from: "m2", moved: true, version: (await read("t1")).updated_at! };
      } });
      const answer = await top.undo!();
      expect(answer).toEqual({
        variant: "error",
        title:
          "Nothing was undone. The old milestone is gone or closed to you, so “Paint” stays in “Inspection”.",
        done: false,
      });
      await expect(older.undo!()).resolves.toMatchObject({ done: false });
    });
  }
});

describe("an older drag does not write over a teammate", () => {
  it("leaves the status that a teammate set between two drags", async () => {
    const made = server({ status_id: "s0", parent_task_id: null });
    const older = await dropIntoMilestone(plan(), made.io);
    made.teammate({ status_id: "s2" });
    const top = await dropIntoMilestone(plan({
      patch: null,
      to: { id: "m9", title: "Inspection" },
      task: { id: "t1", title: "Paint", status_id: "s2", parent_task_id: "m2" },
    }), { ...made.io, put: async () => {
      await made.io.move("m9", null);
      return { text: "Put.", from: "m2", moved: true, version: (await made.io.read("t1")).updated_at! };
    } });
    await expect(top.undo!()).resolves.toMatchObject({ done: true });
    await expect(older.undo!()).resolves.toMatchObject({
      done: false,
      title:
        "“Paint” changed after your move, so nothing was undone. "
        + "It stays in “Handover”, with status In review.",
    });
    expect(made.current).toEqual({ status_id: "s2", parent_task_id: "m2" });
  });

  const shapes: [string, unknown, unknown, boolean][] = [
    ["a date in two shapes", "2026-01-05T00:00:00+00:00", "2026-01-05T00:00:00Z", true],
    ["a list in two orders", ["a", "b"], ["b", "a"], true],
    ["another date", "2026-01-05T00:00:00Z", "2026-01-06T00:00:00Z", false],
    ["another list", ["a"], ["a", "b"], false],
  ];
  for (const [name, answered, read, same] of shapes) {
    it(`compares ${name}`, async () => {
      let row: Record<string, unknown> = { status_id: "s0", parent_task_id: null, field: null };
      const { io } = world({
        read: async () => ({ ...row, updated_at: "v-read" }) as never,
        patch: async (payload) => {
          const value = "field" in payload && payload.field !== null ? answered : payload.field;
          row = { ...row, field: value };
          return { ...row, updated_at: "v-patch" } as never;
        },
      });
      const result = await dropIntoMilestone(plan({ patch: { field: "sent" } }), io);
      row = { ...row, parent_task_id: "m2", field: read };
      await expect(result.undo!()).resolves.toMatchObject({ done: same });
    });
  }
});
