/**
 * Projects · the triage verdict on the Triage rail (WS-SF SF-4, task 4310).
 *
 * Spec: `project-docs/specs/software_factory.md` §3.3, §3.4 and §3.4.1.
 *
 * `readVerdicts` reads the stored verdicts through `GET
 * /projects/intake/verdicts` (SF-4d, task 4649). The route reads
 * `pm_alignment_findings` (SF-3b). It is dark: with `TRIAGE_VERDICT_ORGS` off,
 * it answers no rows, so the rail looks and acts as it did before SF-4. SF-4d
 * replaced the stub body of `readVerdicts`. It added the row type, its map
 * (`verdictOfRow`) and the fail-open wrapper (`verdictsOrNone`). The rules of what the rail draws did not change.
 *
 * A verdict carries ids and a short reason only, never task text (D12). The
 * verdict suggests, and a member acts (D-PC-13, D237.3).
 *
 * Pure functions, plus one small store: the undone pairs, in localStorage
 * under `cc-triage-undone:<project id>`. Every storage access is in a
 * try/catch and fails open: with no storage, nothing is remembered, and the
 * rail still works.
 */

import { intakeApi } from "./api";

/** The three answers of the SF-3 check. */
export type VerdictKind = "duplicate_of" | "related_to" | "new";

/** One verdict, as the rail uses it. */
export interface TriageVerdict {
  /** The intake item the verdict is about. */
  task_id: string;
  verdict: VerdictKind;
  /** The candidate: the known bug, or the related task. */
  target_task_id?: string;
  /** A short reason. Never the text of a task. */
  reason: string;
  /** For `new`: where to file it. */
  suggested?: { project_id?: string; epic_id?: string; rung?: number };
}

/** One row of `GET /projects/intake/verdicts`, as the gateway sends it. */
export interface TriageVerdictRow {
  task_id: string;
  verdict: VerdictKind;
  target_task_id: string | null;
  reason: string | null;
  suggested: {
    project_id: string | null;
    epic_id: string | null;
    rung: number | null;
  } | null;
}

/** The one read the rail calls. A test or a capture rig passes its own. */
export type ReadVerdicts = (projectId: string) => Promise<TriageVerdict[]>;

/** A route row in the rail's shape. A null field is absent, and a null reason is "". */
export function verdictOfRow(row: TriageVerdictRow): TriageVerdict {
  const out: TriageVerdict = { task_id: row.task_id, verdict: row.verdict, reason: row.reason ?? "" };
  if (row.target_task_id) out.target_task_id = row.target_task_id;
  const s = row.suggested;
  if (s) {
    const suggested: NonNullable<TriageVerdict["suggested"]> = {};
    if (s.project_id) suggested.project_id = s.project_id;
    if (s.epic_id) suggested.epic_id = s.epic_id;
    if (typeof s.rung === "number") suggested.rung = s.rung;
    if (Object.keys(suggested).length) out.suggested = suggested;
  }
  return out;
}

/**
 * The verdicts of the items of one project (SF-4d). A failed read throws,
 * and the rail then draws no verdict line, as it did before SF-4.
 */
export const readVerdicts: ReadVerdicts = async (projectId) => {
  const res = await intakeApi.verdicts(projectId);
  return (res?.rows ?? []).map(verdictOfRow);
};

/**
 * The rows of *read*, or no rows when the read fails. The rail calls the read
 * through this, so a failed route draws what the rail drew before SF-4.
 */
export async function verdictsOrNone(
  read: ReadVerdicts,
  projectId: string
): Promise<TriageVerdict[]> {
  try {
    return await read(projectId);
  } catch {
    return [];
  }
}

// ── The undone pairs ───────────────────────────────────────────────────────

/** An attach that a member undid: this item, onto this known bug. */
export interface UndonePair {
  projectId: string;
  taskId: string;
  targetId: string;
}

/** The part of `Storage` that the store uses, so a test can pass a map. */
export interface PairStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

/** The one key of the undone pairs of a project. */
export function undoneKey(projectId: string): string {
  return `cc-triage-undone:${projectId}`;
}

function pairId(pair: Pick<UndonePair, "taskId" | "targetId">): string {
  return `${pair.taskId}>${pair.targetId}`;
}

function browserStore(): PairStore | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

function readPairs(projectId: string, store: PairStore | null): string[] {
  if (!store) return [];
  try {
    const raw = store.getItem(undoneKey(projectId));
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.filter((v): v is string => typeof v === "string") : [];
  } catch {
    return [];
  }
}

/** Remember an undone attach, so the same pair is never suggested again. */
export function rememberUndone(pair: UndonePair, store: PairStore | null = browserStore()): void {
  if (!store) return;
  try {
    const known = readPairs(pair.projectId, store);
    const id = pairId(pair);
    if (known.includes(id)) return;
    store.setItem(undoneKey(pair.projectId), JSON.stringify([...known, id]));
  } catch {
    // Fail open: a full or locked store forgets the pair, and nothing breaks.
  }
}

/** True when a member undid this attach before. */
export function isUndone(pair: UndonePair, store: PairStore | null = browserStore()): boolean {
  return readPairs(pair.projectId, store).includes(pairId(pair));
}

// ── What the rail draws ────────────────────────────────────────────────────

/**
 * The verdict to show for each item, by item id.
 *
 * A verdict shows when its item is in the queue, the member did not dismiss
 * it in this view, and its pair was not undone. A verdict that names the item
 * itself as its candidate is dropped. With no verdict rows, the map is empty
 * and the rail draws what it drew before SF-4.
 */
export function shownVerdicts(
  projectId: string,
  itemIds: readonly string[],
  verdicts: readonly TriageVerdict[],
  dismissed: ReadonlySet<string>,
  store: PairStore | null = browserStore()
): Map<string, TriageVerdict> {
  const queued = new Set(itemIds);
  const out = new Map<string, TriageVerdict>();
  for (const verdict of verdicts) {
    if (!queued.has(verdict.task_id) || dismissed.has(verdict.task_id)) continue;
    const target = verdict.target_task_id;
    if (target === verdict.task_id) continue;
    if (target && isUndone({ projectId, taskId: verdict.task_id, targetId: target }, store)) {
      continue;
    }
    // The last row of an item wins, so a newer verdict replaces an older one.
    out.set(verdict.task_id, verdict);
  }
  return out;
}

/** The one-click act of a verdict, or why it has none. */
export type PrimaryAct =
  | { kind: "attach"; targetId: string }
  | { kind: "accept_new" }
  | { kind: "none"; why: string };

/** The words beside a disabled Accept on a related task. */
export const RELATED_NOTE =
  "A related task is a suggestion. Open it, then rule on this item.";

/**
 * The primary act of a verdict.
 *
 * - `duplicate_of` attaches the item to the known bug.
 * - `new` accepts the item into the default lane of this project. No route
 *   takes a project, an epic and a rung in one call, so the suggestion shows
 *   as words only.
 * - `related_to` has no act: it is a suggestion for the member.
 */
export function primaryAct(verdict: TriageVerdict): PrimaryAct {
  if (verdict.verdict === "duplicate_of") {
    return verdict.target_task_id
      ? { kind: "attach", targetId: verdict.target_task_id }
      : { kind: "none", why: "This verdict names no known bug." };
  }
  if (verdict.verdict === "new") return { kind: "accept_new" };
  return { kind: "none", why: RELATED_NOTE };
}

/**
 * The verdict word, and its tone in the shared `Badge` vocabulary. A verdict kind is a status, so
 * each tone is FIXED and none is `primary`: the accent of a member never moves a status hue
 * (`AGENTS.md` rule 4). The links and the primary button of the line may follow the accent.
 */
export function verdictLabel(kind: VerdictKind): {
  word: string;
  tone: "warning" | "info" | "neutral";
} {
  if (kind === "duplicate_of") return { word: "Duplicate", tone: "warning" };
  if (kind === "related_to") return { word: "Related", tone: "info" };
  return { word: "New bug", tone: "neutral" };
}

/** "Reported 3 times". The one report count, of the reports the reader can open. */
export function reportedLine(count: number): string {
  return count === 1 ? "Reported once" : `Reported ${count} times`;
}

/** "2 reports" beside a known bug: its CURRENT count, before this attach. */
export function reportsLine(count: number): string {
  return count === 1 ? "1 report" : `${count} reports`;
}

/** "#12 Login fails". A task with no number shows its title alone. */
export function candidateLabel(number: number | null | undefined, title: string): string {
  return number === null || number === undefined ? title : `#${number} ${title}`;
}

/**
 * "Suggested: Payments > Checkout bugs". Each part shows only when the
 * member can read it, so the line never shows an id. Null when neither reads.
 */
export function suggestedPlace(
  projectName: string | null | undefined,
  epicTitle: string | null | undefined
): string | null {
  const parts = [projectName, epicTitle].filter((p): p is string => !!p);
  return parts.length ? `Suggested: ${parts.join(" > ")}` : null;
}

/** The rung chip of a `new` verdict, or null when the verdict names none. */
export function rungChip(
  verdict: TriageVerdict
): { word: string; tone: "destructive" | "neutral" } | null {
  const rung = verdict.suggested?.rung;
  if (verdict.verdict !== "new" || rung === undefined || rung === null) return null;
  // Rung 0 is a leak, data loss or a broken live feature (D211): the danger tone.
  return { word: `Rung ${rung}`, tone: rung === 0 ? "destructive" : "neutral" };
}
