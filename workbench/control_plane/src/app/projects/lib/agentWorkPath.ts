/**
 * The Agents view · the work path of one task (WS-MCP AMR-11, task 4229,
 * `agent_coordination.md` §3.12.15).
 *
 * The details dock draws ONE path of the steps of the picked task, from the
 * claim to Live: Claimed, Built, Verified, Reviewed, the pull request, CI, the
 * merge queue, Merged, Released and Live. Each SW-118 handoff of the task
 * stands inline, between the steps, by its time. This file is pure: it reads
 * nothing and draws nothing (fence: `agentWorkPath.test.ts`).
 *
 * ⚠️ It adds no fact and no store. Each step comes from a read that exists:
 * the SW-119 stages on the run, the run itself, the sub-agents and the jobs
 * (SW-116) of `session=`, the SW-59a role of the session and the SW-118
 * handoff lines. A step with no data reads dim, with no time. Released and
 * Live have no data until SW-72 (task 4251).
 *
 * ⚠️ ONE visibility rule. A name comes only from a row of `session=`, which
 * the ONE `seen` text gives. A stage reads every run of the task, so a
 * reviewer under a run that the viewer cannot see gives the stage and no row.
 * Then the step shows its kind ("Reviewed") with no name. A taker or a giver
 * that the map does not name reads "another agent" or "a person".
 *
 * ⚠️ The stage order is the order of the server (`work_stage.STAGES`). This
 * file maps each stage to one step of the path and keeps no second order of
 * the stages.
 */
import { type BatonTone, PERSON_LATE_S, PERSON_STUCK_S } from "./agentBaton";
import {
  A_PERSON,
  type MapChild,
  type MapHandoff,
  type MapJob,
  type MapRun,
  type MapStage,
  type RunRole,
  type WorkStageKey,
} from "./agentMap";
import { utcClock } from "./agentProgram";

/** The steps of the path, in the order that the dock draws them. */
export type PathStepKey =
  | "claimed"
  | "built"
  | "verified"
  | "reviewed"
  | "pr"
  | "ci"
  | "queue"
  | "merged"
  | "released"
  | "live";

/** `done`: it happened. `current`: the work is here now. `todo`: not yet, or the read holds no data. */
export type PathStepStatus = "done" | "current" | "todo";

export interface PathStep {
  key: PathStepKey;
  /** "Claimed", "PR 2971", "CI passed". A fixed word, and a number from a link. */
  label: string;
  status: PathStepStatus;
  /** The model or the name of the agent that did it, from a row of `session=`, or `null`. Untrusted text. */
  who: string | null;
  /** The SW-59a role of the agent, or `null`. */
  role: RunRole | null;
  /** A fixed word of the stage: "claimed", "claimed failed", "running", "in queue" or "skipped". */
  note: string | null;
  /** The ISO time of the step, or `null` when the read gives none. */
  at: string | null;
  /** A link that `safeLink` kept: the pull request, the job or the release. */
  link: string | null;
  /** The AMR-9 tone. `failed` for a failed stage, `late` and `stuck` for a person wait of the current step. */
  tone: BatonTone;
  /** True when the read holds no data for the step yet. It draws dim. */
  noData: boolean;
}

export interface PathHandoff {
  /** The name of the giver, or "another agent". Untrusted text. */
  giver: string;
  /** The name of the taker, "another agent" or "a person". Untrusted text. */
  taker: string;
  at: string | null;
}

export type PathItem = { kind: "step"; step: PathStep } | { kind: "handoff"; handoff: PathHandoff };

export interface WorkPath {
  items: PathItem[];
  /** The step where the work is now, or `null` when no step is left. */
  current: PathStepKey | null;
}

export const WORK_PATH_LABEL = "Work path";
export const ANOTHER_AGENT = "another agent";

export const STEP_WORDS: Record<PathStepKey, string> = {
  claimed: "Claimed",
  built: "Built",
  verified: "Verified",
  reviewed: "Reviewed",
  pr: "PR",
  ci: "CI",
  queue: "Merge queue",
  merged: "Merged",
  released: "Released",
  live: "Live",
};

/**
 * The step of each SW-119 stage when it is the current stage. `audit` and
 * `preview` read "not tracked yet", so they are never on the path. `merge`
 * is the merge queue: the work waits there until a merged reference passes it.
 */
const STEP_OF_STAGE: Record<WorkStageKey, PathStepKey | null> = {
  audit: null,
  build: "built",
  verify: "verified",
  review: "reviewed",
  preview: null,
  ci: "ci",
  merge: "queue",
  release: "released",
  live: "live",
};

/**
 * The words in a sub-agent name that make it a verifier or a reviewer. They
 * mirror `VERIFY_WORD` and `REVIEW_WORD` of `work_stage.py`, so the dock names
 * the record that the stage reads. A word must start the match.
 */
const VERIFY_WORD = /\bverif/i;
const REVIEW_WORD = /\breview/i;

/** "2971" from a pull request link, or "". */
export function pullNumber(link: string | null): string {
  const hit = /\/pull\/(\d+)(?:[/?#]|$)/.exec(link ?? "");
  return hit ? hit[1] : "";
}

/**
 * "13:47" on the day of `nowMs` (UTC), else "28 Nov 13:47". The program strip
 * reads UTC too (`utcClock`). Empty when the time does not parse.
 */
export function stepTime(iso: string | null, nowMs: number): string {
  const clock = utcClock(iso);
  if (!clock) return "";
  const at = new Date(Date.parse(iso as string));
  const now = new Date(nowMs);
  if (at.toISOString().slice(0, 10) === now.toISOString().slice(0, 10)) return clock;
  const month = at.toLocaleString("en-GB", { month: "short", timeZone: "UTC" });
  return `${at.getUTCDate()} ${month} ${clock}`;
}

export interface PathInput {
  run: MapRun;
  /** The session that holds the run: its name and its SW-59a role. */
  holder: { name: string; role: RunRole | null };
  /** The sub-agents of `session=`. Only the rows of the runs of this task count. */
  children: readonly MapChild[];
  /** The jobs of `session=`. Only the rows of the runs of this task count. */
  jobs: readonly MapJob[];
  /** The ids of the runs of this task in the read. The run itself counts always. */
  taskRuns?: ReadonlySet<string>;
  /** The handoff lines of `session=`. Only the lines of this task count. */
  handoffs: readonly MapHandoff[];
  /** The name of a node that the map holds, else `null`. */
  nodeName: (id: string) => string | null;
  personName: (email: string) => string;
  nowMs: number;
}

/** The newest of some rows: the smallest age. A row with no age is the oldest. */
function newest<T extends { age: number | null }>(rows: readonly T[]): T | null {
  let best: T | null = null;
  for (const row of rows) {
    if (best === null || (row.age ?? Infinity) < (best.age ?? Infinity)) best = row;
  }
  return best;
}

/** The time of the start of a run: the read gives its age in seconds. */
function startedAt(run: MapRun, nowMs: number): string | null {
  return run.age === null ? null : new Date(nowMs - run.age * 1000).toISOString();
}

function step(key: PathStepKey, over: Partial<PathStep> = {}): PathStep {
  return {
    key,
    label: STEP_WORDS[key],
    status: "todo",
    who: null,
    role: null,
    note: null,
    at: null,
    link: null,
    tone: "ok",
    noData: false,
    ...over,
  };
}

/**
 * The status, the note, the time and the tone of a stage. A passed or waived
 * stage is done. A failed stage, or a claim that failed, is done with the
 * tone `failed`. A claim (§3.11.7) is done with the note "claimed": an agent
 * said so, and no GitHub record passed it. Any other stage is todo.
 */
function fromStage(stage: MapStage | undefined): Partial<PathStep> {
  if (!stage) return { noData: true };
  const note = stage.detail === "not tracked yet" || stage.detail === "no release record" ? null : stage.detail;
  const noData = stage.state === "pending" && stage.detail === "no release record";
  if (stage.state === "passed" || stage.state === "waived") {
    return { status: "done", at: stage.since, link: stage.link, note };
  }
  if (stage.state === "failed" || stage.detail === "claimed failed") {
    return { status: "done", at: stage.since, link: stage.link, note, tone: "failed" };
  }
  if (stage.detail === "claimed") return { status: "done", at: stage.since, link: stage.link, note };
  const ran = stage.detail === "running" || stage.detail === "in queue" || stage.detail === "run open";
  return { status: "todo", at: ran ? stage.since : null, link: stage.link, note, noData };
}

/** True when an agent record stands behind a claim stage (§3.11.7). Only then can a row name it. */
function claimed(stage: MapStage | undefined): boolean {
  return ["claimed", "claimed failed", "running", "unknown"].includes(stage?.detail ?? "");
}

/** The tone of the current step: a person wait reads late after 4 hours and stuck after 24 hours (AMR-9). */
function waitTone(run: MapRun, nowMs: number): BatonTone {
  if (!run.waiting_on_person) return "ok";
  const at = Date.parse(run.waiting_since ?? "");
  if (Number.isNaN(at)) return "ok";
  const ageS = (nowMs - at) / 1000;
  return ageS >= PERSON_STUCK_S ? "stuck" : ageS >= PERSON_LATE_S ? "late" : "ok";
}

function worseTone(a: BatonTone, b: BatonTone): BatonTone {
  const rank: Record<BatonTone, number> = { ok: 0, late: 1, stuck: 2, failed: 3 };
  return rank[b] > rank[a] ? b : a;
}

/**
 * THE work path of one task. Pure. It returns `null` when the run holds no
 * stages, so an older gateway draws no path.
 */
export function workPath(input: PathInput): WorkPath | null {
  const { run, nowMs } = input;
  if (!run.stages || run.stages.length === 0) return null;
  const stageOf = (key: WorkStageKey) => run.stages?.find((s) => s.stage === key);
  const ours = (runId: string) => runId === run.run_id || (input.taskRuns?.has(runId) ?? false);
  const kids = input.children.filter((c) => ours(c.run_id));
  const jobs = input.jobs.filter((j) => ours(j.run_id));

  /**
   * The agent that the read names for a claim stage, or `null`. A record that
   * the viewer cannot see has no row, so it gives `null`. A sub-agent holds no
   * SW-59a role, so the step names no role.
   */
  const named = (word: RegExp, kind: MapJob["kind"] | null): Pick<PathStep, "who"> => {
    const sub = newest(kids.filter((c) => word.test(c.name)));
    const job = kind ? newest(jobs.filter((j) => j.kind === kind)) : null;
    const pick = newest([sub, job].filter((r): r is MapChild | MapJob => r !== null));
    if (!pick) return { who: null };
    return { who: "model" in pick ? pick.model || pick.name : pick.name };
  };

  const build = stageOf("build");
  const merge = stageOf("merge");
  const merged = merge?.state === "passed";
  const prLink = build?.state === "passed" ? build.link : null;
  const queueJob = newest(jobs.filter((j) => j.kind === "merge_queue"));

  const steps: PathStep[] = [
    step("claimed", {
      status: "done",
      at: startedAt(run, nowMs),
      who: input.holder.name,
      role: input.holder.role,
    }),
    step("built", { ...fromStage(build), link: null }),
    step("verified", { ...fromStage(stageOf("verify")), ...(claimed(stageOf("verify")) ? named(VERIFY_WORD, null) : {}) }),
    step("reviewed", { ...fromStage(stageOf("review")), ...(claimed(stageOf("review")) ? named(REVIEW_WORD, "review") : {}) }),
    step("pr", {
      label: prLink && pullNumber(prLink) ? `PR ${pullNumber(prLink)}` : STEP_WORDS.pr,
      status: prLink ? "done" : "todo",
      at: prLink ? build?.since ?? null : null,
      link: prLink,
    }),
    step("ci", ciStep(stageOf("ci"))),
  ];
  // The server folds the merge queue into `merge`. After the merge, only a
  // queue job of the read tells that the work went through the queue. With
  // none, the path draws no queue step, so it never claims one.
  if (!merged) steps.push(step("queue", fromStage(merge)));
  else if (queueJob) {
    steps.push(step("queue", { status: "done", at: queueJob.last_at, link: queueJob.link, who: queueJob.name }));
  }
  steps.push(step("merged", merged ? fromStage(merge) : { noData: !merge }));
  steps.push(step("released", fromStage(stageOf("release"))));
  steps.push(step("live", fromStage(stageOf("live"))));

  const current = run.stage ? STEP_OF_STAGE[run.stage] : null;
  for (const s of steps) {
    if (s.key !== current) continue;
    s.status = "current";
    s.noData = false;
    s.tone = worseTone(s.tone, waitTone(run, nowMs));
  }
  return { items: placeHandoffs(steps, handoffsOf(input)), current: steps.some((s) => s.key === current) ? current : null };
}

/** "CI passed", "CI failed", or "CI" with the note of the stage. */
function ciStep(stage: MapStage | undefined): Partial<PathStep> {
  const base = fromStage(stage);
  const label =
    stage?.state === "passed" ? "CI passed" : stage?.state === "failed" ? "CI failed" : STEP_WORDS.ci;
  return { ...base, label };
}

/** The handoffs of the task, oldest first. A name that the map does not hold reads "another agent". */
function handoffsOf(input: PathInput): PathHandoff[] {
  return input.handoffs
    .filter((h) => h.task_id !== null && h.task_id === input.run.task_id)
    .map((h) => ({
      giver: input.nodeName(h.from) ?? ANOTHER_AGENT,
      taker:
        h.taker === "person"
          ? (h.person ? input.personName(h.person).trim() : "") || A_PERSON
          : (h.to ? input.nodeName(h.to) : null) ?? ANOTHER_AGENT,
      at: h.at,
    }))
    .sort((a, b) => (Date.parse(a.at ?? "") || 0) - (Date.parse(b.at ?? "") || 0));
}

/**
 * The steps with each handoff inline: after the last step whose time is not
 * later than the handoff. A handoff before every timed step goes first.
 */
export function placeHandoffs(steps: readonly PathStep[], handoffs: readonly PathHandoff[]): PathItem[] {
  const after = new Map<number, PathHandoff[]>();
  for (const h of handoffs) {
    const at = Date.parse(h.at ?? "");
    let slot = -1;
    steps.forEach((s, i) => {
      const t = Date.parse(s.at ?? "");
      if (!Number.isNaN(t) && !Number.isNaN(at) && t <= at) slot = i;
    });
    after.set(slot, [...(after.get(slot) ?? []), h]);
  }
  const items: PathItem[] = (after.get(-1) ?? []).map((handoff) => ({ kind: "handoff", handoff }));
  steps.forEach((s, i) => {
    items.push({ kind: "step", step: s });
    for (const handoff of after.get(i) ?? []) items.push({ kind: "handoff", handoff });
  });
  return items;
}

/** "Verified (Sonnet 5.5, claimed) 13:47": the words of one step, for a reader. */
export function stepWords(s: PathStep, nowMs: number): string {
  const inner = [s.who, s.note].filter(Boolean).join(", ");
  const when = stepTime(s.at, nowMs);
  const state = s.status === "current" ? "now" : s.noData ? "no data yet" : s.status === "todo" ? "not yet" : "";
  return [`${s.label}${inner ? ` (${inner})` : ""}`, when, state].filter(Boolean).join(" · ");
}

/** "Handed from builder-1 to a person 14:02". */
export function handoffWords(h: PathHandoff, nowMs: number): string {
  const when = stepTime(h.at, nowMs);
  return `Handed from ${h.giver} to ${h.taker}${when ? ` · ${when}` : ""}`;
}
