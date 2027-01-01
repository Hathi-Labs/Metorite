/**
 * One drag that changes the milestone of a task, and maybe one more field
 * (WS-39 EM-7). One gesture, one message, one Undo.
 *
 * The milestone is written first: the server can refuse it, and then nothing
 * else is written. The other field comes second. Undo runs in the reverse
 * order: the field first, then the milestone.
 *
 * ⚠️ **One Undo path for each single-card drag.** It never calls the Undo of
 * the plan door. That door leaves a task whose fields changed after the plan,
 * and our own earlier Undo or status write is such a change. This Undo reads
 * the task, stops when somebody moved it, writes the field back with
 * `If-Match`, and puts the old parent back through the move door with
 * `If-Match`. Each version comes from the answer of a write of this session, so
 * our own writes never read as another person, and the server refuses the rest.
 * The plan dialog and a bulk move keep the plan door.
 *
 * ⚠️ **What Undo puts back comes from the server, never from the row on
 * screen.** That row is as old as its last load, so somebody can have moved the
 * task since (`cascadeAsk.writeCompletion` has the same rule). The task is read
 * before the first write, and the plan door names the milestone that it left.
 *
 * No answer, a 429 or a 5xx THROWS from Undo and Redo, so the step stays and
 * the member can try again. Each other refusal ends the step, and says what
 * stayed. A step that stays for ever blocks the steps below it.
 *
 * ⚠️ **Undo writes a field only while it holds our value.** A later drag of this
 * member raises the version past the write of a teammate, so If-Match alone
 * does not see that write. The task must still hold what the drop's own patch
 * answered.
 *
 * ⚠️ **A lost answer is not another person.** The server can take a write and
 * the answer can get lost. So the next try reads the task first, and it does
 * not write again what is back already. A version that a read gave serves the
 * next MOVE only (`io.noteRead`). It never enters the shared ledger, because
 * another step would then write over a teammate with it.
 *
 * ⚠️ **A write of this drag enters the shared ledger only on an unbroken chain.**
 * The write must stand on the newest version that the ledger holds, or the
 * ledger holds none. Else somebody wrote between, and an older step with the
 * new version would write over them. Then the version stays with the drags
 * (`io.note(version, false)`), and the older step gets its 412.
 *
 * Pure: the network is `DropIo`, so each rule is a node test.
 */

import { CONNECTION_DROPPED, REQUEST_STOPPED, failureWords } from "@/lib/failureWords";
import { type CascadeChange, revertCascade, revertSummary } from "@/lib/subtaskCascade";

import { writeCompletion } from "./cascadeAsk";
import { sameInstant, taskInverse } from "./taskUndo";

export interface DropRow {
  status_id: string;
  parent_task_id?: string | null;
  updated_at?: string | null;
  archived_at?: string | null;
  subtask_changes?: CascadeChange[];
}

export interface DropIo {
  /**
   * Put the task in the milestone, through the plan door. *from* is the parent
   * that the door says the task left, and *moved* is false when the task was in
   * the milestone already.
   */
  put: () => Promise<{
    text: string;
    from: string | null;
    moved: boolean;
    /** The version that the plan left on the task. */
    version: string | null;
  }>;
  /** The move door: *parentId* is the new parent, or null for the top level. */
  move: (parentId: string | null, ifMatch: string | null) => Promise<{ updated_at?: string | null }>;
  patch: (
    payload: Record<string, unknown>,
    ifMatch: string | null,
    includeSubtasks?: boolean,
  ) => Promise<DropRow>;
  read: (id: string) => Promise<DropRow>;
  /** A write of one status, for a subtask that a completion closed. */
  writeStatus: (id: string, statusId: string, ifMatch: string | null) => Promise<unknown>;
  /** The version that the other steps of the app send: the shared ledger. */
  shared: () => string | null;
  /** The newest version that a write gave: the shared ledger or a drag. */
  version: () => string | null;
  /** Keep a written version. *chained* also puts it in the shared ledger. */
  note: (version: string | null | undefined, chained: boolean) => void;
  /** The If-Match of a move: the newer of `version()` and a read of this path. */
  moveVersion: () => string | null;
  /** A version that a read gave, or that a move from one gave. Moves only. */
  noteRead: (version: string | null | undefined) => void;
}

export interface DropPlan {
  task: DropRow & { id: string; title: string };
  /** The milestone that takes the task, or null for "No milestone". */
  to: { id: string; title: string } | null;
  /** The milestone that the task leaves, or null when it had none. */
  from: { id: string; title: string; projectId: string | null } | null;
  /** The task leaves an archived milestone. Nothing offers to go back there. */
  fromArchived: boolean;
  /** The other field of the drop, or null. */
  patch: Record<string, unknown> | null;
  /** The member's answer, when the status closes a task with open subtasks. */
  includeSubtasks?: boolean;
  statusName: (id: string) => string | null;
  /** The name of a milestone, or null when the screen does not know it. */
  titleOf: (id: string) => string | null;
}

export interface DropMessage {
  variant: "success" | "error";
  title: string;
}

export interface UndoAnswer extends DropMessage {
  done: boolean;
  /** Set when the Undo is done: it does the drop again, if nobody wrote since. */
  redo?: () => Promise<DropResult>;
}

export interface DropResult {
  /** False when the server refused the milestone. Then nothing was written. */
  moved: boolean;
  message: DropMessage;
  /** Takes back what was saved. Null when there is no way back. */
  undo: (() => Promise<UndoAnswer>) | null;
  /** Nothing moved, and the same drop can go through a moment later. */
  retry?: boolean;
}

/** The proxy of the app, when the gateway did not answer it in time. */
const PROXY_LOST = /^Projects gateway unreachable/;

/** True when no answer came: from the browser, or from the proxy of the app. */
function isLost(err: unknown): boolean {
  const status = (err as { status?: number } | null)?.status;
  if (status === 502 || status === 504) return true;
  const text = err instanceof Error ? err.message : String(err);
  return PROXY_LOST.test(text) || [CONNECTION_DROPPED, REQUEST_STOPPED].includes(failureWords(err));
}

/** The words of a failure. A refusal keeps the words of the server. A lost
 *  answer never shows the text of the browser or of the proxy. */
const reason = (err: unknown): string =>
  isLost(err) ? CONNECTION_DROPPED : err instanceof Error ? err.message : String(err);

/** One form for one value: two shapes of a date or of a list are equal. */
function normal(value: unknown): string {
  const form = (v: unknown): unknown => {
    if (v === null || v === undefined) return null;
    if (Array.isArray(v)) return v.map(form).map((x) => JSON.stringify(x)).sort();
    if (typeof v === "object") {
      return Object.entries(v as object)
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([k, x]) => [k, form(x)]);
    }
    if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}T/.test(v) && !Number.isNaN(Date.parse(v))) {
      return Date.parse(v);
    }
    return v;
  };
  return JSON.stringify(form(value));
}

/** True when *row* holds each value of *values*. */
function holdsValues(row: DropRow, values: Record<string, unknown>): boolean {
  const held = row as unknown as Record<string, unknown>;
  return Object.entries(values).every(([key, value]) => {
    // A write of custom fields names only the keys that it changes.
    if (key === "custom_fields" && value && typeof value === "object") {
      const own = (held[key] ?? {}) as Record<string, unknown>;
      return Object.entries(value).every(([k, v]) => normal(own[k]) === normal(v));
    }
    return normal(held[key]) === normal(value);
  });
}

const isStale = (err: unknown): boolean => (err as { status?: number } | null)?.status === 412;

/**
 * The two 409 texts of a deadlock or a lock timeout. The server rolled the write
 * back and asks for it again. `TASK_RACE_DETAIL` (projects `core.py`) and
 * `TREE_RACE_DETAIL` (`tree.py`). `milestoneDrop.test.ts` holds them equal.
 */
export const RACE_DETAILS = [
  "Someone else changed these tasks at the same moment. Try again.",
  "Someone else changed this part of the tree at the same moment. Try again.",
];

/** True when the write can be in, although the caller got no sure answer. */
function noAnswer(err: unknown): boolean {
  const status = (err as { status?: number } | null)?.status;
  return status === undefined || status >= 500;
}

/** A fault that a second try can mend: no answer, a busy server or a race. */
function mendable(err: unknown): boolean {
  const status = (err as { status?: number } | null)?.status;
  return noAnswer(err) || status === 429
    || (status === 409 && RACE_DETAILS.includes(err instanceof Error ? err.message : String(err)));
}

const LOST = "The answer did not arrive";

const turns = new Map<string, Promise<unknown>>();

/**
 * Run the drops of one task one at a time. A quick drag in and out would else
 * read the task before the first answer, and leave it in the milestone.
 */
export function inTurn<T>(taskId: string, job: () => Promise<T>): Promise<T> {
  const run = (turns.get(taskId) ?? Promise.resolve()).then(job, job);
  const tail: Promise<unknown> = run.then(
    () => {},
    () => {},
  ).then(() => {
    if (turns.get(taskId) === tail) turns.delete(taskId);
  });
  turns.set(taskId, tail);
  return run;
}

const NO_UNDO = "The old milestone is archived, so there is no Undo.";

/**
 * Keep the version that a write gave. *base* is the version that the server
 * held before that write.
 */
function wroteOn(io: DropIo, base: string | null | undefined, after: string | null | undefined) {
  const shared = io.shared();
  io.note(after, shared === null || sameInstant(base ?? null, shared));
}

/** Some rows are back and some are not. Its message says so. */
class PartUndone extends Error {}

/** An Undo that went through gets a Redo, guarded as `taskUndo.reapply` is. */
async function redoable(answer: UndoAnswer, plan: DropPlan, io: DropIo): Promise<UndoAnswer> {
  if (!answer.done) return answer;
  const left = await io.read(plan.task.id).catch(() => null);
  // What our drop writes. A Redo must find it as the Undo left it.
  const fields = Object.keys(plan.patch ?? {});
  const holds = (row: DropRow, key: string) => (row as unknown as Record<string, unknown>)[key];
  const target = plan.to?.id ?? null;
  // True after a try that did not go through for sure.
  let unsure = false;
  return {
    ...answer,
    redo: async () => {
      const refuse = (why: string): DropResult => {
        const title = `${why}, so it was not done again.`;
        return { moved: false, message: { variant: "error", title }, undo: null };
      };
      if (!left) return refuse(`“${plan.task.title}” was not read after the Undo`);
      let now: DropRow;
      try {
        now = await io.read(plan.task.id);
      } catch (err) {
        // A task that is gone or closed ends the step. A fault keeps it.
        if (mendable(err)) throw new Error(`Nothing was done again. ${reason(err)}`);
        return refuse(`“${plan.task.title}” was not read: ${reason(err)}`);
      }
      // The first try can be in, with its answer lost.
      if (unsure && target !== (left.parent_task_id ?? null) && (now.parent_task_id ?? null) === target) {
        const at = `“${plan.task.title}” is ${plan.to ? `in “${plan.to.title}”` : "with no milestone"} already`;
        // The other field is written after the milestone, so it can be missing.
        const whole = holdsValues(now, plan.patch ?? {});
        const rest = "status_id" in (plan.patch ?? {}) ? "status" : "other change";
        const title = `${at}${whole ? "" : `, but the ${rest} was not done again`}. This step has no more Undo.`;
        return { moved: true, message: { variant: whole ? "success" : "error", title }, undo: null };
      }
      // A later step of our own can have written since: its version is ours.
      const version = now.updated_at ?? null;
      const ours = version === (left.updated_at ?? null)
        || sameInstant(version, io.moveVersion());
      if (
        !ours
        || (now.parent_task_id ?? null) !== (left.parent_task_id ?? null)
        || fields.some((key) => holds(now, key) !== holds(left, key))
      ) {
        return refuse(`“${plan.task.title}” changed after the Undo`);
      }
      const again = await dropIntoMilestone(plan, io);
      // A busy server or a lost answer keeps the Redo. A refusal ends it.
      if (again.retry) {
        unsure = true;
        throw new Error(again.message.title);
      }
      return again;
    },
  };
}

export async function dropIntoMilestone(plan: DropPlan, io: DropIo): Promise<DropResult> {
  const { task, to, patch } = plan;
  const name = `“${task.title}”`;
  const place = to ? `in “${to.title}”` : "with no milestone";
  const word = patch && "status_id" in patch ? "status" : "other change";
  const refusedDrop = (err: unknown): DropResult => (
    { moved: false, message: { variant: "error", title: reason(err) }, undo: null, retry: mendable(err) });
  const titleOf = (id: string) =>
    plan.titleOf(id) ?? (id === plan.from?.id ? plan.from.title : null);

  // The task as the server holds it now. Undo puts THESE values back.
  let before: DropRow;
  try {
    before = await io.read(task.id);
  } catch (err) {
    return refusedDrop(err);
  }

  // 1. The milestone.
  let text: string;
  let parent = before.parent_task_id ?? null;
  let moved = true;
  // The version that the server holds, as far as this drag knows.
  let held = before.updated_at ?? null;
  try {
    if (to) {
      const saved = await io.put();
      text = saved.text;
      if (saved.version) {
        wroteOn(io, held, saved.version);
        held = saved.version;
      }
      // The door does not name a parent that the member cannot see.
      moved = saved.moved;
      parent = moved ? saved.from ?? parent : to.id;
    } else if (parent === null) {
      moved = false;
      text = `${name} is in no milestone already.`;
    } else {
      const out = (await io.move(null, held)).updated_at ?? null;
      wroteOn(io, held, out);
      held = out;
      const title = titleOf(parent);
      text = title ? `Took ${name} out of “${title}”.` : `Took ${name} out of its milestone.`;
    }
  } catch (err) {
    // The server can have the move. Each other failure has words of its own.
    if (!isLost(err)) return refusedDrop(err);
    const title = `${LOST}, so ${name} can be ${to ? place : "out of its milestone"} already. `
      + "Look at the board, and then try again.";
    return { moved: false, message: { variant: "error", title }, undo: null, retry: true };
  }

  // 2. The other field.
  let failed: string | null = null;
  let changes: CascadeChange[] | null = null;
  let said = "";
  // The task as the drop's own patch answered it.
  let answered: DropRow | null = null;
  if (patch) {
    try {
      const status = typeof patch.status_id === "string" ? patch.status_id : null;
      if (status && plan.includeSubtasks !== undefined) {
        const done = await writeCompletion(
          {
            read: io.read,
            write: (_id, sid, withSubtasks) => io.patch({ status_id: sid }, null, withSubtasks),
          },
          task.id,
          status,
          plan.includeSubtasks,
        );
        changes = done.changes;
        answered = done.fresh;
        wroteOn(io, held, done.fresh.updated_at);
      } else {
        answered = await io.patch(patch, null);
        wroteOn(io, held, answered.updated_at);
      }
      const lane = status ? plan.statusName(status) : null;
      said = lane ? ` Status: ${lane}.` : " The other change is saved.";
    } catch (err) {
      failed = isLost(err)
        ? `${LOST}, so the ${word} can be changed already.`
        : `The ${word} did not change: ${reason(err)}`;
    }
  }

  // The row says that the milestone it left is archived. A task that somebody
  // moved since is not in that one, so its Undo stays.
  const lost = moved && plan.fromArchived && parent === (plan.task.parent_task_id ?? null);
  const archived = lost ? ` ${NO_UNDO}` : "";
  const message: DropMessage = failed
    ? {
        variant: "error",
        title: `${name} is now ${place}. ${failed}${archived}`,
      }
    : { variant: "success", title: `${text}${said}${archived}` };
  const wrote = patch && !failed ? patch : null;
  // Our values, in the shape that the server answered.
  const ours = Object.fromEntries(Object.entries(wrote ?? {}).map(([key, value]) => {
    const given = (answered as unknown as Record<string, unknown> | null)?.[key];
    return [key, key === "custom_fields" || given === undefined ? value : given];
  }));
  if (lost || (!moved && !wrote)) return { moved: true, message, undo: null };

  const oldTitle = parent === null ? null : titleOf(parent);
  const back = !moved
    ? null
    : parent === null
      ? "back with no milestone"
      : oldTitle
        ? `back in “${oldTitle}”`
        : "back where it was";

  // A second try after a fault does not write the field a second time.
  let fieldBack = false;
  let left = changes;
  // True after a write of this Undo got no sure answer: the server can have it.
  let unsure = false;
  const replaced = Object.fromEntries(Object.keys(wrote ?? {}).map(
    (key) => [key, (before as unknown as Record<string, unknown>)[key]],
  ));
  /** True when *row* holds again what our drop replaced. */
  const isBack = (row: DropRow) => holdsValues(row, replaced);

  const undo = async (): Promise<UndoAnswer> => {
    const refused = (title: string): UndoAnswer => ({ variant: "error", title, done: false });
    let now: DropRow;
    try {
      now = await io.read(task.id);
    } catch (err) {
      // After a try that got no answer, "nothing" is not sure.
      const lead = unsure || fieldBack ? "The Undo did not finish." : "Nothing was undone.";
      if (!mendable(err)) return refused(`${lead} ${reason(err)}`);
      throw new Error(`${lead} ${reason(err)}`);
    }
    const lane = plan.statusName(now.status_id);
    const stays = lane ? `, with status ${lane}` : "";
    const changed = `${name} changed after your move, so nothing was undone.`;
    let note = "";
    const finished = () => {
      const said = back ? `${name} is ${back}.` : `The ${word} is back.`;
      return redoable(
        { variant: note ? "error" : "success", title: `Undone. ${said}${note}`, done: true },
        plan, io,
      );
    };
    const at = now.parent_task_id ?? null;
    // Our own move back can be in, with its answer lost.
    if (unsure && moved && at === parent && isBack(now)) {
      io.noteRead(now.updated_at);
      return finished();
    }
    // Somebody moved it: the milestone of another person is never replaced.
    if (at !== (to?.id ?? null)) {
      return refused(`${changed} It stays where it is now${stays}.`);
    }
    if (wrote && !fieldBack) {
      // Our own write can be in. Its version serves the next move only.
      if (unsure && isBack(now)) io.noteRead(now.updated_at);
      if (unsure && !left && isBack(now)) fieldBack = true;
    }
    if (wrote && !fieldBack) {
      // A field that does not hold our value is not ours to write. A second try
      // of a cascade has its own check for each row (`revertCascade`).
      if ((!left || (left === changes && !unsure)) && !holdsValues(now, ours)) {
        const why = unsure
          ? `${name} changed after your move, so the Undo did not finish.`
          : changed;
        return refused(`${why} It stays ${place}${stays}.`);
      }
      try {
        if (left) {
          if (unsure) {
            const open: CascadeChange[] = [];
            for (const change of left) {
              const row = change.task_id === task.id ? now : await io.read(change.task_id);
              if (row.status_id !== change.from_status_id) open.push(change);
            }
            left = open;
          }
          // A refusal of the server stays in the summary, so it cannot hold
          // the parent in the new milestone for ever.
          let lost = false;
          let silent = false;
          const watch = async <T>(call: Promise<T>, writes: boolean): Promise<T> => {
            try {
              return await call;
            } catch (err) {
              if (mendable(err)) {
                lost = true;
                unsure = unsure || writes;
                silent = silent || (writes && noAnswer(err));
              }
              throw err;
            }
          };
          const outcome = await revertCascade(left, {
            read: (id) => watch(io.read(id), false),
            write: async (id, sid, ifMatch) => {
              const row = await watch(io.writeStatus(id, sid, ifMatch), true);
              if (id === task.id) {
                wroteOn(io, ifMatch, (row as DropRow | undefined)?.updated_at);
              }
              return row;
            },
          });
          left = left.filter((c) => !outcome.restored.includes(c.task_id));
          const own = outcome.failed.find((f) => f.id === task.id);
          if (own && !lost) {
            const first = outcome.restored.length ? "Not all of it was undone." : "Nothing was undone.";
            return refused(`${first} ${name} stays ${place}${stays}. ${reason(own.reason)}`);
          }
          if (lost) {
            // Not "nothing was undone": some rows can be back already.
            const head = silent
              ? `${LOST}, so a part of the status change can be back. Try Undo again.`
              : `Not all of the status change was undone. ${reason(outcome.failed[0].reason)}`;
            throw new PartUndone(head);
          }
          if (outcome.movedSince.includes(task.id)) {
            return refused(`${changed} It stays ${place}${stays}.`);
          }
          const summary = revertSummary(outcome);
          note = summary ? ` ${summary}` : "";
        } else {
          const inverse = taskInverse(before, wrote);
          const match = io.version();
          wroteOn(io, match, (await io.patch(inverse, match)).updated_at);
        }
        fieldBack = true;
      } catch (err) {
        if (isStale(err)) return refused(`${changed} It stays ${place}${stays}.`);
        if (err instanceof PartUndone) throw err;
        if (!mendable(err)) {
          return refused(`Nothing was undone. ${name} stays ${place}${stays}. ${reason(err)}`);
        }
        // A read of the cascade says nothing about a write.
        if (!left) unsure = true;
        const head = noAnswer(err)
          ? `${LOST}, so the ${word} can be back already. Try Undo again.`
          : `Nothing was undone. ${name} stays ${place}${stays}. ${reason(err)}`;
        throw new Error(head);
      }
    }
    if (moved) {
      const first = wrote ? `The ${word} is back. ` : "Nothing was undone. ";
      // Somebody can have archived the old milestone after the drag.
      if (parent !== null) {
        let old: DropRow;
        try {
          old = await io.read(parent);
        } catch (err) {
          if (!mendable(err)) {
            return refused(
              `${first}The old milestone is gone or closed to you, so ${name} stays ${place}.`,
            );
          }
          throw new Error(
            `${first}The old milestone was not read, so ${name} stays ${place}. `
            + "Try Undo again.",
          );
        }
        if (old.archived_at) return refused(`${first}${NO_UNDO} ${name} stays ${place}.`);
      }
      try {
        const match = io.moveVersion();
        const after = (await io.move(parent, match)).updated_at;
        // From a read version comes a version for moves only.
        if (match === io.version()) wroteOn(io, match, after);
        else io.noteRead(after);
      } catch (err) {
        if (isStale(err)) {
          return refused(`${first}${name} changed after your move, so it stays ${place}.`);
        }
        if (!mendable(err)) return refused(`${first}${name} stays ${place}. ${reason(err)}`);
        unsure = true;
        const head = noAnswer(err)
          ? `${wrote ? first : ""}${LOST}, so ${name} can be back already. Try Undo again.`
          : `${first}${name} stays ${place}. ${reason(err)}`;
        throw new Error(head);
      }
    }
    return finished();
  };
  return { moved: true, message, undo };
}
