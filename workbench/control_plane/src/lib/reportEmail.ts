/**
 * WS-27bk §9.12.8 slice 2 — a rendered report, as an email body.
 *
 * The owner drew the line: *"analytics is what you look at, a report is what
 * gets delivered."* Slice 1 renders in the app. This turns the SAME render
 * into a message.
 *
 * ⚠️ **It formats. It does NOT compute.** Every number arrives from
 * `GET /projects/reports/{id}/render`, which re-runs §9.12.7's own SQL. A
 * total worked out here would be the second set of numbers §9.12.8 exists to
 * prevent, and it would be the copy a person reads and forwards.
 *
 * ⚠️ **NO COLOUR — an email renders outside the theme system.** A hex value
 * here can never follow the org's look, and the reader's client may invert it
 * to something unreadable. Layout only, exactly as `inviteEmail` does, and
 * `reportEmail.test.ts` fails on any hex, `rgb()` or `hsl()`.
 *
 * ⚠️ **ONE outbound seam.** `resendSender` and `emailOtpFrom` come from
 * `@/lib/emailOtp` (AGENTS.md rule 4). A second transport would put a second
 * bearer mint in the route tree, and `gateway.test.ts`'s allow-list refuses it
 * by name. There is no second `from` either — D49 item 4: two sender settings
 * is two verified addresses to keep in step, and the second to drift is the
 * one that starts bouncing.
 */
import { shortDate } from "@/app/projects/lib/outlook";
import { personDisplayName } from "@/lib/personName";
import { CAPACITY_HR_HINT, CONFLICTS_HR_HINT, REBALANCE_HR_HINT } from "@/app/projects/lib/hrHints";
import { asOfDay, periodFree, sectionName } from "@/app/projects/lib/reportBuilder";
import { SECTION_CLEAR_LINES, clearNote } from "@/app/projects/lib/sectionEmpty";
import { answerLine, waitingLists } from "@/app/projects/lib/waiting";
import {
  longLines,
  outcomeLine,
  silentLines,
  successFigure,
  successTrend,
} from "@/app/projects/lib/agentRunsReport";
import {
  failingLines,
  mergeFigure,
  mergeTrend,
  reopenedBefore,
  reopenedFigure,
  reopenedRate,
  reopenedTasks,
  retriedLine,
  REWORK_GROUPS,
} from "@/app/projects/lib/qualityReport";
import type { AgentRunsReport, QualityReport, WaitingReport } from "@/app/projects/lib/api";
import {
  type EmailOtpEnv,
  type ResendSender,
  emailOtpFrom,
} from "@/lib/emailOtp";

/**
 * The environment this feature reads.
 *
 * ⚠️ `PROJECT_REPORT_EMAIL_ENABLED` is the flag §9.12.8 requires, and it is
 * **OFF** unless the deployment says otherwise. The spec is explicit: *"the
 * schedule is owner-gated to arm. Build it dark, default off."* A job that
 * emails people on a timer is an outward act, and it is not mine to start.
 */
export interface ReportEmailEnv extends EmailOtpEnv {
  PROJECT_REPORT_EMAIL_ENABLED?: string;
}

/** Whether the deployment has ARMED scheduled report delivery. */
export function isReportEmailEnabled(env: ReportEmailEnv): boolean {
  // ⚠️ An exact match on "true". `Boolean("false")` is true, and a flag that
  // arms on the string "false" is the worst possible default.
  return env.PROJECT_REPORT_EMAIL_ENABLED === "true";
}

/** EM-13a. The words of the report section `milestones`, all from the server. */
export interface MilestoneReportWords {
  total: number;
  hidden: number;
  answer: string;
  summary: string;
  /** The window of the report in the words of the project, "14 to 20 Dec". */
  period: string;
  milestones: {
    title: string;
    state: { code: string; word: string } | null;
    /** "15 Jan, first 5 Jan. 2 of 6 tasks done." */
    facts: string;
  }[];
  lines: string[];
  holds_up: {
    rows: { title: string; milestone_words: string; owner: string; note: string }[];
    total: number;
    lines: string[];
  };
  changed: {
    rows: {
      milestone_id: string;
      kind: string;
      title: string;
      text: string;
      span: string | null;
      detail: string;
    }[];
    lines: string[];
  };
  effort: {
    total: number;
    line: string;
    rows: { kind: string; milestone_id: string | null; title: string; count: number }[];
    lines: string[];
  };
}

/** EM-13d. The words of the report section `date_moves`, all from the server. */
export interface DateMovesWords {
  total: number;
  answer: string;
  summary: string;
  /** "28 Sep to 17 Dec". */
  period: string;
  milestones: {
    title: string;
    state: { code: string; word: string } | null;
    due_words: string;
    /** "Moved 15 days later, 20 Nov to 5 Dec." */
    facts: string;
  }[];
  lines: string[];
  moves: {
    total: number;
    rows: {
      title: string;
      /** "moved 15 days later". */
      text: string;
      /** "9 Nov, by Asha Rao". */
      detail: string;
      /** "20 Nov to 5 Dec". */
      span: string;
      /** "In the 7 days before: 2 tasks added.", or "". */
      around: string;
    }[];
    lines: string[];
  };
}

/**
 * EM-13e. What a client may read, the section `client_update`.
 *
 * ⚠️ This type is a fence. The server also sends `for_you`, the lines that only
 * the author may read. It is not named here, so no layout can print it.
 */
export interface ClientUpdateWords {
  /** The name of the project. */
  project: string;
  answer: string;
  done: ClientUpdateList;
  next: ClientUpdateList;
  /** What a person wrote for the client. */
  note: string;
  /** What the client must do, also from a person. */
  ask: string;
}

interface ClientUpdateList {
  /** `when` is "3 Dec", "Planned for 5 Jan, not done yet" or "". */
  rows: { title: string; when: string }[];
  lines: string[];
}

/** EM-13b. The words of the report section `all_projects`, all from the server. */
export interface AllProjectsWords {
  /** The projects that have a milestone. Null when there are too many milestones to read. */
  total: number | null;
  answer: string;
  summary: string;
  projects: {
    name: string;
    state: { code: string; word: string } | null;
    /** The answer of the Project status report of this project. */
    answer: string;
    /** "2 of 6 milestones met". */
    progress: string;
  }[];
  lines: string[];
}

/** What `GET /projects/reports/{id}/render` answers, as this file needs it. */
export interface RenderedReport {
  report: { name: string; scope: "portfolio" | "node" };
  period_start: string;
  period_end: string;
  sections: {
    /** EM-13b. Opt-in: each project on one picture, the worst first. */
    all_projects?: AllProjectsWords;
    /** EM-13d. Opt-in: how the milestone dates moved. */
    date_moves?: DateMovesWords;
    /** EM-13a. Opt-in, for one project: the answer, then the plan. */
    milestones?: MilestoneReportWords;
    /** EM-13e. What a client may read. It stands alone in a report. */
    client_update?: ClientUpdateWords;
    finished?: {
      projects: { name: string; completed: number; cancelled: number }[];
      total_completed: number;
      total_cancelled: number;
    };
    throughput?: {
      median_hours: number | null;
      measured: number;
      /** The weekly counts. Each week draws one text bar (WS-27bn R2b). */
      series?: { week_start: string; completed: number }[];
    };
    /**
     * WS-27bn R3a. Opt-in. The outlook route's body for the report's scope.
     * Every date is null when the verdict carries no forecast.
     */
    outlook?: {
      velocity?: {
        verdict?: string;
        finish_date?: string | null;
        remaining_tasks?: number;
        finished_per_week?: number;
        created_per_week?: number;
        weeks_sampled?: number;
        /** WS-27bn RA-6. The 85% date of the forecast by count. */
        p85_date?: string | null;
        /** WS-27bn RA-6. The server's one sentence (§6.8 E5). */
        summary?: string;
      };
      plan?: {
        planned_finish?: string | null;
        dated?: number;
        tasks?: number;
        slip_days?: number | null;
      };
    };
    load?: {
      people: { assignee: string | null; open_tasks: number; overdue: number }[];
      total_tasks: number;
      /** WS-27bn R5f: every person, before the server's cap of the rows. */
      people_total?: number;
      /** WS-27bn R5a. Sent for a reader who is not an admin only. */
      hidden_people?: number;
      /** WS-27bn RA-6. The open tasks with no assignee and no open run. */
      needs_owner?: {
        total: number;
        leads: boolean;
        tasks: { id: string; task_number: number | null; title: string }[];
      };
    };
    /**
     * WS-27bm S7a. Opt-in, and the HR half is absent for a reader without
     * `admin:members:read` — so every hours field is optional.
     */
    capacity?: {
      people: {
        assignee: string | null;
        name: string | null;
        kind: string;
        open_tasks: number;
        hours_basis?: boolean;
        spare_hours_horizon?: number | null;
        hours_note?: string | null;
        /** WS-27bn R2b: the text bar, "committed of working h". */
        committed_hours_horizon?: number;
        working_hours_horizon?: number | null;
      }[];
      total_tasks: number;
      hr_visible: boolean;
      horizon_days: number;
      /** WS-27bn R5a. Sent for a reader who is not an admin only. */
      hidden_people?: number;
    };
    /**
     * WS-27bn R3d. Opt-in. One card for each person, read today. A row
     * without its HR half has no `status` and no hours key, and only the
     * reader's own row has `waiting_count`.
     */
    pulse?: {
      people_total: number;
      hidden_people: number;
      help_note?: string;
      /** The one UTC day the section read, as `YYYY-MM-DD`. */
      today?: string;
      rows: {
        assignee: string;
        name: string | null;
        open_tasks: number;
        overdue: number;
        focus_total: number;
        help_reasons: string[];
        status?: string;
        hours_basis?: boolean;
        working_hours_this_week?: number;
        committed_hours_this_week?: number;
        waiting_count?: number;
      }[];
    };
    stuck?: {
      overdue: { name: string; overdue: number }[];
      overdue_total: number;
      /** WS-27bn R3a. The ageing bands, as `{band, n}`. */
      stale?: { band: string; n: number }[];
      /** WS-27bn R5f round 2: the route's blocked list, from `blocked_body`. */
      blocked?: { title: string; task_number: number | null }[];
      blocked_total?: number;
    };
    /**
     * WS-27bn RA-3. Opt-in. `waiting_body`: three lists read now, and the
     * answer time of the period. The summary is the server's sentence.
     */
    waiting?: WaitingReport;
    /**
     * WS-27bn RA-4. Opt-in. `agent_runs_body`: the outcomes and the sizes of
     * its own 14 days, and the silent runs now. The summary and the flag of
     * the long runs are the server's sentences.
     */
    agent_runs?: AgentRunsReport;
    /**
     * WS-27bn RA-5. Opt-in. `quality_body`: agent pull request outcomes,
     * rework and failing checks, over its own 14 days. The summary is the
     * server's sentence.
     */
    quality?: QualityReport;
    /**
     * WS-27bn R3c. Opt-in. `hygiene_body`, read now. A task counts in each
     * kind that it breaks, so the counts do not add up to `open_total`.
     */
    hygiene?: {
      open_total: number;
      stale_days?: number;
      by_kind?: Record<string, number | undefined>;
      rows?: { kind: string; title: string; project_name?: string }[];
    };
    /**
     * WS-27bm S7c. Opt-in. The four HR kinds are absent for a reader without
     * `admin:members:read`, so `hr_visible` travels.
     */
    conflicts?: {
      rows: { kind: string; severity: string; sentence: string }[];
      total: number;
      hr_visible: boolean;
      horizon_days: number;
      /** WS-27bn R5a. Sent for a reader who is not an admin only. */
      hidden_people?: number;
    };
    /**
     * WS-27bn R3b. Opt-in. Without `admin:members:read` the two lists are
     * ABSENT, and the email says so in one line.
     */
    rebalance?: {
      hr_visible: boolean;
      at_risk?: {
        title: string;
        due_on: string | null;
        holder?: { name?: string; email?: string };
        candidates?: { name?: string }[];
      }[];
      at_risk_total?: number;
      pickups?: { name: string; tasks?: { title?: string }[] }[];
      pickups_total?: number;
      idle_total?: number;
    };
  };
}

/**
 * ⚠️ Every interpolated value is customer-chosen — a report name and project
 * names are typed by a member. The same escape `inviteEmail` uses, and for the
 * same reason: an org name from the browser must not put arbitrary markup into
 * a message we send from our own verified sender.
 */
function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/** "29 Jun – 20 Sep 2026", built without `new Date()`. */
const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");

function day(iso: string): string {
  // ⚠️ Parsed by hand. These are floating calendar dates, and
  // `new Date("2026-09-20")` reads midnight UTC — a day west of Greenwich the
  // report would name the wrong week.
  const [y, m, d] = iso.split("-");
  return `${Number(d)} ${MONTHS[Number(m) - 1]} ${y}`;
}

export function periodLabel(from: string, to: string): string {
  const [fy, fm, fd] = from.split("-");
  const [ty, tm, td] = to.split("-");
  const tail = `${MONTHS[Number(tm) - 1]} ${ty}`;
  // ⚠️ Say each part ONCE. "7 Sep – 13 Sep 2026" repeats a month the reader
  // already has, and a subject line is the one place that costs something:
  // mail clients truncate it, and the repeated word pushes out the year.
  if (fy === ty && fm === tm) return `${Number(fd)} – ${Number(td)} ${tail}`;
  if (fy === ty) {
    return `${Number(fd)} ${MONTHS[Number(fm) - 1]} – ${Number(td)} ${tail}`;
  }
  return `${day(from)} – ${day(to)}`;
}

/** Hours as a person reads them. Mirrors the panel, deliberately. */
function duration(hours: number | null | undefined): string {
  if (hours === null || hours === undefined) return "not measured";
  if (hours < 1) return "under an hour";
  if (hours < 48) return `${Math.round(hours)} hours`;
  return `${Math.round(hours / 24)} days`;
}

/**
 * WS-27bn R3a. A date from the outlook, which may be a full timestamp.
 * `day` splits on "-", so it reads the calendar date only.
 */
function dateOnly(iso: string): string {
  return day(iso.slice(0, 10));
}

/** The outlook's verdict, in words. The server decides it. */
const OUTLOOK_VERDICT: Record<string, string> = {
  converging: "converging",
  // WS-27bn RA-6. Two reasons now (work arrives as fast, or past the cap),
  // and the server's sentence under the heading says which.
  not_converging: "not converging",
  no_history: "not enough history",
  nothing_left: "nothing open",
};

/**
 * The hygiene kinds, in the server's order, with the panel's words.
 * `app/projects/lib/hygiene.test.ts` holds them equal to `HYGIENE_KINDS`.
 */
export const HYGIENE_WORDS: readonly [string, string][] = [
  ["no_assignee", "No assignee"],
  ["no_due_date", "No due date"],
  ["no_estimate", "No estimate"],
  ["stale_in_progress", "Stale in progress"],
];

/**
 * WS-27bn R3d. The status of a pulse card, in words. The five pills are the
 * People dashboard's `PILL_LABEL`, and `on_leave` is "On leave".
 * `app/projects/lib/pulse.test.ts` holds this map equal to `PILL_LABEL`.
 */
export const PULSE_STATUS_WORDS: Readonly<Record<string, string>> = {
  on_leave: "On leave",
  behind: "Behind",
  at_risk: "At risk",
  overloaded: "Overloaded",
  idle: "Idle",
  on_track: "On track",
};

/**
 * WS-27bn R3d. A help reason, in words. The panel, the email and the chat
 * card (`views.py` `HELP_REASON_WORDS`) say the same words.
 */
export const HELP_REASON_WORDS: Readonly<Record<string, string>> = {
  blocked: "Blocked",
  stale: "Stale",
  waiting_overdue: "Waiting past its date",
};

/** WS-27bn R5a. The hidden line as an email note, or no note. */
function hiddenNotes(n: number | null | undefined): string[] {
  const line = hiddenPeopleLine(n);
  return line ? [line] : [];
}

/**
 * WS-27bn R3d and R5a. "This report hides N other people", or null when
 * the report hides nobody. The panels, the email and the chat card
 * (`reads.py` `hidden_people_line`) print these words.
 *
 * `noun` fits the surface. The email and the report table say "report".
 * The panels say "view", because the Analytics app mounts them too. The
 * rest of the words have this one source.
 *
 * `hint` (`projects_reports.md` §6.5 item 16) is one sentence after the shared
 * words, which says what the reader can do. The builder passes it. The
 * email and the chat pass none, so their words do not change.
 */
export function hiddenPeopleLine(
  n: number | null | undefined,
  noun: "report" | "view" = "report",
  hint?: string | null,
): string | null {
  if (typeof n !== "number" || !Number.isInteger(n) || n <= 0) return null;
  const line = `This ${noun} hides ${n} other ${n === 1 ? "person" : "people"}`;
  return hint ? `${line}. ${hint}` : line;
}

/**
 * WS-27bn R5a repair. What an empty panel says. When the server removed
 * every row that a reader may not see, the scope is NOT empty, so the panel
 * says that the reader can see no rows, and the hidden line counts the rest.
 */
export function emptyPanelLine(
  n: number | null | undefined,
  empty: string,
): string {
  return hiddenPeopleLine(n) ? "You can see no rows here." : empty;
}

/** How many project lines a message carries before it stops being readable. */
export const MAX_EMAIL_ROWS = 10;

/** How many cells a text bar has. */
export const TEXT_BAR_WIDTH = 10;

/**
 * WS-27bn R2b — a bar an email can carry: full blocks (U+2588) for `value`,
 * light shade (U+2591) for the rest of `of`.
 *
 * ⚠️ **It draws two server figures and computes neither.** The only
 * arithmetic is the cell count, the email's version of a bar width. The
 * figures print beside the bar, so the bar is never the only carrier: a
 * client that drops the glyphs, or a PDF font without them, still says
 * "4 of 17".
 *
 * A value above `of` fills the bar and stops. A value above zero shows one
 * cell at least, because an empty bar reads as nothing. With `of` at zero
 * or below, the bar is all light shade.
 */
export function textBar(value: number, of: number, width = TEXT_BAR_WIDTH): string {
  if (!Number.isFinite(value) || !Number.isFinite(of) || of <= 0 || value <= 0) {
    return "\u2591".repeat(width);
  }
  const cells = Math.min(width, Math.max(1, Math.round((value / of) * width)));
  return "\u2588".repeat(cells) + "\u2591".repeat(width - cells);
}

/** A person-readable figure: "12.5", never "12.500000001". */
function figure(value: number): string {
  return Number.isInteger(value) ? String(value) : String(Number(value.toFixed(1)));
}

/**
 * One section of a report, as words. Built ONCE by {@link reportLayout} and
 * drawn three ways: the email's text and HTML ({@link reportEmail}) and the
 * downloaded Markdown and PDF ({@link reportDocument}).
 *
 * ⚠️ **This is the one formatter (WS-27bm S8).** The Reports download and the
 * chat's report card write their files from this layout, so a file and an
 * email of one render cannot disagree. The gateway's PDF route lays out the
 * HTML it is given and formats nothing.
 */
export interface ReportPart {
  /** The headline. `lead` is bold when `strong`, and `extra` follows it. */
  head: { lead: string; strong?: boolean; extra?: string };
  /** One line per row. Member strings are raw here and escaped per renderer. */
  items: string[];
  /** Lines after the rows: a cut list admitted, an HR note. */
  notes: string[];
}

export interface ReportLayout {
  title: string;
  period: string;
  scope: string;
  parts: ReportPart[];
}

/**
 * The line under a list that the email cut, or none (R5f round 2, item 6).
 * `total` is every row, and `shown` is the rows printed.
 */
function moreNote(total: number, shown: number, noun: string): string[] {
  const more = total - shown;
  return more > 0 && shown > 0 ? [`…and ${more} more ${noun}`] : [];
}

/** EM-13b. The name of the picture of all projects. */
export const ALL_PROJECTS_PART = "Each project";

/**
 * EM-13b. The section `all_projects` as words: the answer, then one row for each
 * project. The sentence of a project says its state, so the row has no state word.
 */
function allProjectsParts(all: AllProjectsWords, maxRows: number): ReportPart[] {
  const clear = clearNote("all_projects", all);
  if (clear.length) {
    return [{ head: { lead: sectionName("all_projects"), strong: true }, items: [], notes: clear }];
  }
  const answer: ReportPart = {
    head: { lead: all.answer, strong: true },
    items: [],
    notes: all.summary ? [all.summary] : [],
  };
  if (all.projects.length === 0) return [answer];
  const rows = all.projects.slice(0, maxRows);
  const rest = (all.total ?? 0) - rows.length;
  return [
    answer,
    {
      head: { lead: ALL_PROJECTS_PART, strong: true },
      items: rows.map((p) => `${p.name}: ${p.answer} ${p.progress}.`),
      // One count of the rest. The line of the server counts after its own cut.
      notes:
        rest > 0 ? [`…and ${rest} more ${rest === 1 ? "project" : "projects"}`] : all.lines,
    },
  ];
}

/** EM-13a. The four parts under the answer, in their order, with their names. */
export const MILESTONE_PARTS = {
  plan: "The plan",
  holds: "What holds it up",
  changed: "What changed",
  effort: "Where the effort went",
} as const;

/**
 * EM-13a. The section `milestones` as words: the answer, then each part.
 *
 * ⚠️ The answer is its own headline, with no section name before it, because
 * the message opens with it. The state is a word and never a colour, and no
 * part draws a chart.
 */
function milestoneParts(plan: MilestoneReportWords, maxRows: number): ReportPart[] {
  const clear = clearNote("milestones", plan);
  if (clear.length) {
    return [{ head: { lead: sectionName("milestones"), strong: true }, items: [], notes: clear }];
  }
  const answer: ReportPart = {
    head: { lead: plan.answer, strong: true },
    items: [],
    notes: plan.summary ? [plan.summary] : [],
  };
  const part = (
    lead: string,
    rows: string[],
    lines: string[],
    extra?: string,
    cap: number = maxRows,
  ): ReportPart => ({
    head: { lead, strong: true, extra },
    items: rows.slice(0, cap),
    notes: [...moreNote(rows.length, Math.min(rows.length, cap), "rows"), ...lines],
  });
  const { holds_up: holds, changed, effort } = plan;
  return [
    answer,
    part(
      MILESTONE_PARTS.plan,
      plan.milestones.map((m) => `${m.title}: ${m.state ? `${m.state.word}. ` : ""}${m.facts}`),
      plan.lines,
    ),
    part(
      MILESTONE_PARTS.holds,
      holds.rows.map((t) => `${t.title}: ${t.note} · ${t.milestone_words} · ${t.owner}`),
      holds.lines,
      undefined,
      // The server sends 20 rows at most, and the last one can be the task that
      // a state names. So this part has no second cut.
      Infinity,
    ),
    part(
      MILESTONE_PARTS.changed,
      changed.rows.map(
        (c) => `${c.title} ${c.text}${c.span ? `, ${c.span}` : ""}.${c.detail ? ` ${c.detail}.` : ""}`,
      ),
      changed.lines,
      plan.period,
    ),
    part(
      MILESTONE_PARTS.effort,
      effort.rows.map((e) => `${e.title}: ${e.count}`),
      [effort.line, ...effort.lines],
    ),
  ];
}

/** EM-13d. The names of the parts of `date_moves`, for the app and the email. */
export const DATE_MOVES_PARTS = { each: "Each milestone", moves: "Each move" } as const;

/**
 * EM-13d. The section `date_moves` as words: the answer, one row for each
 * milestone, then each move. An email draws no line, so it says the two dates.
 */
function dateMovesParts(back: DateMovesWords, maxRows: number): ReportPart[] {
  const clear = clearNote("date_moves", back);
  if (clear.length) {
    return [{ head: { lead: sectionName("date_moves"), strong: true }, items: [], notes: clear }];
  }
  const part = (lead: string, rows: string[], lines: string[], extra?: string): ReportPart => ({
    head: { lead, strong: true, extra },
    items: rows.slice(0, maxRows),
    notes: [...moreNote(rows.length, Math.min(rows.length, maxRows), "rows"), ...lines],
  });
  const { milestones, moves } = back;
  return [
    { head: { lead: back.answer, strong: true }, items: [], notes: back.summary ? [back.summary] : [] },
    ...(milestones.length > 0 || back.lines.length > 0
      ? [
          part(
            DATE_MOVES_PARTS.each,
            milestones.map((m) => `${m.title}: ${m.facts}${m.state ? ` ${m.state.word} now.` : ""}`),
            back.lines,
          ),
        ]
      : []),
    ...(moves.rows.length > 0
      ? [
          part(
            DATE_MOVES_PARTS.moves,
            moves.rows.map(
              (m) => `${m.title} ${m.text}, ${m.span}. ${m.detail}.${m.around ? ` ${m.around}` : ""}`,
            ),
            moves.lines,
            back.period,
          ),
        ]
      : []),
  ];
}

/** EM-13e. The names of the parts of `client_update`. The client reads them. */
export const CLIENT_UPDATE_PARTS = {
  note: "A note from us",
  done: "Done",
  next: "Coming next",
  ask: "What we need from you",
} as const;

/** The lines of a text that a person wrote, with no blank one. */
function written(text: string): string[] {
  return text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
}

/** EM-13e. The client update: the answer, the note, the two lists and the ask. */
function clientUpdateParts(update: ClientUpdateWords): ReportPart[] {
  const list = (lead: string, { rows, lines }: ClientUpdateList): ReportPart[] =>
    rows.length === 0
      ? []
      : [
          {
            head: { lead, strong: true },
            items: rows.map((r) => (r.when ? `${r.title}: ${r.when}` : r.title)),
            notes: lines,
          },
        ];
  const text = (lead: string, value: string): ReportPart[] => {
    const notes = written(value);
    return notes.length === 0 ? [] : [{ head: { lead, strong: true }, items: [], notes }];
  };
  const parts = [
    ...(update.answer ? [{ head: { lead: update.answer, strong: true }, items: [], notes: [] }] : []),
    ...text(CLIENT_UPDATE_PARTS.note, update.note),
    ...list(CLIENT_UPDATE_PARTS.done, update.done),
    ...list(CLIENT_UPDATE_PARTS.next, update.next),
    ...text(CLIENT_UPDATE_PARTS.ask, update.ask),
  ];
  return parts.length > 0
    ? parts
    : [
        {
          head: { lead: sectionName("client_update"), strong: true },
          items: [],
          notes: [SECTION_CLEAR_LINES.client_update],
        },
      ];
}

/**
 * The words of one rendered report, in order. It formats and never computes:
 * every number is the render route's.
 *
 * `maxRows` caps each list. An email carries {@link MAX_EMAIL_ROWS}. A
 * download passes `Infinity`, because a file is the whole of the report.
 *
 * ⚠️ **A period-free render says "As of [day]", as the screen does.** When no
 * section of the render reads the period, the period line is the day of the
 * render. `periodFree` and `asOfDay` in `reportBuilder.ts` are the one rule,
 * so the email, the file and the screen cannot disagree. `now` is the day of
 * the render when the server sends none.
 */
export function reportLayout(
  rendered: RenderedReport,
  maxRows: number = MAX_EMAIL_ROWS,
  now: Date = new Date(),
): ReportLayout {
  const { report, sections } = rendered;
  const parts: ReportPart[] = [];

  if (sections.client_update) {
    // ⚠️ EM-13e. A client reads this page. So no other section joins it, also
    // when a body holds one, and the scope is the name of the project.
    return {
      title: report.name,
      period: periodLabel(rendered.period_start, rendered.period_end),
      scope: sections.client_update.project,
      parts: clientUpdateParts(sections.client_update),
    };
  }

  if (sections.all_projects) parts.push(...allProjectsParts(sections.all_projects, maxRows));
  if (sections.milestones) parts.push(...milestoneParts(sections.milestones, maxRows));
  if (sections.date_moves) parts.push(...dateMovesParts(sections.date_moves, maxRows));

  const fin = sections.finished;
  if (fin) {
    const rows = fin.projects.slice(0, maxRows);
    const notes: string[] = [];
    // ⚠️ Said out loud when the list is cut. A truncated list that does not
    // admit it reads as the whole of the work.
    if (rows.length && fin.projects.length > rows.length) {
      notes.push(`…and ${fin.projects.length - rows.length} more projects`);
    }
    notes.push(...clearNote("finished", fin));
    parts.push({
      head: {
        lead: `${sectionName("finished")}: ${fin.total_completed}`,
        strong: true,
        extra: fin.total_cancelled ? `${fin.total_cancelled} cancelled` : undefined,
      },
      items: rows.map(
        (p) =>
          `${p.name}: ${p.completed}` +
          (p.cancelled ? ` (${p.cancelled} cancelled)` : "") +
          ` · ${textBar(p.completed, fin.total_completed)}` +
          ` ${p.completed} of ${fin.total_completed}`,
      ),
      notes,
    });
  }

  const thr = sections.throughput;
  if (thr) {
    // The denominator travels with the median. A median over four tasks and a
    // median over four hundred are not the same claim.
    parts.push({
      head: {
        lead:
          `${sectionName("throughput")}: median ${duration(thr.median_hours)}` +
          ` (over ${thr.measured} measured)`,
      },
      // One bar a week, scaled to the busiest week, with no "of": a week's
      // count is not a share of anything.
      //
      // ⚠️ The running week is the LAST bar (the route's `weekly_sql` always
      // ends on it). It is part-way through, so on a Monday it reads 0. The
      // in-app panel dims it, and the text says "so far" in its place. The
      // list keeps the NEWEST weeks when `maxRows` cuts it, so the running
      // week is never the one that goes.
      items: (() => {
        const all = thr.series ?? [];
        const weeks = maxRows >= all.length ? all : all.slice(all.length - Math.max(0, maxRows));
        const peak = Math.max(0, ...weeks.map((w) => w.completed));
        return weeks.map(
          (w, i) =>
            `Week of ${day(w.week_start)}: ${textBar(w.completed, peak)} ${w.completed}` +
            (i === weeks.length - 1 ? " so far" : ""),
        );
      })(),
      notes: [
        ...moreNote(
          (thr.series ?? []).length,
          Math.min((thr.series ?? []).length, maxRows),
          "earlier weeks",
        ),
        ...clearNote("throughput", thr),
      ],
    });
  }

  const out = sections.outlook;
  if (out) {
    // ⚠️ Words and the server's figures only. No date is computed here, and
    // a verdict with no forecast date prints no date line at all.
    const v = out.velocity ?? {};
    const p = out.plan ?? {};
    const items: string[] = [];
    // WS-27bn RA-6. The server's sentence first (§6.8 E5): the 50% and 85%
    // dates, or why there is no date. An older server sends none.
    if (typeof v.summary === "string" && v.summary) items.push(v.summary);
    if (p.planned_finish) {
      items.push(
        `Planned finish: ${dateOnly(p.planned_finish)}` +
          (typeof p.dated === "number" && typeof p.tasks === "number"
            ? ` (${p.dated} of ${p.tasks} open tasks carry a due date)`
            : ""),
      );
    }
    if (v.finish_date) items.push(`Forecast finish: ${dateOnly(v.finish_date)}`);
    if (v.p85_date) items.push(`85% finish: ${dateOnly(v.p85_date)}`);
    if (typeof p.slip_days === "number") {
      const n = Math.abs(p.slip_days);
      items.push(
        p.slip_days === 0
          ? "On the plan date"
          : `${n} ${n === 1 ? "day" : "days"} ${p.slip_days > 0 ? "late" : "early"}`,
      );
    }
    if (
      typeof v.finished_per_week === "number" &&
      typeof v.created_per_week === "number"
    ) {
      items.push(
        `Finishing ${figure(v.finished_per_week)} a week, adding` +
          ` ${figure(v.created_per_week)} a week` +
          (typeof v.weeks_sampled === "number"
            ? `, over ${v.weeks_sampled} weeks`
            : ""),
      );
    }
    parts.push({
      head: {
        lead: `${sectionName("outlook")}: ${OUTLOOK_VERDICT[v.verdict ?? ""] ?? "no forecast"}`,
        strong: true,
        extra:
          typeof v.remaining_tasks === "number"
            ? `${v.remaining_tasks} open`
            : undefined,
      },
      items,
      notes: clearNote("outlook", out),
    });
  }

  const stuck = sections.stuck;
  if (stuck) {
    // R5f round 2 (item 5). The section prints whenever the report holds it:
    // blocked work with nothing overdue is still stuck work. The blocked list
    // is the route's, from `blocked_body`.
    const overdue = stuck.overdue.slice(0, maxRows);
    const blocked = (stuck.blocked ?? []).slice(0, maxRows);
    const blockedTotal = stuck.blocked_total ?? blocked.length;
    parts.push({
      head: {
        lead: `${sectionName("stuck")}: ${stuck.overdue_total} overdue`,
        strong: true,
        extra: blockedTotal > 0 ? `${blockedTotal} blocked` : undefined,
      },
      items: [
        ...overdue.map(
          (o) =>
            `${o.name}: ${o.overdue} · ${textBar(o.overdue, stuck.overdue_total)}` +
            ` ${o.overdue} of ${stuck.overdue_total}`,
        ),
        ...blocked.map(
          (b) => `Blocked: ${b.task_number ? `#${b.task_number} ` : ""}${b.title}`,
        ),
      ],
      notes: [
        ...moreNote(stuck.overdue.length, overdue.length, "projects"),
        ...moreNote(blockedTotal, blocked.length, "blocked tasks"),
        ...clearNote("stuck", stuck),
      ],
    });
  }

  const load = sections.load;
  if (load) {
    const shownLoad = Math.min(load.people.length, maxRows);
    // WS-27bn RA-6. "Needs an owner": first when it leads the open work,
    // last when it does not (§6.8 B). The server decides both.
    const owner = load.needs_owner;
    const ownerLine =
      owner && owner.total > 0
        ? [`Needs an owner: ${owner.total} with no assignee and no open run`]
        : [];
    parts.push({
      head: { lead: `${sectionName("load")}: ${load.total_tasks}` },
      items: [
        ...(owner?.leads ? ownerLine : []),
        ...load.people
          .slice(0, maxRows)
          // ⚠️ The bar is "overdue of open_tasks", never "of total_tasks". The
          // rows per person add up to more than the total, because a task with
          // two assignees is on both plates.
          .map(
            (p) =>
              `${p.assignee ?? "Unassigned"}: ${p.open_tasks}` +
              (p.overdue ? ` (${p.overdue} overdue)` : "") +
              ` · ${textBar(p.overdue, p.open_tasks)}` +
              ` ${p.overdue} of ${p.open_tasks} overdue`,
          ),
        ...(owner?.leads ? [] : ownerLine),
      ],
      // WS-27bn R5a. The rows this reader may not see, counted. R5f round 1:
      // a clear section says so in the words of the screen.
      notes: [
        // The email's cut, or the server's cut of the rows when it is larger.
        ...moreNote(
          Math.max(load.people.length, (load.people_total ?? 0) - (load.hidden_people ?? 0)),
          shownLoad,
          "people",
        ),
        ...hiddenNotes(load.hidden_people),
        ...clearNote("load", load),
      ],
    });
  }

  const cap = sections.capacity;
  if (cap) {
    parts.push({
      head: {
        lead: `${sectionName("capacity")} (next ${cap.horizon_days} days): ${cap.total_tasks} open`,
      },
      items: cap.people.slice(0, maxRows).map((p) => {
        const who =
          p.kind === "unassigned" || !p.assignee
            ? "Unassigned"
            : personDisplayName(p.name, p.assignee);
        // ⚠️ The spare figure is the server's, verbatim, and it is printed
        // ONLY when the server said the hours mean something. A missing figure
        // is "no hours", never "0h" — zero reads as free.
        const hoursPart =
          p.hours_basis && typeof p.spare_hours_horizon === "number"
            ? `, ${p.spare_hours_horizon}h spare`
            : p.hours_basis === false
              ? ", no hours"
              : "";
        // The bar only with the HR half and `hours_basis`, as on screen. The
        // text states both figures, because a bar clips above 100 percent.
        const barPart =
          p.hours_basis &&
          typeof p.committed_hours_horizon === "number" &&
          typeof p.working_hours_horizon === "number"
            ? ` · ${textBar(p.committed_hours_horizon, p.working_hours_horizon)}` +
              ` ${figure(p.committed_hours_horizon)} of ${figure(p.working_hours_horizon)} h committed`
            : "";
        return `${who}: ${p.open_tasks} open${hoursPart}${barPart}`;
      }),
      notes: [
        ...moreNote(cap.people.length, Math.min(cap.people.length, maxRows), "people"),
        ...(cap.hr_visible ? [] : [CAPACITY_HR_HINT]),
        ...hiddenNotes(cap.hidden_people),
        ...clearNote("capacity", cap),
      ],
    });
  }

  const pulse = sections.pulse;
  if (pulse) {
    // WS-27bn R3d. One line a card, with no colour. The status is words.
    // The bar draws two server figures: committed of working hours this
    // week when the row carries them, else overdue of open tasks. A row
    // without its HR half has no status, so the line prints none.
    const items = pulse.rows.slice(0, maxRows).map((r) => {
      const who = r.assignee ? personDisplayName(r.name, r.assignee) : (r.name ?? "");
      const status =
        typeof r.status === "string"
          ? ` · ${PULSE_STATUS_WORDS[r.status] ?? r.status}`
          : "";
      const bar =
        r.hours_basis &&
        typeof r.committed_hours_this_week === "number" &&
        typeof r.working_hours_this_week === "number"
          ? ` · ${textBar(r.committed_hours_this_week, r.working_hours_this_week)}` +
            ` ${figure(r.committed_hours_this_week)} of` +
            ` ${figure(r.working_hours_this_week)} h this week`
          : ` · ${textBar(r.overdue, r.open_tasks)} ${r.overdue} of ${r.open_tasks} overdue`;
      const focus = ` · ${r.focus_total} focus`;
      const waiting =
        typeof r.waiting_count === "number" && r.waiting_count > 0
          ? ` · ${r.waiting_count} waiting past the date`
          : "";
      const help = r.help_reasons.length
        ? ` · Needs help: ${r.help_reasons.map((h) => HELP_REASON_WORDS[h] ?? h).join(", ")}`
        : "";
      return `${who}${status}: ${r.open_tasks} open${bar}${focus}${waiting}${help}`;
    });
    const notes: string[] = [];
    // The server already cuts an admin's rows to MAX_PEOPLE, so the rows
    // sent do not count everybody. The count is two server figures less
    // the lines shown: people_total - hidden_people - items.length. The
    // hidden people have their own line below.
    const more = pulse.people_total - pulse.hidden_people - items.length;
    if (more > 0) {
      notes.push(`…and ${more} more ${more === 1 ? "person" : "people"}`);
    }
    const hidden = hiddenPeopleLine(pulse.hidden_people);
    if (hidden) notes.push(hidden);
    if (pulse.help_note) notes.push(pulse.help_note);
    notes.push(...clearNote("pulse", pulse));
    parts.push({
      head: { lead: `${sectionName("pulse")}: ${pulse.people_total} people`, strong: true },
      items,
      notes,
    });
  }

  const wait = sections.waiting;
  if (wait) {
    // WS-27bn RA-3. The server's summary first, then each list with its
    // rows up to `maxRows`, then what the cut left out. No colour and no
    // bar: a wait is not a share of anything.
    const items: string[] = [];
    const notes: string[] = [];
    for (const list of waitingLists(wait, (e) => personDisplayName(null, e))) {
      if (list.total === 0) continue;
      items.push(`${list.heading}: ${list.total}`);
      const shown = list.rows.slice(0, maxRows);
      for (const r of shown) items.push(`  ${r.label} · ${r.detail}`);
      if (list.total > shown.length && shown.length > 0) {
        items.push(`  …and ${list.total - shown.length} more`);
      }
    }
    const answer = answerLine(wait);
    if (answer) notes.push(answer);
    // A clear section says its line once, in the note, as the others do.
    const clear = clearNote("waiting", wait);
    notes.push(...clear);
    parts.push({
      head: {
        lead: clear.length ? sectionName("waiting") : `${sectionName("waiting")}: ${wait.summary}`,
        strong: true,
      },
      items,
      notes,
    });
  }

  const runs = sections.agent_runs;
  if (runs) {
    // WS-27bn RA-4. The server's summary first, then the outcomes and the
    // success rate, then each list with its rows up to `maxRows`. No colour
    // and no bar: an email renders outside the theme.
    const items: string[] = [];
    const notes: string[] = [];
    const clear = clearNote("agent_runs", runs);
    if (!clear.length) {
      const trend = successTrend(runs);
      items.push(
        `${outcomeLine(runs)} in ${runs.days} days · success rate ${successFigure(runs)}` +
          (trend ? `, ${trend}` : "")
      );
      const lists = [
        { heading: "Silent now", total: runs.silent_total, rows: silentLines(runs, (e) => personDisplayName(null, e)) },
        { heading: "Runs of 4 hours or more", total: runs.long_total, rows: longLines(runs, (e) => personDisplayName(null, e)) },
      ];
      for (const list of lists) {
        if (list.total === 0) continue;
        items.push(`${list.heading}: ${list.total}`);
        const shown = list.rows.slice(0, maxRows);
        for (const r of shown) items.push(`  ${r.label} · ${r.detail}`);
        if (list.total > shown.length && shown.length > 0) {
          items.push(`  …and ${list.total - shown.length} more`);
        }
      }
    }
    // A clear section says its line once, in the note, as the others do.
    notes.push(...clear);
    parts.push({
      head: {
        lead: clear.length ? sectionName("agent_runs") : `${sectionName("agent_runs")}: ${runs.summary}`,
        strong: true,
      },
      items,
      notes,
    });
  }

  const quality = sections.quality;
  if (quality) {
    // WS-27bn RA-5. The server's summary first, then the merge rate, the
    // rework of both groups and the failing pull requests up to `maxRows`.
    // No colour and no bar: an email renders outside the theme.
    const items: string[] = [];
    const notes: string[] = [];
    const clear = clearNote("quality", quality);
    if (!clear.length) {
      const trend = mergeTrend(quality);
      items.push(
        `Merge rate ${mergeFigure(quality)}` +
          (trend ? `, ${trend}` : "") +
          ` · ${quality.prs.merged} merged · ${quality.prs.closed} closed, not merged · ${quality.prs.open} open now`
      );
      for (const g of REWORK_GROUPS) {
        const r = quality.rework.reopened[g.key];
        items.push(
          `Reopened after ${g.noun}: ${reopenedFigure(r)} finishes (${reopenedRate(r)}) · ${reopenedTasks(r)} · ${reopenedBefore(r)}`
        );
      }
      items.push(retriedLine(quality));
      if (quality.checks.merged_red > 0) {
        items.push(`Merged while red: ${quality.checks.merged_red}`);
      }
      if (quality.checks.failing_total > 0) {
        items.push(`Checks fail now: ${quality.checks.failing_total}`);
        const shown = failingLines(quality, (e) => personDisplayName(null, e)).slice(0, maxRows);
        for (const r of shown) items.push(`  ${r.label} · ${r.detail}`);
        if (quality.checks.failing_total > shown.length && shown.length > 0) {
          items.push(`  …and ${quality.checks.failing_total - shown.length} more`);
        }
      }
    }
    // A clear section says its line once, in the note, as the others do.
    notes.push(...clear);
    parts.push({
      head: {
        lead: clear.length ? sectionName("quality") : `${sectionName("quality")}: ${quality.summary}`,
        strong: true,
      },
      items,
      notes,
    });
  }

  const hyg = sections.hygiene;
  if (hyg) {
    // One text bar a kind, "n of open_total", then its rows up to `maxRows`.
    // The counts are the server's, and each bar draws two of them.
    const items: string[] = [];
    const notes: string[] = [
      ...clearNote("hygiene", hyg),
      "A task can miss more than one thing, so the counts do not add up to the open total.",
    ];
    for (const [kind, label] of HYGIENE_WORDS) {
      const n = hyg.by_kind?.[kind];
      if (typeof n !== "number") continue;
      items.push(
        `${label}: ${n} · ${textBar(n, hyg.open_total)} ${n} of ${hyg.open_total}`,
      );
      const rows = (hyg.rows ?? []).filter((r) => r.kind === kind);
      const shown = rows.slice(0, maxRows);
      for (const r of shown) {
        items.push(`  ${r.title}${r.project_name ? ` · ${r.project_name}` : ""}`);
      }
      if (n > shown.length && shown.length > 0) {
        items.push(`  …and ${n - shown.length} more`);
      }
    }
    parts.push({
      head: {
        lead: `${sectionName("hygiene")}: ${hyg.open_total} open`,
        strong: true,
        extra:
          typeof hyg.stale_days === "number"
            ? `stale after ${hyg.stale_days} days`
            : undefined,
      },
      items,
      notes,
    });
  }

  const conf = sections.conflicts;
  if (conf) {
    // ⚠️ The sentence is the server's, verbatim, and it carries task titles
    // a member typed. Every renderer escapes it like any other member string.
    parts.push({
      head: { lead: `${sectionName("conflicts")}: ${conf.total}` },
      items: conf.rows
        .slice(0, maxRows)
        .map((r) => `${r.severity === "high" ? "High" : "Medium"}: ${r.sentence}`),
      notes: [
        ...moreNote(conf.rows.length, Math.min(conf.rows.length, maxRows), "conflicts"),
        ...(conf.hr_visible ? [] : [CONFLICTS_HR_HINT]),
        ...hiddenNotes(conf.hidden_people),
        ...clearNote("conflicts", conf),
      ],
    });
  }

  const reb = sections.rebalance;
  if (reb && reb.hr_visible === false) {
    // ⚠️ The title and one line, and no rows. A helper names who holds which
    // skill, and a zero here would read as "nobody is at risk". H-186 item 3:
    // the part keeps its title, as every other part does.
    parts.push({
      head: { lead: sectionName("rebalance"), strong: true },
      items: [],
      notes: [REBALANCE_HR_HINT],
    });
  } else if (reb) {
    // Words and the server's names only. No colour and no bar: a helper is
    // not a share of anything.
    const tasks = (reb.at_risk ?? []).slice(0, maxRows);
    const people = (reb.pickups ?? []).slice(0, maxRows);
    const notes: string[] = [];
    if (typeof reb.at_risk_total === "number" && reb.at_risk_total > tasks.length) {
      notes.push(`…and ${reb.at_risk_total - tasks.length} more tasks at risk`);
    }
    if (typeof reb.pickups_total === "number" && reb.pickups_total > people.length) {
      notes.push(`…and ${reb.pickups_total - people.length} more people who could take work`);
    }
    notes.push(...clearNote("rebalance", reb));
    parts.push({
      head: {
        lead: `${sectionName("rebalance")}: ${reb.at_risk_total ?? tasks.length} at risk`,
        strong: true,
        extra:
          typeof reb.idle_total === "number" ? `${reb.idle_total} idle` : undefined,
      },
      items: [
        ...tasks.map((t) => {
          const helpers = (t.candidates ?? [])
            .slice(0, 3)
            .map((c) => c.name)
            .filter(Boolean)
            .join(", ");
          return (
            `${t.title} — held by ${t.holder?.email ? personDisplayName(t.holder.name, t.holder.email) : t.holder?.name || "somebody"}` +
            `, due ${t.due_on ? day(t.due_on.slice(0, 10)) : "with no date"}` +
            `: helpers ${helpers || "none"}`
          );
        }),
        ...people.map(
          (p) =>
            `${p.name} could take: ` +
            (p.tasks ?? []).map((t) => t.title).filter(Boolean).join(", "),
        ),
      ],
      notes,
    });
  }

  const asOf = renderAsOf(rendered, now);
  return {
    title: report.name,
    period: asOf
      ? `As of ${shortDate(asOf)}`
      : periodLabel(rendered.period_start, rendered.period_end),
    scope:
      report.scope === "portfolio" ? "Whole organization" : "This project",
    parts,
  };
}

/**
 * The day a period-free render is "as of", as `YYYY-MM-DD`, or `null` when a
 * section of the render reads the period. The sections are the ones the
 * render holds, because those are the ones the server drew.
 */
export function renderAsOf(rendered: RenderedReport, now: Date = new Date()): string | null {
  const drawn = Object.entries(rendered.sections)
    .filter(([, body]) => body !== undefined && body !== null)
    .map(([key]) => key);
  if (!periodFree({ sections: drawn, subject: null })) return null;
  return asOfDay(rendered.sections.pulse?.today, now);
}

function textOf(layout: ReportLayout): string {
  const lines: string[] = [layout.title, layout.period, ...(layout.scope ? [layout.scope] : []), ""];
  for (const part of layout.parts) {
    lines.push(
      part.head.lead + (part.head.extra ? ` (${part.head.extra})` : ""),
    );
    for (const item of part.items) lines.push(`  ${item}`);
    for (const note of part.notes) lines.push(`  ${note}`);
    lines.push("");
  }
  return lines.join("\n").trimEnd();
}

function htmlOf(layout: ReportLayout): string {
  const blocks: string[] = [
    `<h2>${escapeHtml(layout.title)}</h2>`,
    `<p>${[layout.period, layout.scope].filter(Boolean).map(escapeHtml).join(" · ")}</p>`,
  ];
  for (const part of layout.parts) {
    const lead = escapeHtml(part.head.lead);
    blocks.push(
      `<p>${part.head.strong ? `<strong>${lead}</strong>` : lead}` +
        (part.head.extra ? ` · ${escapeHtml(part.head.extra)}` : "") +
        `</p>`,
    );
    if (part.items.length) {
      blocks.push(
        `<ul>${part.items.map((i) => `<li>${escapeHtml(i)}</li>`).join("")}</ul>`,
      );
    }
    for (const note of part.notes) blocks.push(`<p>${escapeHtml(note)}</p>`);
  }
  // ⚠️ No style attribute, no colour, no table. See the module header.
  return `<div>${blocks.join("")}</div>`;
}

/**
 * A member string made inert in Markdown. A project named `*Q3*` must print
 * its asterisks, not turn italic, and a `[link](…)` in a title must not become
 * a link in the file.
 */
export function escapeMarkdown(value: string): string {
  return value.replace(/([\\`*_[\]<>#|])/g, "\\$1");
}

function markdownOf(layout: ReportLayout): string {
  const out: string[] = [
    `# ${escapeMarkdown(layout.title)}`,
    "",
    [layout.period, layout.scope].filter(Boolean).map(escapeMarkdown).join(" · "),
  ];
  for (const part of layout.parts) {
    const lead = escapeMarkdown(part.head.lead);
    out.push(
      "",
      (part.head.strong ? `**${lead}**` : lead) +
        (part.head.extra ? ` · ${escapeMarkdown(part.head.extra)}` : ""),
    );
    if (part.items.length) {
      out.push("", ...part.items.map((i) => `- ${escapeMarkdown(i)}`));
    }
    for (const note of part.notes) out.push("", escapeMarkdown(note));
  }
  return `${out.join("\n")}\n`;
}

/**
 * Subject, text and HTML for one rendered report.
 *
 * ⚠️ **The subject names the PERIOD, not the send date.** Two sends of one
 * weekly report are told apart by the week they describe. A subject reading
 * only "Weekly report" collapses in a threaded mail client, and the reader
 * opens last week's copy believing it is this week's.
 */
export function reportEmail(
  rendered: RenderedReport,
): { subject: string; text: string; html: string } {
  const layout = reportLayout(rendered, MAX_EMAIL_ROWS);
  return {
    subject: `${layout.title} — ${layout.period}`,
    text: textOf(layout),
    html: htmlOf(layout),
  };
}

/** EM-13e. One rendered report as plain text, with each row, for "Copy text". */
export function reportText(rendered: RenderedReport): string {
  return textOf(reportLayout(rendered, Infinity));
}

/** A file name no file system refuses: no slash, colon, quote or control. */
function fileSafe(value: string): string {
  const cleaned = value.replace(/[\\/:*?"<>|\x00-\x1f]+/g, "-").trim();
  return cleaned.slice(0, 120) || "report";
}

/**
 * One rendered report as a FILE (WS-27bm S8, spec `projects_ai_chat.md` §14):
 * the Markdown a member downloads, the HTML the gateway lays out as a PDF, and
 * the base name both files share.
 *
 * The same layout as the email, with every row: a file is the whole report,
 * and a cut list in a file is one nobody admits to.
 */
export function reportDocument(rendered: RenderedReport): {
  basename: string;
  markdown: string;
  html: string;
} {
  const layout = reportLayout(rendered, Infinity);
  const asOf = renderAsOf(rendered);
  return {
    basename: fileSafe(
      asOf
        ? `${layout.title} ${asOf}`
        : `${layout.title} ${rendered.period_start} to ${rendered.period_end}`,
    ),
    markdown: markdownOf(layout),
    html: htmlOf(layout),
  };
}

/**
 * Build the message and hand it to the injected transport.
 *
 * ⚠️ **ONE recipient per call, and the caller loops.** A single message with
 * many addresses in `to` discloses the recipient list to every reader, and a
 * report's audience is not public inside a company.
 *
 * ⚠️ **It REFUSES when the flag is off**, rather than quietly doing nothing.
 * A send path that returns success while sending nothing is how a scheduled
 * report is believed to be running for a month.
 */
export async function sendReportEmail(
  send: ResendSender,
  opts: { to: string; rendered: RenderedReport; env: ReportEmailEnv },
): Promise<void> {
  if (!isReportEmailEnabled(opts.env)) {
    throw new Error(
      "Report email is not armed on this deployment " +
        "(PROJECT_REPORT_EMAIL_ENABLED). Arming it is an owner decision.",
    );
  }
  if (opts.rendered.sections.client_update) {
    // EM-13e. A person copies a client update and sends it. The server refuses
    // its schedule too.
    throw new Error("A client update is never sent by Metorite.");
  }
  const { subject, text, html } = reportEmail(opts.rendered);
  await send({
    to: opts.to,
    from: emailOtpFrom(opts.env),
    subject,
    text,
    html,
  });
}
