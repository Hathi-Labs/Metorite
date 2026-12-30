/**
 * A finished project and the lists of its people
 * (`project_management_app.md` §9.8.5, task 7122).
 *
 * When a project is done or stopped, the server leaves its open tasks out of
 * each member's lists. This file holds what the app SAYS about it, and the
 * one refresh of the lists after the run state moved. No screen types one of
 * these sentences itself. The labels are in `viewTitles.ts`.
 *
 * Pure but for the two registers, so `finishedProject.test.ts` runs each rule.
 */
import { FINISHED_WORDS } from "@/app/tasks/lib/viewTitles";

/** The run states that finish a project. Mirrors `core.FINISHED_STATES`. */
export const FINISHED_STATES: readonly string[] = ["done", "stopped"];

export function isFinished(state: string | null | undefined): boolean {
  return FINISHED_STATES.includes(state ?? "");
}

/** What `PATCH /projects/nodes/{id}` adds when the project became finished. */
export interface FinishedAct {
  /** Open tasks that this member can see and that left the lists. */
  open_tasks: number;
  previous_status: string | null;
}

/** What an add, a move or an organize adds when its project is finished. */
export interface FinishedHome {
  /** Null when the member cannot see the project. */
  name: string | null;
  /** Null when `name` is not finished itself: a parent that is hidden is. */
  state: string | null;
  /** The finished projects to reopen. Empty when one is hidden. */
  reopen: string[];
}

const word = (state: string) => (state === "stopped" ? "stopped" : "done");

/** "Website redesign is done. 3 open tasks left people's lists." */
export function finishedReceipt(name: string, state: string, openTasks: number): string {
  const act = `${name} is ${word(state)}.`;
  if (openTasks < 1) return act;
  return `${act} ${openTasks} open ${openTasks === 1 ? "task" : "tasks"} left people's lists.`;
}

/**
 * The one message after an add. It is true for each member and not only for
 * the one who adds: the task is on nobody's list until the project reopens.
 */
export function addedNotice(home: FinishedHome, count = 1): string {
  // Do not say that the project is done, because it is not. Say no more: the
  // reason is a project that this member cannot see.
  if (!home.state) {
    return `${count === 1 ? "This task shows" : "These tasks show"} only in ${home.name ?? "its project"}.`;
  }
  const what = count === 1 ? "this task shows" : "these tasks show";
  return `${home.name ?? "This project"} is ${word(home.state)}, so ${what} only there.`;
}

/** How many tasks an answer is about: the steps, the move, or the one task. */
function taskCount(answer: { created?: unknown; moved?: unknown; subtasks_moved?: unknown }): number {
  if (Array.isArray(answer.created)) return answer.created.length;
  if (typeof answer.moved !== "number") return 1;
  return answer.moved + (typeof answer.subtasks_moved === "number" ? answer.subtasks_moved : 0);
}

/**
 * The finished project that a node sits in, or null. The nearest one wins.
 * `path` is the root first and the node last. A state is read off each step
 * and not off `effectiveState`, where a pause of a parent hides a done child.
 */
export function finishedOnPath<T extends { status?: string | null }>(path: readonly T[]): T | null {
  return [...path].reverse().find((node) => isFinished(node.status)) ?? null;
}

/**
 * The quiet line above the open work of a finished project. `open` is
 * true when a task on the screen is open, else there is no line. `node` is the selected project.
 */
export function notFinishedLine(
  finished: { id: string; name: string; status?: string | null } | null,
  node: { id: string } | null,
  open: boolean,
): string | null {
  if (!finished || !node || !open) return null;
  const who = finished.id === node.id ? "This project" : finished.name;
  return `${FINISHED_WORDS.notFinished}. ${who} is ${word(finished.status ?? "")}, so open work shows only here.`;
}

// ── The add message ─────────────────────────────────────────────────────────

type HomeListener = (home: FinishedHome, count: number) => void;
const homeListeners = new Set<HomeListener>();

export function onFinishedHome(listener: HomeListener): () => void {
  homeListeners.add(listener);
  return () => void homeListeners.delete(listener);
}

/** Say that `answer` put a task in a finished project. Silent for any other. */
export function announceFinishedHome<T>(answer: T): T {
  const body = answer as ({ finished_project?: FinishedHome } & Parameters<typeof taskCount>[0]) | null;
  const home = body?.finished_project;
  if (home) for (const tell of homeListeners) tell(home, taskCount(body));
  return answer;
}

// ── The one refresh ─────────────────────────────────────────────────────────

/** The part of the task store that the refresh uses. */
export interface TaskLists {
  selectedView: string;
  reloadItems: () => Promise<void>;
  loadDone: () => Promise<void>;
  /** The two sidebar counts of the same work: my Areas, and projects I lead. */
  loadAreas: () => Promise<void>;
  loadLedProjects: () => Promise<void>;
}

const stateListeners = new Set<() => void>();

/** Run `listener` after a project was finished, reopened or undone. */
export function onRunStateChange(listener: () => void): () => void {
  stateListeners.add(listener);
  return () => void stateListeners.delete(listener);
}

/**
 * Read every list again after the run state of a project moved. The act, its
 * Undo and a reopen all call it, so no list needs a reload of the page.
 *
 * `projectsApi` drops the cached reads of the app and of the feed with each
 * write (`PROJECTS_CACHE`). The task store and the page hold rows of their
 * own, so they read again here.
 */
export async function runStateChanged(
  store: () => Promise<TaskLists> = async () =>
    (await import("@/app/tasks/lib/taskStore")).useTaskStore.getState(),
): Promise<void> {
  for (const tell of stateListeners) tell();
  const lists = await store();
  await Promise.all([lists.reloadItems(), lists.loadAreas(), lists.loadLedProjects()]);
  if (lists.selectedView === "done") await lists.loadDone();
}

/**
 * Reopen each finished project on the path of a task, then read the lists
 * again. The refresh also runs after a failure, because one of them can be
 * open by then.
 */
export async function reopenProjects(
  ids: readonly string[],
  reopen: (id: string) => Promise<unknown>,
  refresh: () => Promise<void> = runStateChanged,
): Promise<void> {
  try {
    for (const id of ids) await reopen(id);
  } finally {
    await refresh();
  }
}
