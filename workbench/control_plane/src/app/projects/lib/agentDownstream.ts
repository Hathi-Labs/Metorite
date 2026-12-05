/**
 * The Agents view · the downstream work of each agent (WS-MCP AMR-6, task
 * 4205, `agent_coordination.md` §3.12.14).
 *
 * An agent card unfolds to its children: its sub-agents (SW-110) and its
 * external jobs (SW-116). A job is a GitHub Actions run, a local CI run, the
 * merge queue, a review, a release or an account switch (FLEET-9). This file holds the pure rules: the job
 * words, the safe link, the cap of 8, the 1-hour fold and the job words of
 * the foot summary (`downWords` in `agentLenses.ts` joins them to the sub-agents).
 * The order of the rows is `downRows` in `agentLenses.ts`, beside `subRows`,
 * so one rank orders both. It draws nothing and reads nothing (fence:
 * `agentDownstream.test.ts`).
 *
 * ⚠️ It adds no colour. A job state maps to a lens state, so a job row draws
 * the same square and the same chip as a sub-agent row (`statusAccent.ts`).
 *
 * ⚠️ The job name and the link are untrusted text. A view draws the name as
 * text, and it draws a link only when `safeLink` keeps it.
 */
// Types only: `agentLenses.ts` and `agentMap.ts` import this file, so it imports neither at run time.
import type { LensState, SubRow } from "./agentLenses";

/** SW-116: the kinds of a job (`job_kind`). FLEET-9 adds `account_switch`: a switch of the account of a machine. */
export type JobKind = "github_action" | "ci_local" | "merge_queue" | "release" | "review" | "account_switch";
export const JOB_KINDS: readonly JobKind[] = ["github_action", "ci_local", "merge_queue", "release", "review", "account_switch"];

/**
 * SW-116: the four states of a job, and `unknown` for a job that its parent
 * ended first. `open`: an open job of a read that is not the tree. That read
 * cannot tell a queued job from a running one, so only a tree row says
 * Running or Queued.
 */
export type JobState = "queued" | "running" | "open" | "passed" | "failed" | "unknown";
export const JOB_STATES: readonly JobState[] = ["queued", "running", "open", "passed", "failed", "unknown"];

export const JOB_KIND_WORDS: Record<JobKind, string> = {
  github_action: "GitHub Actions",
  ci_local: "Local CI",
  merge_queue: "Merge queue",
  release: "Release",
  review: "Review",
  account_switch: "Account switch",
};

export const JOB_KIND_ICONS: Record<JobKind, string> = {
  github_action: "Workflow",
  ci_local: "SquareTerminal",
  merge_queue: "GitMerge",
  release: "Rocket",
  review: "ScanEye",
  account_switch: "ArrowLeftRight",
};

export const JOB_STATE_WORDS: Record<JobState, string> = {
  queued: "Queued",
  running: "Running",
  open: "Open",
  passed: "Passed",
  failed: "Failed",
  unknown: "Unknown",
};

/** Each job state is one lens state, so the order, the square and the chip are those of a sub-agent. */
export const JOB_LENS_STATE: Record<JobState, LensState> = {
  queued: "waiting",
  running: "working",
  open: "working",
  passed: "done",
  failed: "failed",
  unknown: "idle",
};

/** A finished job folds after this many ms (`MAP_TREE_JOB_FOLD_S` of the tree read). */
export const JOB_FOLD_AFTER_MS = 60 * 60 * 1000;

/** The most children that a card shows. The rest read "+N more". `SUB_ROWS_MAX` of AMR-4 is the same 8. */
export const DOWN_ROWS_MAX = 8;

/** AMR-6. The name of a job that reported no name. */
export const JOB_UNNAMED = "Job";

/** The icon of the job part of a count. */
export const JOB_ICON = "Workflow";

/** One external job, as the graph, the dock and the phone draw it. The name is untrusted text. */
export interface JobRow {
  id: string;
  name: string;
  job: JobKind;
  jobState: JobState;
  /** The lens state of `jobState` (`JOB_LENS_STATE`). */
  state: LensState;
  /** A link that `safeLink` kept, or `null`. */
  link: string | null;
  /** Seconds since it started. */
  age: number | null;
  /** Its last event, or its end. The 1-hour fold reads it. */
  lastAt: string | null;
}

/** One child of a card: a sub-agent or a job. */
export type DownRow = SubRow | JobRow;

export const isJobRow = (row: DownRow): row is JobRow => "job" in row;

/** The kind of a job, or `null` for a word that is not one of the six. */
export function jobKindOf(value: string): JobKind | null {
  return (JOB_KINDS as readonly string[]).includes(value) ? (value as JobKind) : null;
}

/**
 * The state of a job from the words of a read. The tree read (`from` is
 * `tree`) says `queued`, `working`, `completed`, `failed` or `unknown`. The
 * plain map and `session=` say `working` for each open job, queued or not, so
 * there an open job is `open`. Any other word is `unknown`.
 */
export function jobStateOf(value: string, from: "tree" | "read"): JobState {
  switch (value) {
    case "queued":
      return from === "tree" ? "queued" : "open";
    case "working":
    case "running":
    case "in_progress":
      return from === "tree" ? "running" : "open";
    case "completed":
    case "passed":
      return "passed";
    case "failed":
      return "failed";
    default:
      return "unknown";
  }
}

/**
 * A link that a view may draw: http or https only, with no user name and no
 * password. Any other value is `null`, so a `javascript:` or `data:` link
 * never reaches an `href`.
 */
export function safeLink(raw: unknown): string | null {
  if (typeof raw !== "string" || !raw.trim()) return null;
  let url: URL;
  try {
    url = new URL(raw.trim());
  } catch {
    return null;
  }
  if (url.protocol !== "https:" && url.protocol !== "http:") return null;
  if (url.username || url.password) return null;
  return url.href;
}

/** True when a finished job ended more than `JOB_FOLD_AFTER_MS` before `nowMs`. An open job never folds. */
export function jobFolded(row: Pick<JobRow, "jobState" | "lastAt">, nowMs: number): boolean {
  if (row.jobState === "queued" || row.jobState === "running" || row.jobState === "open") return false;
  const at = Date.parse(row.lastAt ?? "");
  return !Number.isNaN(at) && nowMs - at > JOB_FOLD_AFTER_MS;
}

/**
 * At most `max` rows of a card, and how many more it holds. `extra` counts
 * the children that the read did not send.
 */
export function capRows<T>(rows: readonly T[], extra = 0, max = DOWN_ROWS_MAX): { shown: T[]; more: number } {
  const shown = rows.slice(0, max);
  return { shown, more: rows.length - shown.length + Math.max(extra, 0) };
}

/**
 * The job counts that a card says. `running` and `queued` come from the tree
 * rows. `open` counts the open jobs that cannot tell a queued job from a
 * running one: those of the summary counts, and the `open` rows of a read.
 */
export interface JobTally {
  running: number;
  queued: number;
  open: number;
  failed: number;
}

export const NO_JOBS: JobTally = { running: 0, queued: 0, open: 0, failed: 0 };

/** How many jobs of a tally are open: running, queued, or open with no split. */
export const openJobs = (t: JobTally): number => t.running + t.queued + t.open;

/** The tally of some job rows. A queued or an open job never counts as running. */
export function tallyRows(rows: readonly Pick<JobRow, "jobState">[]): JobTally {
  return {
    running: rows.filter((r) => r.jobState === "running").length,
    queued: rows.filter((r) => r.jobState === "queued").length,
    open: rows.filter((r) => r.jobState === "open").length,
    failed: rows.filter((r) => r.jobState === "failed").length,
  };
}

const plural = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;

/**
 * "1 job running · 1 queued · 1 failed", "2 jobs open", "2 jobs failed", or ""
 * with no open or failed job. The first part names the jobs.
 */
export function jobWords(jobs: JobTally): string {
  const parts: [number, string][] = [
    [jobs.running, "running"],
    [jobs.queued, "queued"],
    [jobs.open, "open"],
    [jobs.failed, "failed"],
  ];
  return parts
    .filter(([n]) => n > 0)
    .map(([n, word], i) => (i === 0 ? `${plural(n, "job", "jobs")} ${word}` : `${n} ${word}`))
    .join(" · ");
}

/** A word in a form to compare: lower case, with no space, dash or underscore. */
const bare = (word: string): string => word.toLowerCase().replace(/[\s_-]+/g, "");

/**
 * The title of one job: the plain word of its kind, then its own name when it
 * has one that is not the kind again. "GitHub Actions · pr-check", or "Review"
 * for a job named `review`. The name is untrusted text, drawn as text.
 */
export function jobTitle(row: Pick<JobRow, "name" | "job">): string {
  const plain = JOB_KIND_WORDS[row.job];
  const name = row.name.trim();
  const same = !name || name === JOB_UNNAMED || bare(name) === bare(row.job) || bare(name) === bare(plain);
  return same ? plain : `${plain} · ${name}`;
}

/** "GitHub Actions · pr-check · Running · 4m ago": the words of one job row, for a reader and a title. */
export function jobRowWords(row: Pick<JobRow, "name" | "job" | "jobState">, when = ""): string {
  return [jobTitle(row), JOB_STATE_WORDS[row.jobState], when].filter(Boolean).join(" · ");
}

/**
 * The jobs of the `session=` read, with the state of the tree row when the
 * tree holds the job. `session=` says `open` for each open job, and the tree
 * says `queued` or `running`. So an open job takes the open state of the tree
 * row. With no tree row, it stays `open`. An ended state of the read wins,
 * because it is newer and final.
 */
export function reconcileJobs(read: readonly JobRow[], tree: readonly JobRow[]): JobRow[] {
  const byId = new Map(tree.map((j) => [j.id, j]));
  return read.map((r) => {
    const t = byId.get(r.id);
    if (!t || r.jobState !== "open" || (t.jobState !== "queued" && t.jobState !== "running")) return r;
    return { ...r, jobState: t.jobState, state: t.state };
  });
}
