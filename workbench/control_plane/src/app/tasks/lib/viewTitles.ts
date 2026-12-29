/**
 * The one source of the plain words that a member reads for their tasks
 * (`one_projects_app.md` §9f.4, PF-1). Projects, My Day, the email capture and
 * the chat cards read these, and no screen types one of the words itself.
 *
 * ⚠️ Words only. The stored disposition, the route, the tool name and the log
 * key keep their old names (`INBOX`, `my-inbox`, `my_tasks_clarify`).
 * ⚠️ Keep this file free of imports: the shell and the email app load it.
 * Fences: `viewTitles.test.ts`, and U16 of the UX lint.
 */

/** The six view names that `/tasks` and the My work section both draw (OP-2). */
export const VIEW_TITLES = {
  inbox: "To sort",
  today: "Today",
  next: "My tasks",
  waiting: "Waiting on someone",
  someday: "Maybe later",
  done: "Done",
} as const;

export type TitledView = keyof typeof VIEW_TITLES;

/** The other words of §9f.4: the acts, the questions and the short lines. */
export const TASK_WORDS = {
  captureLine: "Write it down now. Sort it later.",
  sortLater: "Sort it later",
  sort: "Sort",
  sortNow: "Sort now",
  /** After a count: "8 to sort". */
  toSort: "to sort",
  addMany: "Add many at once",
  comesBack: "Comes back on a date",
  isItATask: "Is this something to do?",
  doItNow: "Do it now",
  aTask: "A task",
  /** An act that the member picks. The state is `keptAsNote`. */
  keepAsNote: "Keep as a note",
  keptAsNote: "Kept as a note",
  /** An act that the member picks. The state is one of the three words below. */
  delete: "Delete",
  /** The TRASH state, by what the code KNOWS about the task (§9f.4 item 7). */
  deleted: "Deleted",
  removedFromLists: "Removed from my lists",
  removed: "Removed",
  details: "Details",
  whatFirst: "What do you do first?",
  /** The label of the first step of a task. It was "Next action". */
  toDoFirst: "What to do first",
  /** The memory-joggers beside "Add many at once". */
  memoryIdeas: "Ideas to jog your memory",
  /** Ends a defer before its date. It was "Un-snooze". */
  bringBack: "Bring back now",
  looksRight: "Looks right",
  change: "Change",
  doneAlready: "Done already",
  notATask: "Not a task",
  oneAtATime: "One at a time",
  asList: "List",
} as const;

/** A project that is done or stopped, and its open tasks (§9.8.5, task 7122). */
export const FINISHED_WORDS = {
  notFinished: "Not finished",
  seeThem: "See them",
  undo: "Undo",
  reopen: "Reopen project",
  // The view of a project that the member leads. True also when a hidden
  // project above it is the finished one, so it names no reason.
  ledCount: "Open tasks of this project show only on its board.",
  ledRest: "The board holds any open work.",
} as const;

/**
 * The STATE of a task: one word per stored disposition that §9f.4 renames.
 * NEXT is the list that holds the task, My tasks. A label that says where a task is reads these. `skill_my_tasks`
 * holds a copy (`_LIST_WORDS`), and `test_skill_task_lens.py` holds them equal.
 * TRASH holds the word that is true for each task. `dispositionWord` says more
 * when the caller knows the place.
 */
export const DISPOSITION_WORDS = {
  INBOX: VIEW_TITLES.inbox,
  NEXT: VIEW_TITLES.next,
  WAITING: VIEW_TITLES.waiting,
  SOMEDAY: VIEW_TITLES.someday,
  REFERENCE: TASK_WORDS.keptAsNote,
  TRASH: TASK_WORDS.removed,
} as const;

/** The ACT that gives a task that state. A menu that the member picks from reads these. */
export const DISPOSITION_ACTS = {
  ...DISPOSITION_WORDS,
  REFERENCE: TASK_WORDS.keepAsNote,
  TRASH: TASK_WORDS.delete,
} as const;

/**
 * Whose task a state word is for. A board task in TRASH still exists, so only
 * a caller that KNOWS the task is personal says "mine". `placeOf` in
 * `removal.ts` answers it. "unknown" is also the answer for a mixed selection.
 */
export type TaskPlace = "mine" | "board" | "unknown";

/** What a removal of `count` tasks says after the act. One task has no number. */
export function removalReceipt(place: TaskPlace, count = 1): string {
  if (count === 1) return dispositionWord("TRASH", place);
  const items = `${count} items`;
  if (place === "mine") return `${TASK_WORDS.deleted} ${items}`;
  return `${TASK_WORDS.removed} ${items}${place === "board" ? " from my lists" : ""}`;
}

/** The state word for a stored disposition, in any case. Another value stays as it is. */
export function dispositionWord(raw: string, place: TaskPlace = "unknown"): string {
  const id = raw.trim().toUpperCase();
  if (id === "TRASH" && place === "mine") return TASK_WORDS.deleted;
  if (id === "TRASH" && place === "board") return TASK_WORDS.removedFromLists;
  return Object.hasOwn(DISPOSITION_WORDS, id)
    ? DISPOSITION_WORDS[id as keyof typeof DISPOSITION_WORDS]
    : raw;
}

/** The short form for a narrow strip or chip, where "Next" is enough. */
export function shortDispositionWord(raw: string, place: TaskPlace = "unknown"): string {
  const id = raw.trim().toUpperCase();
  if (id === "NEXT") return "Next";
  const word = dispositionWord(id, place);
  return word === id ? id.charAt(0) + id.slice(1).toLowerCase() : word;
}
