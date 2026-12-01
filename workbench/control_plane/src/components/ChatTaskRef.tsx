"use client";

/**
 * A `#171` in a chat answer, drawn as the task pill when it is a task.
 *
 * Owner report, 2026-10-13: a `#172 «one surface»` drew a pill that opens the
 * task, and a bare `#171` in the same paragraph stayed text. The parser, the
 * lookup and the pill are `lib/taskRefs.ts`, shared with the task card. This
 * file is the chat's wiring only:
 *
 * 1. **The turn's own tool results first** (`entityIndex.ts`). One task there
 *    with that number: the pill, with no request. Two: plain text, because
 *    the turn itself read two tasks with that number and a wrong link is
 *    worse than none. The lookup does not overrule that.
 * 2. **Then the lookup** (`TaskRefPill`): one batched read per answer, cached
 *    for the chat session.
 * 3. **Text while the answer streams**, because the number can be half typed.
 * 4. **No title twice.** When the answer already wrote the task's title right
 *    after the number (`#171 Composer always steers`), the pill shows the
 *    number only, and the title stays in the text after it.
 *
 * The word form `task 171` has its own component, {@link TaskWordRef}, with a
 * stricter rule. The four rules above are the rules of a `#171` only.
 */

import type { ReactNode } from "react";

import EntityPill from "@/components/ui/EntityPill";
import { EMPTY_INDEX, nameKey, type EntityIndex, type TaskEntity } from "@/lib/entityIndex";
import {
  TaskPill,
  TaskRefPill,
  taskRefResolver,
  type TaskRef,
  type TaskRefResolver,
} from "@/lib/taskRefs";

/** The distinct tasks in the index with this number. Exported for its test. */
export function indexTasksByNumber(index: EntityIndex | null | undefined, ref: string) {
  if (!index) return [];
  const hits = index.tasks.filter((t) => t.number === ref);
  return hits.filter((t, k) => hits.findIndex((o) => o.id === t.id) === k);
}

/**
 * True when `after`, the words right after the reference, start with the
 * task's whole title. Space, a dash or a colon before it do not count.
 * Exported for its test.
 */
export function echoesTitle(after: string, title: string): boolean {
  const key = nameKey(title);
  if (!key) return false;
  const lead = nameKey(after.replace(/^[\s:–—-]+/, ""));
  if (!lead.startsWith(key)) return false;
  const next = lead.charAt(key.length);
  return next === "" || !/[\p{L}\p{N}]/u.test(next);
}

export default function ChatTaskRef({
  refText,
  after = "",
  index,
  scope = "",
  live = true,
  resolver = taskRefResolver,
  mustEcho = false,
}: {
  /** The reference as the answer wrote it: `#171`. */
  refText: string;
  /** The words right after it in the same text run. */
  after?: string;
  /** The message's index. `MarkdownBody` passes it. */
  index?: EntityIndex;
  /** The chat session, the cache's key. */
  scope?: string;
  /** False while the answer streams. */
  live?: boolean;
  resolver?: TaskRefResolver;
  /** Link only when the words after the number are the task's title: an
   *  orchestrator turn that asked no task agent (`taskRefModeForTurn`). */
  mustEcho?: boolean;
}) {
  const number = Number(refText.slice(1));
  const echoed = (title: string) => echoesTitle(after, title);
  const label = (task: Pick<TaskRef, "title">) => (echoed(task.title) ? "" : task.title);
  const accept = mustEcho ? (task: Pick<TaskRef, "title">) => echoed(task.title) : undefined;
  const local = indexTasksByNumber(index, refText);
  if (local.length === 1 && live) {
    const t = local[0];
    const task: TaskRef = { id: t.id, number, title: t.title, status: t.status, category: t.category };
    if (accept && !accept(task)) return <>{refText}</>;
    return <TaskPill task={task} label={label(task)} />;
  }
  return (
    <TaskRefPill
      number={number}
      scope={scope}
      // Two tasks in the turn's own reads: no lookup, text. Streaming: text.
      live={live && local.length === 0}
      label={label}
      // Two spaces can each hold a #234. The title the answer wrote after
      // the number picks one (owner report, 2026-10-19).
      echoed={echoed}
      accept={accept}
      resolver={resolver}
    />
  );
}

/** A task of the turn's own tool results, as the pill draws it. */
function usedTask(t: TaskEntity, number: number): TaskRef {
  return { id: t.id, number, title: t.title, status: t.status, category: t.category };
}

/**
 * The `171` of `task 171` in a chat reply (task 1595, `taskRefs.ts` rule 8).
 * Owner choice, 2026-11-30: "Link only a task that the reply really used."
 * `task ` stays words before it. In order:
 *
 * 1. **While the answer streams: words.** No link and no lookup.
 * 2. **The turn used the task** (`lib/turnTasks.ts`): exactly one of its tasks
 *    has the number, and the written «title», if any, is its title. The pill,
 *    with no request.
 * 3. **Two tasks of the turn fit: words.** No lookup.
 * 4. **No «title» after the number: words.** No lookup, ever. A count, an
 *    amount and a heading end here. So does a «name» of a person, a status,
 *    a tag or a project: the plugin gives it its own pill.
 * 5. **A «title» follows:** the lookup, which links only when one visible task
 *    has that number AND that title (the rule of `#5 «Title»`).
 *
 * It holds no hook and no state, so a test can call it and read what it asks.
 */
export function TaskWordRef({
  number,
  title,
  after = "",
  colon = false,
  used,
  scope = "",
  live = true,
  resolver = taskRefResolver,
}: {
  /** The digits as the answer wrote them. */
  number: string;
  /** The «title» written right after the number, with no marks. */
  title?: string;
  /** The words right after the number, when no «title» follows. */
  after?: string;
  /** A colon stood between the number and the «title». */
  colon?: boolean;
  /** The tasks the turn's own tool results hold (`turnTasks`). */
  used: readonly TaskEntity[];
  scope?: string;
  live?: boolean;
  resolver?: TaskRefResolver;
}) {
  // A written title can be long. The node sits in the pill's no-wrap group
  // (`PILL_GROUP_CLASS`), so its plain words must be free to wrap.
  const words = title === undefined
    ? <>{number}</>
    : <span className="whitespace-normal">{`${number}${colon ? ":" : ""} ${title}`}</span>;
  if (!live) return words;
  const n = Number(number);
  const hits = indexTasksByNumber({ ...EMPTY_INDEX, tasks: [...used] }, `#${n}`)
    .filter((t) => title === undefined || nameKey(t.title) === nameKey(title));
  if (hits.length === 1) {
    const task = usedTask(hits[0], n);
    // The pill shows the written title. With none, it shows the task's title,
    // unless the answer wrote that title right after the number.
    return <TaskPill task={task} label={title ?? (echoesTitle(after, task.title) ? "" : task.title)} />;
  }
  if (title === undefined || hits.length > 1) return words;
  return (
    <TaskRefPill number={n} title={title} scope={scope} resolver={resolver} fallback={words} />
  );
}

/**
 * The fenced form `#5 «Title»` whose task the turn's tools did not read (an
 * earlier turn read it). The same lookup, and the title must match too.
 * Until it answers, and when it finds no single match, the neutral chip the
 * fenced form always drew, or the caller's `fallback`.
 *
 * The cards use it too (owner report, 2026-10-19): a confirmation card's
 * `from: #247 «Build the memory store»` and a `#5 «X»` in any card text
 * (`FencedText`, `CardFieldValue`). The number and the title are both on
 * the card, so the pill opens only the task that carries both.
 */
export function FencedTaskRef({
  refText,
  title,
  scope = "",
  live = true,
  resolver = taskRefResolver,
  fallback,
  fit,
}: {
  refText: string;
  title: string;
  scope?: string;
  live?: boolean;
  resolver?: TaskRefResolver;
  /** What draws until the lookup finds the task. Absent: the neutral chip. */
  fallback?: ReactNode;
  /** Fill a card's value column, as `EntityPill`'s `fit` does. */
  fit?: boolean;
}) {
  return (
    <TaskRefPill
      number={Number(refText.slice(1))}
      title={title}
      scope={scope}
      live={live}
      resolver={resolver}
      fit={fit}
      fallback={fallback ?? <EntityPill fit={fit} kind="task" label={title} number={refText} />}
    />
  );
}
