/**
 * One drag, one message, one Undo (WS-39 EM-7). The server half of the same
 * steps is `tests/unit/test_projects_milestone_rows_r8.py`.
 */
import { describe, expect, it, vi } from "vitest";

import { type DropIo, type DropPlan, dropIntoMilestone } from "./milestoneDrop";
import { milestoneDropRefusal } from "./milestoneGroups";
import { eligibleTasks } from "./planView";

const stale = () => Object.assign(new Error("412"), { status: 412 });

function world(over: Partial<DropIo> = {}, row = { status_id: "s0", parent_task_id: null as string | null }) {
  const log: string[] = [];
  let version: string | null = null;
  const current = { ...row } as { status_id: string; parent_task_id: string | null };
  const io: DropIo = {
    put: async () => {
      log.push("put");
      const from = current.parent_task_id;
      current.parent_task_id = "m2";
      return { plan_id: "plan1", text: "1 task is in “Handover”.", from, moved: from !== "m2" };
    },
    undoPlan: async (id) => {
      log.push(`undoPlan ${id}`);
      return { variant: "success", title: "Undone." };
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
    note: (v) => {
      if (v) version = v;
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
    projectId: "p",
    fromArchived: false,
    patch: { status_id: "s1" },
    statusName: (id) => names[id] ?? null,
    titleOf: (id) => titles[id] ?? null,
    projectOf: (id) => (titles[id] ? "p" : null),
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
    // Nothing but the plan wrote the task, so the plan door takes it back.
    log.length = 0;
    await result.undo?.();
    expect(log).toEqual(["undoPlan plan1"]);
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
        "Somebody changed “Paint” after your move, so nothing was undone. "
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
      title: "The status is back. Somebody changed “Paint” after your move, so it stays in “Handover”.",
      done: false,
    });
  });
});

describe("a drop with no other field", () => {
  it("keeps the Undo of the plan door", async () => {
    const { io, log } = world();
    const result = await dropIntoMilestone(plan({ patch: null }), io);
    log.length = 0;
    await result.undo?.();
    expect(log).toEqual(["undoPlan plan1"]);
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
      put: async () => ({ plan_id: "plan1", text: "Put.", from: "m9", moved: true }),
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
    expect(put).not.toHaveBeenCalled();
  });
});

describe("Redo", () => {
  async function undone(over: Partial<DropIo> = {}) {
    let version = "u1";
    const made = world(over);
    made.io.read = async () => ({ ...made.current, updated_at: version });
    const result = await dropIntoMilestone(plan({ patch: null }), made.io);
    made.io.undoPlan = async () => {
      made.current.parent_task_id = null;
      return { variant: "success" as const, title: "Undone." };
    };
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
        title: "Somebody changed “Paint” after the Undo, so it was not done again.",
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

  for (const step of ["read", "patch", "move"] as const) {
    it(`throws when the ${step} fails, and goes through on the next try`, async () => {
      const { io, log, current, result } = await dropped();
      io[step] = failOnce(io[step] as never) as never;
      await expect(result.undo?.()).rejects.toThrow("Failed to fetch");
      await expect(result.undo?.()).resolves.toMatchObject({ done: true });
      expect(current).toEqual({ status_id: "s0", parent_task_id: null });
      // The status is written back once, also after a fault of the move.
      expect(log.filter((line) => line.startsWith("patch"))).toHaveLength(1);
    });
  }

  it("throws when the plan door fails, and goes through on the next try", async () => {
    const made = world();
    const result = await dropIntoMilestone(plan({ patch: null }), made.io);
    made.io.undoPlan = failOnce(made.io.undoPlan);
    await expect(result.undo?.()).rejects.toThrow("Failed to fetch");
    await expect(result.undo?.()).resolves.toMatchObject({ done: true });
    expect(made.log).toContain("undoPlan plan1");
  });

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
    await expect(result.undo?.()).rejects.toThrow("Not all of the status change was undone.");
    expect(log.filter((line) => line.startsWith("move"))).toEqual([]);
    await expect(result.undo?.()).resolves.toMatchObject({ done: true });
    expect(written).toEqual(["t1", "c1"]);
    expect(log).toContain("move null v-patch");
  });

  it("finishes when the server refuses a subtask, and says so", async () => {
    const { result } = await withSubtask(Object.assign(new Error("Not yours."), { status: 403 }));
    await expect(result.undo?.()).resolves.toMatchObject({ done: true, variant: "error" });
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
    await expect(result.undo?.()).rejects.toThrow("Failed to fetch");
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
      await expect(made.result.undo?.()).rejects.toThrow("Failed to fetch");
      await expect(made.result.undo?.()).resolves.toMatchObject({ done: true });
      expect(made.current).toEqual(start);
      expect(made.log).toEqual(["patch s0", "move null"]);
    });
  }

  it("says that it is undone after a lost move answer", async () => {
    const made = await dropped();
    made.lose("move");
    await expect(made.result.undo?.()).rejects.toThrow("Failed to fetch");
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
    await expect(made.result.undo?.()).rejects.toThrow("Failed to fetch");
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

  it("ends the plan door Undo and the subtask Undo too", async () => {
    const one = world();
    const plain = await dropIntoMilestone(plan({ patch: null }), one.io);
    one.io.undoPlan = refusal(409);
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
