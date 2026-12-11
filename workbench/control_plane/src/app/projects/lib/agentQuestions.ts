/**
 * Projects · Questions for me — the rules of the list (WS-55 EA-18b).
 *
 * Spec: `project-docs/specs/external_agent_access.md` §12.8 (D-EA-14).
 *
 * The server decides every row, every count and who may answer
 * (`routes/projects/agent_questions.py`). This module reads the wire
 * defensively and says how the list words what the server sent. It computes
 * no rule of its own: not who sees a question, not who answers it, and not if
 * a row is a typed archive request (`question.kind` is the server's).
 *
 * ⚠️ **One list, three doors.** The pane, the My Day card and the Approvals
 * tab (EA-18c) read this one route. No door keeps a copy.
 *
 * Fence: `agentQuestions.test.ts`.
 */
import {
  ARCHIVE_REQUEST_KIND,
  ASK_AGAIN_TEXT,
  type AgentActivity,
  type AgentImage,
  type AgentOption,
} from "./agentRuns";

/** The sidebar entry, as `?app=questions` opens it. */
export const QUESTIONS_APP_ID = "questions";
export const QUESTIONS_LABEL = "Questions";
export const QUESTIONS_NOTE = "Agent questions that wait on you";

/** How often the list is read again while the page is open (spec §12.8). */
export const QUESTIONS_POLL_MS = 60_000;

/** How long "Answered by <name>" stays before the list reads again. */
export const ANSWERED_HOLD_MS = 1_500;

/** The largest page the route serves. The list asks for all of it. */
export const QUESTIONS_LIMIT = 200;

export type QuestionScope = "mine" | "everyone";
export type QuestionSort = "oldest" | "newest";
/**
 * SW-121e. `stand_in`: the reader answers for the addressee, who chose them
 * (`agent_coordination.md` §5.13.8, Q24d). An older gateway never sends it.
 */
export type QuestionWhy = "asked_you" | "stand_in" | "created" | "assigned" | "my_agent";
export type QuestionKind = "question" | "archive_request";

/** A step of the project path, from the root to the leaf. */
export interface PathStep {
  id: string;
  name: string;
}

export interface QuestionBody {
  kind: QuestionKind;
  body: string | null;
  options: AgentOption[];
  allow_multiple: boolean;
  /** A typed archive request only: when it expires. The card draws the expired state from it. */
  expires_at?: string | null;
  /** CIV-14b. The images that the agent put on the question. Absent when it put none. */
  attachments?: AgentImage[];
}

/**
 * Task 3911. A person of a row: the member that the run acts for, or the member
 * that the question names in `for`. The wire carries the name only, never the
 * address. `name` is null when the directory holds no name.
 */
export interface RowPerson {
  name: string | null;
  is_you: boolean;
}

/** One row of `GET /projects/agent-questions`. */
export interface QuestionRow {
  run_id: string;
  activity_id: string;
  task_id: string;
  task_number: number | null;
  task_title: string;
  agent_name: string | null;
  /**
   * Task 4071. The label of the run's session, such as `lane-devx`. Many lanes
   * on one box share a client, so the label tells them apart. Text that a
   * client sent: draw it as text. An older gateway sends no key.
   */
  agent_label?: string | null;
  client_via: string | null;
  /** Task 3911. The member that the run acts for. An older gateway sends no key. */
  run_member?: RowPerson | null;
  /** Task 3911. The member that the question names in `for`, or null with no `for`. */
  addressee?: RowPerson | null;
  asked_at: string | null;
  run_started_at: string | null;
  project_path: PathStep[];
  question: QuestionBody;
  can_answer: boolean;
  why: QuestionWhy | null;
  /**
   * SW-121e3. The server says nobody can answer this question. Present only
   * with `AGENT_ANSWER_ADDRESSEE_ORGS` on for the org, so an older gateway
   * and a flag-off org send no key. The card reads the key and decides no rule.
   */
  addressee_gone?: boolean;
}

export interface QuestionsPage {
  rows: QuestionRow[];
  counts: { mine: number; everyone: number | null };
  total: number;
  offset: number;
  limit: number;
  capped: boolean;
}

const WHY_VALUES: readonly string[] = ["asked_you", "stand_in", "created", "assigned", "my_agent"];

function isRow(value: unknown): value is QuestionRow {
  const row = value as Partial<QuestionRow> | null;
  return Boolean(
    row &&
      typeof row.run_id === "string" &&
      typeof row.activity_id === "string" &&
      typeof row.task_id === "string" &&
      row.question &&
      typeof row.question === "object",
  );
}

function person(raw: unknown): RowPerson | null {
  if (!raw || typeof raw !== "object") return null;
  const p = raw as Partial<RowPerson>;
  const name = typeof p.name === "string" && p.name.trim() ? p.name.trim() : null;
  return { name, is_you: p.is_you === true };
}

function row(raw: QuestionRow): QuestionRow {
  const q = raw.question as Partial<QuestionBody>;
  return {
    ...raw,
    run_member: person(raw.run_member),
    addressee: person(raw.addressee),
    task_title: typeof raw.task_title === "string" ? raw.task_title : "",
    project_path: Array.isArray(raw.project_path)
      ? raw.project_path.filter((s) => s && typeof s.id === "string")
      : [],
    question: {
      kind: q.kind === "archive_request" ? "archive_request" : "question",
      body: typeof q.body === "string" ? q.body : null,
      options: Array.isArray(q.options) ? q.options : [],
      allow_multiple: q.allow_multiple === true,
      ...(typeof q.expires_at === "string" ? { expires_at: q.expires_at } : {}),
      ...(Array.isArray(q.attachments) ? { attachments: q.attachments } : {}),
    },
    can_answer: raw.can_answer === true,
    why: WHY_VALUES.includes(String(raw.why)) ? (raw.why as QuestionWhy) : null,
  };
}

/** Read the route's answer defensively. A shape it cannot read is an empty page. */
export function questionsPage(raw: unknown): QuestionsPage {
  const body = (raw && typeof raw === "object" ? raw : {}) as Partial<QuestionsPage>;
  const rows = Array.isArray(body.rows) ? body.rows.filter(isRow).map(row) : [];
  const counts = (body.counts ?? {}) as Partial<QuestionsPage["counts"]>;
  const everyone = counts.everyone;
  return {
    rows,
    counts: {
      mine: typeof counts.mine === "number" && Number.isFinite(counts.mine) ? counts.mine : 0,
      everyone: typeof everyone === "number" && Number.isFinite(everyone) ? everyone : null,
    },
    total: typeof body.total === "number" ? body.total : rows.length,
    offset: typeof body.offset === "number" ? body.offset : 0,
    limit: typeof body.limit === "number" ? body.limit : QUESTIONS_LIMIT,
    capped: body.capped === true,
  };
}

/** The query of one read. No organization and no address: the session owns both. */
export function questionsQuery(opts: {
  scope?: QuestionScope;
  project?: string | null;
  sort?: QuestionSort;
  limit?: number;
}): string {
  const q = new URLSearchParams();
  q.set("scope", opts.scope ?? "mine");
  if (opts.project) q.set("project", opts.project);
  q.set("sort", opts.sort ?? "oldest");
  q.set("limit", String(opts.limit ?? QUESTIONS_LIMIT));
  return q.toString();
}

/* ── The words ───────────────────────────────────────────────────────────── */

export const QUESTIONS_COPY = {
  title: "Questions",
  /** AMR-4: the pager of the phone view of Agents. */
  pagerWord: "Question",
  previous: "Previous question",
  next: "Next question",
  allProjects: "All projects",
  projectFilter: "Project",
  sortOldest: "Oldest first",
  sortNewest: "Newest first",
  sortLabel: "Sort",
  emptyMine: "No question waits on you.",
  emptyMineHint: "When an agent asks, it shows here.",
  emptyEveryone: "No agent waits on anyone.",
  loading: "Loading the questions",
  readFailed: "Could not read the questions.",
  off: "Questions are not on for your organization.",
  offHint: "Ask an owner or an admin to turn them on.",
  openTask: "Open task",
  answeredHold: "Answered",
} as const;

/** The tab words: "For me · 3" and "Everyone · 8". */
export function tabLabel(scope: QuestionScope, count: number | null | undefined): string {
  const head = scope === "mine" ? "For me" : "Everyone";
  return typeof count === "number" ? `${head} · ${count}` : head;
}

/** The "Everyone" tab shows only when the server sent its count. */
export function everyoneTabShown(counts: QuestionsPage["counts"] | null | undefined): boolean {
  return typeof counts?.everyone === "number";
}

/** The sidebar badge: the "mine" count, or nothing for zero. */
export function badgeCount(page: Pick<QuestionsPage, "counts"> | null | undefined): number | undefined {
  const n = page?.counts.mine;
  return typeof n === "number" && n > 0 ? n : undefined;
}

/** Why the reader sees a row. A reader with two reasons sees the first the server sent. */
export const WHY_TAG: Readonly<Record<QuestionWhy, string>> = {
  asked_you: "The agent asked you",
  stand_in: "You answer for",
  created: "You created this task",
  assigned: "Assigned to you",
  my_agent: "Your agent asked",
};

/**
 * The tag of a row. SW-121e: a stand-in reads "You answer for <name>", with
 * the name of the addressee. With no name, the tag says "a member".
 * SW-121e3: a gone row reads "Ask again". The badge is new on that row: a gone
 * row has `why` null, so it shows on the Everyone tab.
 */
export function whyTag(
  why: QuestionWhy | null | undefined,
  addressee?: RowPerson | null,
  gone = false,
): string | null {
  // SW-121e3: a gone question asks nobody for an answer, so the tag does not.
  if (gone) return ASK_AGAIN_TEXT;
  if (!why) return null;
  if (why === "stand_in") return `${WHY_TAG.stand_in} ${addressee?.name || NO_NAME}`;
  return WHY_TAG[why];
}

/** Task 3911. The word for a person whose name the directory does not hold. */
export const NO_NAME = "a member";

/** "you", the name, or "a member". */
function personWord(p: RowPerson): string {
  return p.is_you ? "you" : p.name || NO_NAME;
}

/** Task 3911. The To line of a question with no `for`, for the people who may answer it. */
export const TO_TASK_PEOPLE = "To the task's people";

/**
 * The "To" line of a card: whom the question is for. AP-16 slice 2 said
 * "Asks you" for the reader only. Task 3911: the wire names the addressee, so
 * each card that has one says "To <name>", and "To you" for the reader.
 *
 * A question with no `for` goes to the answer set of D-EA-14: the creator, the
 * assignees, the run's member, and an owner, admin or manager. That is "To the
 * task's people". A typed archive request goes to the run's member only (§12.1).
 * An older gateway sends no run member, so only `why` gives a line there.
 */
export function asksLine(
  r: Pick<QuestionRow, "why" | "addressee" | "run_member"> & {
    question?: Pick<QuestionBody, "kind">;
  },
): string | null {
  if (r.addressee) return `To ${personWord(r.addressee)}`;
  if (r.why === "asked_you") return "To you";
  if (!r.run_member) return null;
  if (r.question?.kind === "archive_request") return `To ${personWord(r.run_member)}`;
  return TO_TASK_PEOPLE;
}

/**
 * Task 5284. The line of a question that names nobody, on the Everyone tab.
 * The row then offers "Send to me". After the send, the row says "To you".
 */
export const NO_ONE_NAMED = "No one named";
export const SEND_TO_ME = "Send to me";
export const SENT_TO_ME = "To you";
export const SEND_TO_ME_FAILED = "Could not send the question to you.";

/**
 * Task 5284. True when the Everyone tab offers "Send to me" on the row: an
 * open question (not a typed archive request) that names nobody. The server
 * decides again, with its own refusals, so this only hides the button where it
 * cannot apply.
 */
export function sendToMeShown(
  scope: QuestionScope,
  r: Pick<QuestionRow, "why" | "addressee"> & { question: Pick<QuestionBody, "kind"> },
): boolean {
  return (
    scope === "everyone" &&
    r.question.kind === "question" &&
    !r.addressee &&
    r.why !== "asked_you"
  );
}

/** Task 5284. The one-line text of a refused send: the server's words, or ours. */
export function sendToMeFailure(message: string | null | undefined): string {
  const why = message?.trim() ?? "";
  return why || SEND_TO_ME_FAILED;
}

/** "Showing the oldest 200", or "the newest 200" under the other sort. */
export function cappedLine(
  page: Pick<QuestionsPage, "capped" | "rows">,
  sort: QuestionSort,
): string | null {
  if (!page.capped) return null;
  return `Showing the ${sort === "newest" ? "newest" : "oldest"} ${page.rows.length}`;
}

/** The empty state of a tab. */
export function emptyCopy(scope: QuestionScope): { message: string; hint?: string } {
  return scope === "mine"
    ? { message: QUESTIONS_COPY.emptyMine, hint: QUESTIONS_COPY.emptyMineHint }
    : { message: QUESTIONS_COPY.emptyEveryone };
}

/** The sentence of a row the reader may not answer. */
export function readOnlyLine(who: string): string {
  return `Only ${who}, the creator of the task, its assignees, or an owner, admin or manager can answer this`;
}

/**
 * SW-121e2 (`agent_coordination.md` §5.13.8, "The gone addressee"). The
 * sentence of a question that nobody can answer. The card draws it in place
 * of `readOnlyLine`. `{name}` is the person that the question is for.
 */
export const ADDRESSEE_GONE_TEXT = "{name} can no longer open this task. The agent must ask again.";
/** The name of the sentence when the card knows no person. */
export const ADDRESSEE_GONE_NO_NAME = "The person that the agent asked";

/**
 * SW-121e3. The name that the gone line of a Questions row uses: the first
 * word of the addressee's name, or "" when the row names none (the line then
 * says "The person that the agent asked"). Null when the server did not say
 * the question is gone. The row decides no rule: it reads `addressee_gone` only.
 */
export function goneOfRow(row: Pick<QuestionRow, "addressee_gone" | "addressee">): string | null {
  if (row.addressee_gone !== true) return null;
  return row.addressee?.name?.trim().split(/\s+/)[0] ?? "";
}

/** SW-121e2. The sentence of a question that nobody can answer. */
export function addresseeGoneLine(name?: string | null): string {
  return ADDRESSEE_GONE_TEXT.replace("{name}", name?.trim() || ADDRESSEE_GONE_NO_NAME);
}

/**
 * SW-121e2. The address of the person that the open question of *run* is
 * for, when the server says nobody can answer it (`addressee_gone` on
 * `open_elicitation`), else null. The `addressed` row of the question with
 * the highest `seq` wins over its `for`, as `filters.addressee_sql` reads it
 * (`ORDER BY seq DESC`). The order of the array does not matter. The card
 * decides no rule: it reads the server's key only.
 */
export function goneAddressee(
  open: Pick<AgentActivity, "id" | "addressee_gone"> | null | undefined,
  question: Pick<AgentActivity, "id" | "content">,
  activities: readonly Pick<AgentActivity, "type" | "content" | "seq">[] = [],
): string | null {
  if (!open || open.id !== question.id || open.addressee_gone !== true) return null;
  let newest: Pick<AgentActivity, "content" | "seq"> | null = null;
  for (const row of activities) {
    if (row.type !== "addressed" || row.content.question !== question.id) continue;
    if (newest === null || row.seq > newest.seq) newest = row;
  }
  return (newest ? newest.content.for : question.content.for) || "";
}

/* ── Rows of an old query ────────────────────────────────────────────────── */

/** One word for a query: the scope, the project and the sort. */
export function queryKey(q: { scope: QuestionScope; project: string; sort: QuestionSort }): string {
  return `${q.scope}|${q.project}|${q.sort}`;
}

/**
 * The rows on screen belong to an OLD query. They stay only to avoid a flicker
 * while the new read runs, and the list marks them busy.
 */
export function rowsAreStale(pageKey: string | null, current: string): boolean {
  return pageKey !== null && pageKey !== current;
}

/**
 * A read failed. Old rows of another query must not stay under the new tab, so
 * they go. Rows of the same query stay (a poll that failed keeps its list).
 */
export function keepRowsAfterFailedRead(pageKey: string | null, readKey: string): boolean {
  return pageKey === readKey;
}

/* ── Age ─────────────────────────────────────────────────────────────────── */

/** "just now", "12 m", "3 h" or "2 d". The age of one moment. */
export function ageText(iso: string | null | undefined, now: number): string | null {
  const at = Date.parse(iso ?? "");
  if (Number.isNaN(at)) return null;
  const mins = Math.max(0, Math.floor((now - at) / 60_000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} m`;
  const hours = Math.floor(mins / 60);
  if (hours < 48) return `${hours} h`;
  return `${Math.floor(hours / 24)} d`;
}

/** "2 h 41 m", "12 m" or "2 d 3 h". A length of time. */
export function durationText(iso: string | null | undefined, now: number): string | null {
  const at = Date.parse(iso ?? "");
  if (Number.isNaN(at)) return null;
  const mins = Math.max(0, Math.floor((now - at) / 60_000));
  if (mins < 1) return "under a minute";
  if (mins < 60) return `${mins} m`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours} h ${mins % 60} m`;
  return `${Math.floor(hours / 24)} d ${hours % 24} h`;
}

/**
 * The name of the agent that asked: "<lane> on <client>" when the run has a
 * label, else the client name. Null when both are absent. Task 4071.
 */
export function agentName(r: Pick<QuestionRow, "agent_name" | "agent_label">): string | null {
  const label = r.agent_label?.trim();
  if (!label) return r.agent_name || null;
  return r.agent_name ? `${label} on ${r.agent_name}` : label;
}

/**
 * "Claude Code asked 3 h ago", or "lane-devx on Box metorite-home asked 3 h ago".
 * Task 3911: with the run's member, " · for Bina" follows, or " · for you".
 */
export function askedLine(
  r: Pick<QuestionRow, "agent_name" | "agent_label" | "asked_at" | "run_member">,
  now: number,
): string {
  const agent = agentName(r) || "An agent";
  const age = ageText(r.asked_at, now);
  const head = age === "just now" ? `${agent} asked just now` : age ? `${agent} asked ${age} ago` : `${agent} asked`;
  return r.run_member ? `${head} · for ${personWord(r.run_member)}` : head;
}

/** "Run started 3 h ago · waiting 2 h 41 m". */
export function runLine(
  r: Pick<QuestionRow, "run_started_at" | "asked_at">,
  now: number,
): string | null {
  const started = ageText(r.run_started_at, now);
  const waiting = durationText(r.asked_at, now);
  const parts: string[] = [];
  if (started) parts.push(started === "just now" ? "Run started just now" : `Run started ${started} ago`);
  if (waiting) parts.push(`waiting ${waiting}`);
  return parts.length ? parts.join(" · ") : null;
}

/* ── Grouping ────────────────────────────────────────────────────────────── */

/** "Metorite › Metorite Application › AI Studio". */
export function pathLabel(path: readonly PathStep[]): string {
  return path.map((s) => s.name).join(" › ");
}

export interface QuestionGroup {
  key: string;
  path: PathStep[];
  rows: QuestionRow[];
}

/**
 * Rows under the project path of their task, in the order the server sent
 * them. A group stands where its first row stood. A row whose path is empty
 * (every parent hidden) gathers in one group with no heading.
 */
export function groupByProject(rows: readonly QuestionRow[]): QuestionGroup[] {
  const groups = new Map<string, QuestionGroup>();
  for (const r of rows) {
    const key = r.project_path.map((s) => s.id).join("/");
    const held = groups.get(key);
    if (held) held.rows.push(r);
    else groups.set(key, { key, path: r.project_path, rows: [r] });
  }
  return [...groups.values()];
}

/** "2 questions", "1 question". */
export function questionsCount(n: number): string {
  return n === 1 ? "1 question" : `${n} questions`;
}

/* ── The answer ──────────────────────────────────────────────────────────── */

/** The open question of a row, as the shared answer card reads an elicitation. */
export function questionActivity(r: QuestionRow): AgentActivity {
  return {
    id: r.activity_id,
    seq: 0,
    type: "elicitation",
    content: { body: r.question.body, attachments: r.question.attachments ?? null },
    signal: "select",
    signal_metadata: { options: r.question.options, allow_multiple: r.question.allow_multiple },
    // A typed request carries the server's expiry, so the card reads it as the panel does.
    ...(r.question.kind === "archive_request"
      ? { content_metadata: { request: { kind: ARCHIVE_REQUEST_KIND, expires_at: r.question.expires_at ?? null } } }
      : {}),
    created_at: r.asked_at,
  };
}

/**
 * Where the answer of a row goes. The server's `question.kind` decides: a typed
 * archive request goes to `archive-approval`, and never to `/activities`, which
 * answers 422 for it (spec §12.8).
 */
export function answerRoute(r: Pick<QuestionRow, "question">): "activities" | "archive-approval" {
  return r.question.kind === "archive_request" ? "archive-approval" : "activities";
}

/** The path of a project in the Projects app, for a name in a heading. */
export function projectHref(id: string): string {
  return `/projects?project=${encodeURIComponent(id)}`;
}

/** The deep link of a task: the shape the board and the bell read. */
export function taskHref(id: string): string {
  return `/projects?task=${encodeURIComponent(id)}`;
}
