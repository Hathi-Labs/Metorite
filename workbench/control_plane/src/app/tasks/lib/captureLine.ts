/**
 * The capture line, pure half (WS-64 PF-3, `one_projects_app.md` §9f.6).
 *
 * The line under a capture box says where a task goes before Enter: the
 * project, the person and the date. This module holds each rule of it, with
 * no React and no network: what the words of the member set, which guess
 * counts, what the member's pick changes, and the one request that files the
 * task. `useCaptureLine.ts` holds the timers and the reads.
 *
 * Fence: `captureLine.test.ts`.
 */

import type { MyTaskAdd } from "@/app/projects/lib/myTasks";
import { dueInstantForDay } from "@/app/projects/lib/quickAdd";

import type { OrganizeBody } from "./api";
import type { CaptureDestination } from "./quickAdd";
import { VIEW_TITLES } from "./viewTitles";

/** The wait after the last key before the guess is asked for (item 4). */
export const GUESS_WAIT_MS = 250;
/** How long the line waits for one guess. Past it the request is dropped (item 4). */
export const GUESS_LIMIT_MS = 2000;
/** The most characters that `POST /projects/my/guess` takes (§9f.5). */
export const GUESS_CHARS = 500;

// ── The guess ───────────────────────────────────────────────────────────────

export interface GuessProject {
  id: string;
  name: string;
}

/** The answer of `POST /projects/my/guess` (§9f.5). */
export interface GuessAnswer {
  strength: "strong" | "weak" | "none";
  project: GuessProject | null;
  why: { kind: "name" | "similar"; words: string[] } | null;
  others: GuessProject[];
}

/** A guess, with the text that it answers. A guess for another text is dropped (item 5). */
export interface HeldGuess {
  text: string;
  answer: GuessAnswer;
}

/** The text of the box as the guess reads it. */
export const guessText = (raw: string): string => raw.trim().slice(0, GUESS_CHARS);

/** The most guesses in flight at one time. A paste of 20 lines asks 20 times. */
const AT_ONCE = 4;
let running = 0;
const queue: (() => void)[] = [];

/** Run *work* when fewer than {@link AT_ONCE} others run. */
async function inTurn(work: () => Promise<void>): Promise<void> {
  if (running >= AT_ONCE) await new Promise<void>((go) => queue.push(go));
  else running += 1;
  try {
    await work();
  } finally {
    // The place goes straight to the next one, so the count does not change.
    const next = queue.shift();
    if (next) next();
    else running -= 1;
  }
}

/**
 * Ask for one guess after a pause in the typing (item 4). The returned stop
 * drops the wait and the request, so an answer for an older text never lands.
 * A request past {@link GUESS_LIMIT_MS} is dropped too. *off* runs when
 * *isOff* reads the failure as "the flag is off". Any other failure is one
 * lost guess, and the line then goes where a weak guess goes.
 */
export function askGuess(
  asked: string,
  send: (text: string, signal: AbortSignal) => Promise<GuessAnswer>,
  on: { answer: (held: HeldGuess) => void; off: () => void; isOff: (err: unknown) => boolean; /** No answer comes for this text. */ lost?: () => void },
  wait = GUESS_WAIT_MS,
): () => void {
  const ctl = new AbortController();
  let limit: ReturnType<typeof setTimeout> | undefined;
  const pause = setTimeout(() => {
    void inTurn(() => {
      if (ctl.signal.aborted) return Promise.resolve();
      limit = setTimeout(() => {
        ctl.abort();
        on.lost?.();
      }, GUESS_LIMIT_MS);
      return send(asked, ctl.signal)
        .then(
          (answer) => {
            if (!ctl.signal.aborted) on.answer({ text: asked, answer });
          },
          (err: unknown) => {
            if (ctl.signal.aborted) return;
            if (on.isOff(err)) on.off();
            else on.lost?.();
          },
        )
        .finally(() => clearTimeout(limit));
    });
  }, wait);
  return () => {
    clearTimeout(pause);
    clearTimeout(limit);
    ctl.abort();
  };
}

// ── The words of the line (item 3) ──────────────────────────────────────────

export interface LinePerson {
  email: string;
  name: string;
}

const WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
/** "every Monday", "last Friday", "Monday's minutes", "Black Friday" and "Monday.com" name no due day. */
const DAY_WORD = new RegExp(
  "(?<![\\p{L}\\p{N}_])(?:(?<skip>every\\s+other|every|each|last|past|previous|since|yesterday|black|good)\\s+)?(?:" +
    "(?<today>today|tonight)|(?<after>day after tomorrow)|(?<tomorrow>tomorrow|tmrw)|" +
    `(?<nextWeek>next week)|(?:(?<next>next)\\s+)?(?<day>${WEEKDAYS.join("|")})` +
    ")(?![\\p{L}\\p{N}_]|\\.\\p{L}|['’]s)",
  "giu",
);

export const dayOf = (now: Date, add: number): string => {
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + add);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
};

/**
 * The due day that the words name, as `YYYY-MM-DD`, or null. A weekday is the
 * next one after today. "next Monday" is that day of the next week, which
 * starts on Monday. Two different days name none, because "move the Friday
 * call to Monday" does not say which one is due.
 */
export function dayInWords(text: string, now: Date): string | null {
  const today = now.getDay();
  const toMonday = (8 - today) % 7 || 7;
  const days = new Set<string>();
  for (const m of text.matchAll(DAY_WORD)) {
    const g = m.groups ?? {};
    if (g.skip) continue;
    if (g.today) days.add(dayOf(now, 0));
    else if (g.after) days.add(dayOf(now, 2));
    else if (g.tomorrow) days.add(dayOf(now, 1));
    else if (g.nextWeek) days.add(dayOf(now, toMonday));
    else {
      const want = WEEKDAYS.indexOf((g.day ?? "").toLowerCase());
      days.add(dayOf(now, g.next ? toMonday + ((want + 6) % 7) : (want - today + 7) % 7 || 7));
    }
  }
  return days.size === 1 ? [...days][0] : null;
}

/** "Today", "Tomorrow" or "Fri 2 Jan", in the words of the member's browser. A far day shows its year. */
export function dayLabel(day: string, now: Date): string {
  if (day === dayOf(now, 0)) return "Today";
  if (day === dayOf(now, 1)) return "Tomorrow";
  const at = new Date(`${day}T12:00:00`);
  const far = Math.abs(at.getTime() - now.getTime()) > 180 * 86_400_000;
  return at.toLocaleDateString(undefined, {
    weekday: "short", day: "numeric", month: "short", ...(far ? { year: "numeric" } : {}),
  });
}

/**
 * The day of a date field, or null while the member still types the year. The
 * field sends "0002-01-15" after the first digit of 2027.
 */
export const typedDay = (value: string): string | null =>
  /^[2-9]\d{3}-\d{2}-\d{2}$/.test(value) ? value : null;

/** The days that the date part offers. On a Sunday, "Next week" is tomorrow, so it does not show twice. */
export function dayChoices(now: Date): { label: string; day: string }[] {
  const toMonday = (8 - now.getDay()) % 7 || 7;
  return [
    { label: "Today", day: dayOf(now, 0) },
    { label: "Tomorrow", day: dayOf(now, 1) },
    ...(toMonday > 1 ? [{ label: "Next week", day: dayOf(now, toMonday) }] : []),
  ];
}

const NAME = "\\p{L}[\\p{L}\\p{M}'’-]*";
const AT_NAME = new RegExp(`(?:^|\\s)@(${NAME}(?:\\s+${NAME})?)`, "u");
const ASK_NAME = new RegExp(`(?:^|\\s)(?<!\\b(?:not|never|don['’]?t)\\s+)(?:ask|tell|remind)\\s+(${NAME}(?:\\s+${NAME})?)`, "iu");
/** Words after "ask", "tell" or "remind" that name nobody. */
const NOBODY = new Set(["me", "myself", "us", "him", "her", "them", "it", "the", "a", "an", "my", "our", "your",
  "everyone", "everybody", "someone", "about", "for", "to", "if", "that"]);

/** The words that may name a person, from {@link personWords}. */
export interface SaidPerson {
  first: string;
  second: string;
  /** After "ask", "tell" or "remind", the second word is a name, unless it is a plain word. */
  strict: boolean;
}

/** The one or two words that may name a person: after `@`, or after "ask", "tell" or "remind". */
export function personWords(text: string): SaidPerson | null {
  const at = AT_NAME.exec(text)?.[1];
  const said = at ?? ASK_NAME.exec(text)?.[1];
  if (!said) return null;
  const [first, second = ""] = said.split(/\s+/);
  return NOBODY.has(first.toLowerCase()) ? null : { first, second, strict: !at };
}

const fold = (s: string) => s.normalize("NFKD").replace(/\p{M}+/gu, "").toLowerCase().trim();

/** The plain words that follow the name in "ask Ravi about …". */
const PLAIN = new Set(("about to for if on at the and or when why what who where how that whether a an by in with " +
  "from of not again his her their our my your is are was this these those please next last we he she they it i you " +
  "soon later now then before after once here there regarding every each all any some also today tonight check send " +
  "fix review make get give bring book call email write finish start look see do did does has have had can could will " +
  "would should need needs must").split(" "));

/** The second word belongs to the name. A lower-case word after `@name` does not: "@ravi check the pump". */
function isSurname({ second, strict }: SaidPerson): boolean {
  if (!second || PLAIN.has(second.toLowerCase()) || new RegExp(DAY_WORD.source, "iu").test(second)) return false;
  return strict || /^\p{Lu}/u.test(second);
}

/**
 * The ONE person that *said* names, or null. A full name wins. Else the first
 * word must be the first name of exactly one person, and a second word that is
 * part of the name must fit that person too. So "ask Ravi Shankar" does not
 * name Ravi Patel. Two matches name nobody, so the person stays "You" (item 3).
 */
export function personNamed(said: SaidPerson | null, people: readonly LinePerson[]): LinePerson | null {
  if (!said) return null;
  const [first, second] = [fold(said.first), fold(said.second)];
  const whole = people.filter((p) => fold(p.name).replace(/\s+/g, " ") === `${first} ${second}`.trim());
  if (whole.length) return whole.length === 1 ? whole[0] : null;
  const surname = isSurname(said);
  const hits = people.filter((p) => {
    const [name, ...rest] = fold(p.name).split(/\s+/);
    return name === first && (!surname || rest.some((r) => r.startsWith(second)));
  });
  return hits.length === 1 ? hits[0] : null;
}

// ── The line ────────────────────────────────────────────────────────────────

/** What the member picked in the line. An absent key is no pick, and null is a pick of none. */
export interface LinePick {
  project?: CaptureDestination | null;
  person?: LinePerson | null;
  day?: string | null;
  /** The pick took the place of a strong guess. It stays true when the text changes later. */
  overruled?: boolean;
  /** The pick of a "#…" fragment that was the whole text, so the box is empty now and the pick stays. */
  waits?: boolean;
}

/**
 * The picks after the text changed. A pick belongs to the text that it was made
 * for, so an empty box drops it. A pick that emptied the box itself waits for
 * the title.
 */
export function pickFor(pick: LinePick, text: string): LinePick {
  if (text.trim()) {
    if (!pick.waits) return pick;
    const kept = { ...pick };
    delete kept.waits;
    return kept;
  }
  return pick.waits || Object.keys(pick).length === 0 ? pick : {};
}

/**
 * True when each word of the "#…" fragment is in *name*. In "Fix issue #42 on
 * the pump" the words after the "#" belong to the title.
 */
export const isFragmentOf = (fragment: string, name: string): boolean =>
  fold(fragment).split(/\s+/).every((word) => fold(name).includes(word));

/** What the member did with the guess, for the log (§9f.5 item 7). */
export type Filed = "kept" | "changed" | "none";

export interface CaptureLineState {
  /** The title that Enter saves, with a `#` token taken out. */
  title: string;
  /** Where the task goes, or null for To sort. */
  project: CaptureDestination | null;
  /** Up to two projects to press, for a weak guess (§9f.5 item 8). */
  offers: GuessProject[];
  /** The person who does it, or null for the member. */
  person: LinePerson | null;
  /** The due day, `YYYY-MM-DD`, or null. */
  day: string | null;
  /** A named person who has no effect, because the task goes to no company project. */
  waitingPerson: LinePerson | null;
  filed: Filed;
  /** PF-4 — the due instant that the task has already, when its day did not change. */
  dueAt?: string;
  /** PF-4 — the due instant to write after the filing, or "" for no date. Organize cannot clear a date, and a hand-over keeps the old one. */
  dueAfter?: string;
  /** PF-3c — the box of My tasks: the list that takes the task. Such a task is never in To sort. */
  list?: MyTaskAdd;
  /** PF-4 — the steps to make with it, from the sort card. */
  steps?: string[];
}

export interface LineInput {
  /** The words of the box, with the `#` token taken out. */
  title: string;
  /** The text that the guess must answer: `guessText` of the box. */
  asked: string;
  /** The project of a `#` token. */
  hash: CaptureDestination | null;
  guess: HeldGuess | null;
  pick: LinePick;
  /** The person that the words name, already looked up (`personNamed`). */
  named: LinePerson | null;
  me: string | null;
  /** When the words were written. "Tomorrow" is the day after it. */
  now: Date;
  /** PF-4 — today, for words of an earlier day. A day in the words that is past names no due day. */
  today?: string;
}

/** The line that shows, and that Enter files. The member's pick wins over each word and guess (item 5). */
export function lineOf(input: LineInput): CaptureLineState {
  const { pick, hash, named, me } = input;
  const guess = input.guess && input.guess.text === input.asked ? input.guess.answer : null;
  const picked = pick.project !== undefined;
  const guessed: CaptureDestination | null =
    guess?.strength === "strong" && guess.project
      ? { id: guess.project.id, name: guess.project.name, kind: "project" }
      : null;
  const project = picked ? (pick.project ?? null) : (hash ?? guessed);
  const offers = !picked && !project && guess?.strength === "weak" && guess.project
    ? [guess.project, ...guess.others].slice(0, 2)
    : [];
  const other = pick.person !== undefined ? pick.person : named;
  const someone = other && other.email.toLowerCase() !== (me ?? "").toLowerCase() ? other : null;
  const shared = project?.kind === "project";
  const said = dayInWords(input.title, input.now);
  return {
    title: input.title.trim(),
    project,
    offers,
    person: shared ? someone : null,
    day: pick.day !== undefined ? pick.day : said !== null && input.today && said < input.today ? null : said,
    waitingPerson: shared ? null : someone,
    filed: guessed && project?.id === guessed.id ? "kept" : guessed || pick.overruled ? "changed" : "none",
  };
}

/**
 * The one request that files the task (item 6, D274). The disposition makes the
 * task planned: Next for the member, Waiting for another person. `next_action`
 * is the title, because the route refuses a filing without it. `assignee` goes
 * only for another person, because the route reads any assignee as a hand-over.
 */
export function filingBody(line: CaptureLineState): OrganizeBody | null {
  if (line.project?.kind !== "project") return null;
  return {
    kind: line.person ? "delegate" : line.list?.disposition === "SOMEDAY" ? "someday" : "next",
    next_action: line.title,
    project_id: line.project.id,
    filed: line.filed,
    ...(line.dueAt ? { due_at: line.dueAt } : line.day ? { due_at: dueInstantForDay(line.day) } : {}),
    ...(line.steps?.length ? { subtasks: line.steps } : {}),
    ...(line.person ? { assignee: { name: line.person.name, email: line.person.email } } : {}),
  };
}

/** Where the task is while no project takes it: To sort, or My tasks from its own box (PF-3c). */
export const homeOf = (line: Pick<CaptureLineState, "list">): string => (line.list ? VIEW_TITLES.next : VIEW_TITLES.inbox);

/** What the toast of a filing says while it waits, and after it is sent. */
export interface FilingWords {
  waiting: { title: string; description: string };
  done: { title: string; description?: string };
  /** After an Undo. Absent for To sort. */
  kept?: string;
}

/** The words of the toasts of one filing. */
export function filingWords(line: CaptureLineState, note?: string): FilingWords {
  const where = line.project?.name ?? homeOf(line);
  const who = line.person ? ` for ${line.person.name}` : "";
  return {
    waiting: {
      title: `Goes to ${where}${who}`,
      description: [note, `Undo keeps it in ${homeOf(line)}.`].filter(Boolean).join(" "),
    },
    done: { title: `Added to ${where}${who}`, ...(note ? { description: note } : {}) },
    ...(line.list ? { kept: `Kept in ${homeOf(line)}` } : {}),
  };
}

// ── Many lines (item 9) ─────────────────────────────────────────────────────

/** The most lines that one paste shows at a time. */
export const MAX_LINES = 20;

/** The lines of a paste, with no blank line and no list mark. "2 pumps" keeps its number. */
export const linesOf = (text: string): string[] =>
  text
    .split(/\r\n|\r|\n/)
    .map((l) => l.replace(/^\s*(?:[-*•–]\s+|\d{1,3}[.)]\s+)?(?:\[[ xX]?\]\s+)?/, "").trim())
    .filter(Boolean);

const tasks = (n: number) => `${n} ${n === 1 ? "task" : "tasks"}`;

/** "Website redesign", or "3 projects". */
function whereOf(lines: readonly CaptureLineState[]): string {
  const names = new Map(lines.map((l) => [l.project?.id, l.project?.name ?? ""]));
  return names.size === 1 ? [...names.values()][0] : `${names.size} projects`;
}

const needsWords = (needs: readonly string[]) =>
  `${needs.join(" and ")} ${needs.length === 1 ? "needs" : "need"} a field first.`;

/** The words when no line went to a project, because each project asks for a field. */
export const keptManyWords = (n: number, needs: readonly string[]): { title: string; description: string } => ({
  title: `${tasks(n)} ${n === 1 ? "stays" : "stay"} in ${VIEW_TITLES.inbox}`,
  description: needsWords(needs),
});

/** The words of the toast for many lines. *left* tasks stay in To sort, and *needs* names the projects that ask for a field. */
export function filingManyWords(lines: readonly CaptureLineState[], left: number, needs: readonly string[]): FilingWords {
  const stay = [
    left > 0 ? `${left} more ${left === 1 ? "stays" : "stay"} in ${VIEW_TITLES.inbox}.` : "",
    needs.length ? needsWords(needs) : "",
  ].filter(Boolean).join(" ");
  if (lines.length === 1) return filingWords(lines[0], stay || undefined);
  return {
    waiting: {
      title: `${tasks(lines.length)} go to ${whereOf(lines)}`,
      description: [`Undo keeps them in ${VIEW_TITLES.inbox}.`, stay].filter(Boolean).join(" "),
    },
    done: { title: addedMany(lines.length, whereOf(lines)), ...(stay ? { description: stay } : {}) },
  };
}

/** "Added 3 tasks to Website redesign". */
export const addedMany = (n: number, where: string): string => `Added ${tasks(n)} to ${where}`;

/** Some of the lines failed. Their tasks stay where the capture put them. */
export const manyRefused = (failed: number, of: number, err: unknown): string =>
  `Couldn't add ${failed} of ${tasks(of)} to the project: ${
    err instanceof Error && err.message ? err.message : "it was refused"
  }. ${failed === 1 ? "It stays" : "They stay"} in ${VIEW_TITLES.inbox}.`;

/** The words of a filing that failed. The task stays where the capture put it. */
export const filingRefused = (projectName: string, err: unknown, home: string = VIEW_TITLES.inbox): string =>
  `Couldn't add it to ${projectName}: ${
    err instanceof Error && err.message ? err.message : "the project refused it"
  }. It stays in ${home}.`;

/** The toast after an Undo. The task is safe, and it says where. */
export const KEPT_WORDS = `Kept in ${VIEW_TITLES.inbox}`;
