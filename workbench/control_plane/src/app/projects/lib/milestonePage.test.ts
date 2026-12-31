/**
 * WS-39 SP-8b, `project_management_app.md` §13.10.4: the page of a milestone.
 * Above all, the form loses nothing, and a 412 keeps the text of the member.
 */
import { dueInstantForDay } from "./quickAdd";
import { intoRow, onlyOpen } from "../components/useRereadOnPlan";
import { onTaskWrite, projectsApi } from "./api";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

import {
  type ContractBody,
  type ContractEdit,
  type ContractIo,
  type ContractRead,
  type MilestoneContract,
  GONE_TEXT,
  STALE_TEXT,
  STALE_TICK,
  canMarkDone,
  checksText,
  contractBody,
  isMilestoneRollup,
  saveEdit,
  conflictOf,
  NOT_READ_TEXT,
} from "./milestonePage";
import { MAX_CHECKS, milestoneDay } from "./planView";

/** A contract with every part filled, as the chat can write it. */
const FULL: MilestoneContract = {
  outcome: "A visitor books online.",
  acceptance: [
    { id: "c1", text: "A test booking arrives", done: true, evidence: "Booking 12 on 3 Feb" },
    { id: "chat-made", text: "It works on a phone", done: false, evidence: null },
  ],
  out_of_scope: "Payments",
  risk_tier: "HIGH",
  appetite_credits: 40,
  appetite_review_hours: 2.5,
  workstream: "WS-39",
  spec_link: "project-docs/specs/x.md",
  updated_by: "a@example.com",
  updated_at: "2026-12-01T00:00:00+00:00",
};

/** The eight parts of `epic_contract.CONTRACT_PARTS`. `extra="forbid"` refuses more. */
const PARTS = [
  "acceptance", "appetite_credits", "appetite_review_hours", "out_of_scope",
  "outcome", "risk_tier", "spec_link", "workstream",
];

const EDITS: ContractEdit[] = [
  { kind: "outcome", text: "New outcome", base: FULL.outcome as string },
  { kind: "outOfScope", text: "Refunds", base: "Payments" },
  { kind: "addCheck", text: "Spam is blocked" },
  { kind: "removeCheck", id: "chat-made" },
  { kind: "tick", id: "chat-made", done: true },
  { kind: "evidence", id: "chat-made", evidence: "Seen on a phone", base: "" },
];

describe("the form loses nothing", () => {
  it.each(EDITS)("sends back each part that $kind does not change", (edit) => {
    const sent = contractBody(FULL, edit).epic_contract;
    expect(Object.keys(sent).sort()).toEqual(PARTS);
    if (edit.kind !== "outcome") expect(sent.outcome).toBe(FULL.outcome);
    if (edit.kind !== "outOfScope") expect(sent.out_of_scope).toBe(FULL.out_of_scope);
    expect(sent.risk_tier).toBe("HIGH");
    expect(sent.appetite_credits).toBe(40);
    expect(sent.appetite_review_hours).toBe(2.5);
    expect(sent.workstream).toBe("WS-39");
    expect(sent.spec_link).toBe(FULL.spec_link);
    // The ticked check keeps its id, its tick and its evidence.
    expect(sent.acceptance[0]).toEqual(FULL.acceptance[0]);
  });

  it("changes only the one thing", () => {
    expect(contractBody(FULL, EDITS[2]).epic_contract.acceptance).toEqual([
      ...FULL.acceptance,
      { text: "Spam is blocked", done: false, evidence: null },
    ]);
    expect(contractBody(FULL, EDITS[3]).epic_contract.acceptance).toEqual([FULL.acceptance[0]]);
    expect(contractBody(FULL, EDITS[4]).epic_contract.acceptance[1]).toEqual({
      ...FULL.acceptance[1], done: true,
    });
    expect(contractBody(FULL, EDITS[5]).epic_contract.acceptance[1].evidence).toBe("Seen on a phone");
  });

  it("starts from nothing with a list, never a missing one", () => {
    const sent = contractBody(null, { kind: "outcome", text: "  ", base: "" }).epic_contract;
    expect(sent.acceptance).toEqual([]);
    expect(sent.outcome).toBeNull();
  });
});

const refusal = (status: number, message: string) => Object.assign(new Error(message), { status });

/** A server that holds one contract and checks `If-Match` as the gateway does. */
function server(start: MilestoneContract | null) {
  const state = { contract: start, version: "v1", writes: [] as { body: ContractBody; version: string }[] };
  const read = (): ContractRead => ({
    task_id: "t", is_epic: true, epic_contract: state.contract, version: state.version,
  });
  const io: ContractIo = {
    read: async () => read(),
    write: async (body, version) => {
      state.writes.push({ body, version });
      if (version !== state.version) throw refusal(412, "The task changed.");
      state.contract = body.epic_contract as MilestoneContract;
      state.version = `${state.version}+`;
      return read();
    },
  };
  /** Another writer: it changes the contract or only the version. */
  const other = (change: Partial<MilestoneContract> = {}) => {
    if (state.contract) state.contract = { ...state.contract, ...change };
    state.version = `${state.version}x`;
  };
  return { state, io, other, snapshot: () => ({ contract: start, version: "v1" }) };
}

describe("the save and If-Match", () => {
  it("sends the version of the last read", async () => {
    const s = server(FULL);
    const result = await saveEdit(s.io, s.snapshot(), EDITS[4]);
    expect(result.ok).toBe(true);
    expect(s.state.writes.map((w) => w.version)).toEqual(["v1"]);
    expect(result.snapshot.version).toBe("v1+");
  });

  it("sends once more when only the version moved, such as a new date", async () => {
    const s = server(FULL);
    s.other();
    const result = await saveEdit(s.io, s.snapshot(), EDITS[0]);
    expect(result.ok).toBe(true);
    expect(s.state.writes.map((w) => w.version)).toEqual(["v1", "v1x"]);
    expect(s.state.contract?.outcome).toBe("New outcome");
  });

  it("keeps what another person changed in another part", async () => {
    const s = server(FULL);
    s.other({ acceptance: [{ ...FULL.acceptance[0] }, { ...FULL.acceptance[1], done: true }] });
    const result = await saveEdit(s.io, s.snapshot(), EDITS[0]);
    expect(result.ok).toBe(true);
    expect(s.state.contract?.acceptance[1].done).toBe(true);
  });

  it("does not write over a change of the same text, and hands back the new read", async () => {
    const s = server(FULL);
    s.other({ outcome: "Somebody else's outcome" });
    const result = await saveEdit(s.io, s.snapshot(), EDITS[0]);
    expect(result).toMatchObject({ ok: false, message: STALE_TEXT });
    expect(s.state.writes).toHaveLength(1);
    expect(result.snapshot.contract?.outcome).toBe("Somebody else's outcome");
    expect(result.snapshot.version).toBe("v1x");
    // The member saves again, with the new text as the base. Now it goes.
    const again = await saveEdit(s.io, result.snapshot, {
      kind: "outcome", text: "New outcome", base: "Somebody else's outcome",
    });
    expect(again.ok).toBe(true);
  });

  it("does not send a text whose base is older than the last read", async () => {
    const s = server(FULL);
    const result = await saveEdit(s.io, s.snapshot(), {
      kind: "outcome", text: "Mine", base: "An older outcome",
    });
    expect(result).toMatchObject({ ok: false, message: STALE_TEXT });
    expect(s.state.writes).toHaveLength(0);
  });

  it("does not tick over a changed or a removed check", async () => {
    const changed = server(FULL);
    changed.other({ acceptance: [FULL.acceptance[0], { ...FULL.acceptance[1], evidence: "theirs" }] });
    expect(await saveEdit(changed.io, changed.snapshot(), EDITS[4])).toMatchObject({
      ok: false, message: STALE_TICK,
    });
    const gone = server(FULL);
    gone.other({ acceptance: [FULL.acceptance[0]] });
    expect(await saveEdit(gone.io, gone.snapshot(), EDITS[4])).toMatchObject({
      ok: false, message: GONE_TEXT,
    });
  });

  it("gives the words of any other refusal", async () => {
    const s = server(FULL);
    s.io.write = async () => {
      throw refusal(422, "Two acceptance checks have the same id or the same text.");
    };
    expect(await saveEdit(s.io, s.snapshot(), EDITS[2])).toMatchObject({
      ok: false, message: "Two acceptance checks have the same id or the same text.",
    });
  });

  it("stops after one resend", async () => {
    const s = server(FULL);
    s.io.write = async (body, version) => {
      s.state.writes.push({ body, version });
      throw refusal(412, "moved");
    };
    const result = await saveEdit(s.io, s.snapshot(), EDITS[2]);
    expect(result.ok).toBe(false);
    expect(s.state.writes).toHaveLength(2);
  });
});

describe("the gate", () => {
  const rollup = { slices: { done: 0, total: 0 }, hidden: 0 };

  it("is the state KEY, so a milestone with no state still has its page", () => {
    expect(isMilestoneRollup({ ...rollup, state: null })).toBe(true);
  });

  it("is off with the flag off, and for a Goal", () => {
    // `tasks.get_task` puts no `state` key while PROJECTS_PLAN_VIEW_ORGS is off.
    expect(isMilestoneRollup(rollup)).toBe(false);
    expect(isMilestoneRollup(undefined)).toBe(false);
    expect(isMilestoneRollup(null)).toBe(false);
    expect(isMilestoneRollup({ slices: { done: 0, total: 0 }, epics: [] })).toBe(false);
  });

  it("keeps each part of the old card behind the null answer of the hook", () => {
    const body = readFileSync(join(__dirname, "..", "components", "TaskBody.tsx"), "utf-8")
      .replace(/\r/g, "");
    expect(body).toContain("{milestonePage ? <MilestoneSummary");
    expect(body).toMatch(/\{milestonePage \? \(\s+<MilestoneSections/);
    // Off, `milestonePage` is null: the old words, fields and rows draw.
    // `asMilestone` is the milestone, or the place kept for one.
    expect(body).toContain("const asMilestone = milestonePage !== null || reserved;");
    expect(body).toContain('asMilestone ? "Task" : "Subtask"');
    expect(body).toContain('asMilestone ? "Related" : "Subtasks & related"');
    expect(body).toContain("hideSubtasks={asMilestone}");
    expect(body).toContain("{rollup && !asMilestone ? (");
    expect(body.match(/\{asMilestone \? null : \(/g)).toHaveLength(2);
  });

  it("answers null while off", () => {
    const hook = readFileSync(join(__dirname, "..", "components", "MilestoneBody.tsx"), "utf-8");
    expect(hook).toContain("if (!milestone) return null;");
  });

  it("asks for nothing while off", () => {
    const hook = readFileSync(join(__dirname, "..", "components", "MilestoneBody.tsx"), "utf-8");
    // The three reads of the hook each start with the gate.
    expect(hook.match(/if \(!on\) return;/g)).toHaveLength(3);
  });
});

describe("the words", () => {
  it("counts the checks, and says nothing with none", () => {
    expect(checksText(FULL.acceptance)).toBe("1 of 2 checks passed");
    expect(checksText([])).toBeNull();
  });

  it("offers Mark it done only for Met and still open", () => {
    const met = { code: "met" as const, word: "Met", line: null };
    expect(canMarkDone(met, "active", false)).toBe(true);
    expect(canMarkDone(met, "done", false)).toBe(false);
    expect(canMarkDone(met, "active", true)).toBe(false);
    expect(canMarkDone({ ...met, code: "ready_to_check" }, "active", false)).toBe(false);
    expect(canMarkDone(null, "active", false)).toBe(false);
  });

  it("never says 'epic' to a member", () => {
    for (const file of ["components/MilestoneBody.tsx", "lib/milestonePage.ts"]) {
      const code = readFileSync(join(__dirname, "..", file), "utf-8").replace(/\/\*[\s\S]*?\*\//g, "");
      for (const line of code.split(/\r?\n/)) {
        if (/^\s*\/\//.test(line)) continue;
        expect(line).not.toMatch(/(["'`>])[^"'`<>{}]*\bepics?\b[^"'`<>{}]*(["'`<])/i);
      }
    }
  });

  it("never computes a state", () => {
    const code = readFileSync(join(__dirname, "..", "components", "MilestoneBody.tsx"), "utf-8");
    expect(code).not.toMatch(/"(At risk|Late|On track|Ready to check|Met)"/);
  });
});

describe("what the page holds back and asks", () => {
  const body = readFileSync(join(__dirname, "..", "components", "MilestoneBody.tsx"), "utf-8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/\r\n/g, "\n");

  it("never names the parts that the form does not show", () => {
    expect(body).not.toMatch(/risk_tier|riskTier|appetite|workstream|spec_link|specLink|Risk tier|Spec link/i);
  });

  it("takes 7 checks at the most", () => {
    expect(MAX_CHECKS).toBe(7);
    expect(body).toContain("checks.length >= MAX_CHECKS");
  });

  it("offers Add a date only while there is no date", () => {
    expect(body).toMatch(/day \|\| adding \? \([\s\S]*?Add a date/);
  });

  it("removes a check at once, with Undo, and asks no question (M5)", () => {
    expect(body).not.toContain("ConfirmDialog");
    expect(body).toContain('title: "Removed the check"');
  });

  it("draws its row from FieldCell, and never imports the card", () => {
    expect(body).not.toContain('from "./TaskBody"');
  });
});

describe("the card with the flag off", () => {
  it("keeps a new roll-up only when it is, or was, a milestone's", () => {
    const card = readFileSync(join(__dirname, "..", "components", "TaskBody.tsx"), "utf-8");
    expect(card).toContain("isMilestoneRollup(next) || isMilestoneRollup(held.value)");
  });
});

describe("a check that another person reworded", () => {
  const reworded = {
    ...FULL,
    acceptance: FULL.acceptance.map((c) => ({ ...c, text: `${c.text}, reworded` })),
  };
  const [first] = FULL.acceptance;

  it("takes no tick, no evidence and no removal", () => {
    for (const edit of [
      { kind: "tick", id: first.id, done: !first.done },
      { kind: "evidence", id: first.id, evidence: "mine", base: first.evidence ?? "" },
      { kind: "removeCheck", id: first.id },
    ] as const) {
      expect(conflictOf(FULL, reworded, edit)).toBe(STALE_TICK);
    }
  });

  it("takes no evidence that was typed about the old text", () => {
    const edit = {
      kind: "evidence",
      id: first.id,
      evidence: "mine",
      base: first.evidence ?? "",
      checkText: first.text,
    } as const;
    expect(conflictOf(reworded, reworded, edit)).toBe(STALE_TICK);
  });
});

describe("a save with no version", () => {
  it("writes nothing", async () => {
    let writes = 0;
    const result = await saveEdit(
      {
        read: async () => ({ task_id: "t", is_epic: true, epic_contract: FULL, version: "" }),
        write: async () => {
          writes += 1;
          return { task_id: "t", is_epic: true, epic_contract: FULL, version: "2" };
        },
      },
      { contract: FULL, version: "" },
      { kind: "addCheck", text: "x" },
    );
    expect(writes).toBe(0);
    expect(result).toMatchObject({ ok: false, message: NOT_READ_TEXT });
  });
});

describe("Undo of a removal", () => {
  it("puts the same check back, with its id and its place", () => {
    const [first] = FULL.acceptance;
    const without = { ...FULL, acceptance: FULL.acceptance.slice(1) };
    const body = contractBody(without, { kind: "restoreCheck", check: first, index: 0 });
    expect(body.epic_contract.acceptance).toEqual(
      FULL.acceptance.map(({ id, text, done, evidence }) => ({ id, text, done, evidence })),
    );
  });

  it("adds nothing when the check is there again", () => {
    const [first] = FULL.acceptance;
    const body = contractBody(FULL, { kind: "restoreCheck", check: first, index: 0 });
    expect(body.epic_contract.acceptance).toHaveLength(FULL.acceptance.length);
  });
});


describe("one rule for a late answer", () => {
  const read = (...file: string[]) =>
    readFileSync(join(__dirname, "..", ...file), "utf-8").replace(/\r/g, "");

  it("is the guard of the My Day peek, which keeps its task above the card", () => {
    const peek = readFileSync(
      join(__dirname, "..", "..", "..", "lib", "shell", "MyDayPeekPanel.tsx"),
      "utf-8",
    );
    expect(peek).toContain("loaded.setTask(onlyOpen(fresh))");
  });

  it("asks for no roll-up after a type change while the flag is off", () => {
    // With the flag off the server labels the type "Epic", so this is false.
    expect(read("components", "TaskBody.tsx")).toContain(
      "Boolean(newType?.is_epic) && (milestones || flagFromTypes(taskTypes) === true);",
    );
    expect(read("components", "TaskBody.tsx")).toContain("typeIsEpic: epicOnPlan,");
  });

  it("is the guard of the page, and the guard of the card", () => {
    expect(read("page.tsx")).toContain("setOpenTask(onlyOpen(fresh))");
    expect(read("components", "useRereadOnPlan.ts")).toContain("useShownTask(taskId)");
    expect(read("components", "TaskBody.tsx")).toContain("onChanged(fresh);\n    if (!shownTask(id)) return;");
  });
});

describe("one of each, for the Plan tab and the card", () => {
  const read = (file: string) =>
    readFileSync(join(__dirname, "..", "components", file), "utf-8").replace(/\r/g, "");

  it.each(["PlanCanvas.tsx", "MilestoneBody.tsx"])("%s draws the shared state and day", (file) => {
    const code = read(file);
    expect(code).toContain("<MilestoneStateChip");
    expect(code).toContain("<MilestoneStateLine");
    expect(code).toContain("milestoneDay(");
    expect(code).toContain("progressText(");
    expect(code).not.toContain("data-state=");
  });

  it("words the day that the member picked, with the year when it is not this one", () => {
    const year = new Date().getFullYear();
    expect(milestoneDay(dueInstantForDay(`${year}-01-15`))).toBe("15 Jan");
    expect(milestoneDay(dueInstantForDay(`${year + 1}-09-03`))).toBe(`3 Sep ${year + 1}`);
    expect(milestoneDay(`${year}-12-31`)).toBe("31 Dec");
  });
});

describe("an older answer never wins", () => {
  const at = (updated_at: string, title: string) => ({ id: "t", updated_at, title });
  const held = at("2026-12-30T10:00:00.000500Z", "held");

  it.each([
    ["an hour older", "2026-12-30T09:00:00.000000Z", "held"],
    ["a few microseconds older", "2026-12-30T10:00:00.000400Z", "held"],
    ["equal", "2026-12-30T10:00:00.000500Z", "next"],
    ["newer", "2026-12-30T10:00:01.000000Z", "next"],
  ])("when it is %s", (_name, time, winner) => {
    expect(onlyOpen(at(time, "next"))(held)?.title).toBe(winner);
    expect(intoRow(at(time, "next"))(held).title).toBe(winner);
  });

  it("is what the board row of the page uses", () => {
    const page = readFileSync(join(__dirname, "..", "page.tsx"), "utf-8");
    expect(page).toContain("setTasks((current) => current.map(intoRow(fresh)));");
  });
});

describe("a write that can move a milestone", () => {
  afterEach(() => vi.unstubAllGlobals());

  const heard = async (write: () => Promise<unknown>) => {
    vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ id: "t" })));
    const listen = vi.fn();
    const stop = onTaskWrite(listen);
    await write();
    stop();
    return listen.mock.calls.length;
  };

  it("is a status change, a new subtask or a bulk status change", async () => {
    expect(await heard(() => projectsApi.patchTask("t", { status_id: "s" }))).toBe(1);
    expect(await heard(() => projectsApi.createTask({ title: "x", parent_task_id: "m" }))).toBe(1);
    expect(await heard(() => projectsApi.bulkEdit({ patch: { status: "Done" } }))).toBe(1);
  });

  it("is a date, a parent, an archive, a delete, a move or a merge", async () => {
    expect(await heard(() => projectsApi.patchTask("t", { due_at: null }))).toBe(1);
    expect(await heard(() => projectsApi.patchTask("t", { parent_task_id: "m" }))).toBe(1);
    expect(await heard(() => projectsApi.archiveTask("t"))).toBe(1);
    expect(await heard(() => projectsApi.unarchiveTask("t"))).toBe(1);
    expect(await heard(() => projectsApi.deleteTask("t"))).toBe(1);
    expect(await heard(() => projectsApi.moveTasks({ task_ids: ["t"] } as never))).toBe(1);
    expect(await heard(() => projectsApi.mergeTasks("t", ["u"]))).toBe(1);
    expect(await heard(() => projectsApi.bulkEdit({ action: "delete" }))).toBe(1);
    expect(await heard(() => projectsApi.bulkEdit({ patch: { due_at: null, status: "Done" } }))).toBe(1);
  });

  it("is not a title, a new task with no parent or another bulk field", async () => {
    expect(await heard(() => projectsApi.patchTask("t", { title: "x" }))).toBe(0);
    expect(await heard(() => projectsApi.createTask({ title: "x" }))).toBe(0);
    expect(await heard(() => projectsApi.bulkEdit({ patch: { importance: 1 } }))).toBe(0);
  });

  it("is heard by the page only with the plan flag on", () => {
    const page = readFileSync(join(__dirname, "..", "page.tsx"), "utf-8");
    expect(page).toContain("useTaskWrites(planOn, () => setPlanNonce((n) => n + 1));");
  });
});

describe("the milestone types that the browser kept", () => {
  afterEach(() => vi.unstubAllGlobals());
  const load = async (stored: string) => {
    vi.resetModules();
    vi.stubGlobal("localStorage", { getItem: () => stored, setItem: () => {} });
    return import("./milestonePage");
  };

  it.each(["{}", "5", "null", "not json"])("loads over the stored value %s", async (stored) => {
    expect((await load(stored)).knownMilestoneType("t1")).toBe(false);
  });

  it("keeps only the text ids of a list", async () => {
    const page = await load('["t1", 5, null]');
    expect(page.knownMilestoneType("t1")).toBe(true);
    expect(page.knownMilestoneType(5 as never)).toBe(false);
  });
});

describe("the save request", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("names the version that it read, in If-Match", async () => {
    const sent: RequestInit[] = [];
    vi.stubGlobal("fetch", async (_url: string, init: RequestInit) => {
      sent.push(init);
      return new Response(JSON.stringify({ version: "v8", epic_contract: {} }));
    });
    await projectsApi.saveMilestoneContract(
      "t1",
      contractBody(null, { kind: "addCheck", text: "Mail arrives" }),
      "v7",
    );
    expect(sent[0].method).toBe("PUT");
    expect(new Headers(sent[0].headers).get("If-Match")).toBe("v7");
  });
});

// With the flag off the same card code runs. On `main` a read of the open task
// always merged. So an equal answer, and one with no time, must still pass.
describe("the late-answer rule with the flag off", () => {
  type Row = { id: string; title: string; updated_at?: string };
  const at = (title: string, updated_at?: string): Row => ({ id: "t1", title, updated_at });
  const time = "2026-12-01T10:00:00.000000+00:00";

  it.each([
    ["an equal time", time, time],
    ["a newer time", "2026-12-01T10:00:00.000001+00:00", time],
    ["no time on the answer", undefined, time],
    ["no time on the row", time, undefined],
  ])("takes an answer with %s, as main does", (_name, next, held) => {
    expect(onlyOpen(at("next", next))(at("held", held))?.title).toBe("next");
    expect(intoRow(at("next", next))(at("held", held)).title).toBe("next");
  });
});
