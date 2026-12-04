/**
 * The Projects Home, as data (AH-3, task 5130, `navigation_shell.md` §4.6.7).
 *
 * Pure, with no React, so a test reaches each rule. `app/projects/home/page.tsx`
 * draws what these functions return, through the App Home frame
 * (`components/appHome/`).
 *
 * The rules:
 *
 * - **Every figure comes from a read** (§4.6.3 rule 1, D253.5). The portfolio
 *   summary (`GET /projects/summary`, widened by AH-2 and AH-3) is the one
 *   read of the header, the numbers, the places, Need attention and Recent.
 *   Active projects, Overdue tasks and Due in 7 days are `home_totals`: the
 *   server counts them over ONE set, which holds every project row. Need
 *   attention is the count of the rows that the rule below lists. The
 *   page sums nothing, and computes no health score.
 * - **A number links only to a list of exactly its set.** No page lists every
 *   active project, every overdue task or the work due in seven days, so
 *   those three tiles link nowhere. Need attention opens its list here.
 * - **Need attention is the rule of the chat** (`skill_projects.reads
 *   ._needs_attention`): overdue tasks, or a latest update at risk or off
 *   track. Each row says which. `pm_projects` has no due date, so "passed
 *   its due date" is not a reason (AH-2 audit).
 * - **The share done is the rule of `NodeDashboard`** (`completionPercent` in
 *   `progressWheel.ts`), and the bar is its `MixBar`. A space tile and the
 *   space roll-up that it opens can never disagree.
 * - **"Due in 7 days" names the read's rule.** `due_next_7d` is open work due
 *   from the reader's today to six days later. It is not the calendar week,
 *   so the label never says "this week".
 *
 * Fence: `projectsHome.test.ts`.
 */
import { HOME_LIMITS, HOME_LIST_ANCHOR, regionError, type HomeNumber, type HomeRow, type RegionRead } from "@/components/appHome/model";
import { relativeTime } from "@/lib/taskCard";
import { projectHealth } from "@/lib/statusAccent";

import { failedLines } from "@/lib/shell/myDay";
import type { NeedsApp, NeedsFeed, NeedsKind } from "@/lib/shell/needs";

import type { NodeSummary, PortfolioProjectRow, SummaryChild } from "./api";
import { personLabel } from "./grouping";
import { myTasksHref } from "./myTasks";
import { completionPercent } from "./progressWheel";

// ── Where each part goes ────────────────────────────────────────────────────

/** The route of the Projects Home. `nav.ts` names it as the `home` of Projects. */
export const PROJECTS_HOME_HREF = "/projects/home";

/** Reports opens on Overview: the space table, the load and the stuck work. */
export const REPORTS_HREF = "/projects?app=reports";

/** My tasks, on its All chip. "See all" of Needs me opens it (§4.6.7). */
export const MY_TASKS_HREF = myTasksHref("", "all");

/** The job of the header. The Projects page owns the form (`jobs.generated.ts`). */
export const NEW_PROJECT_HREF = "/projects?do=new-project";

/** A space or a project opens selected in Projects. A space draws its roll-up. */
export const nodeHref = (id: string): string => `/projects?project=${encodeURIComponent(id)}`;

/** A task opens in its panel in Projects. */
export const taskHref = (id: string): string => `/projects?task=${encodeURIComponent(id)}`;

/** The query value that shows every row of Need attention on the Home. */
export const ATTENTION_ALL = "all";

/** Need attention with every row, at its own title. */
export const ATTENTION_ALL_HREF = `${PROJECTS_HOME_HREF}?attention=${ATTENTION_ALL}#${HOME_LIST_ANCHOR}`;

/** The Need attention list on this page. The tile of the same name opens it. */
export const ATTENTION_HREF = `${PROJECTS_HOME_HREF}#${HOME_LIST_ANCHOR}`;

/** The rows of Need attention before "See all" (§4.6.7: a short list). */
export const ATTENTION_LIMIT = 5;

/** The label of the `due_next_7d` tile. The read counts seven days, not a week. */
export const DUE_SOON_LABEL = "Due in 7 days";

// ── The gate ────────────────────────────────────────────────────────────────

/**
 * Whether the Home draws (§4.6.6, D253.6). `APP_HOME_ORGS` arrives through
 * the shell read (`useAppHomeOn`). A failed read reads as off.
 *
 * - `wait`: the shell read has not answered yet. Draw no data, and read none.
 * - `on`: the flag holds the org. Draw the Home.
 * - `off`: the flag leaves the org out, or the shell does not read at all.
 *   The page sends the member to `/projects`, so nothing a member sees
 *   changes while the flag is off.
 */
export type HomeGate = "wait" | "on" | "off";

export function homeGate(a: {
  /** The shell read runs for this member (`useShellPrefs().enabled`). */
  enabled: boolean;
  /** The shell read of this page answered (`useShellPrefs().answered`). */
  answered: boolean;
  /** The flag, as the shell read said (`useAppHomeOn`). */
  appHome: boolean;
  /** The session or the access read still loads, so `enabled` can change. */
  settling: boolean;
}): HomeGate {
  if (a.appHome) return "on";
  if (a.enabled) return a.answered ? "off" : "wait";
  return a.settling ? "wait" : "off";
}

// ── Need attention ──────────────────────────────────────────────────────────

/** The health words of a latest update that put a project on the list. */
const ATTENTION_HEALTHS: ReadonlySet<string> = new Set(["at_risk", "off_track"]);

/** Why one project needs attention, or null when it does not. */
export interface AttentionWhy {
  overdue: number;
  /** `at_risk` or `off_track`, or null. */
  health: string | null;
}

export function attentionOf(row: PortfolioProjectRow): AttentionWhy | null {
  const overdue = row.overdue > 0 ? row.overdue : 0;
  const health = row.latest_update && ATTENTION_HEALTHS.has(row.latest_update.health) ? row.latest_update.health : null;
  if (overdue === 0 && health === null) return null;
  return { overdue, health };
}

/** The words of the reasons, as "3 overdue tasks · At risk". */
export function attentionWords(why: AttentionWhy): string {
  const parts: string[] = [];
  if (why.overdue > 0) parts.push(`${why.overdue} overdue ${why.overdue === 1 ? "task" : "tasks"}`);
  if (why.health) parts.push(projectHealth(why.health)?.label ?? why.health);
  return parts.join(" · ");
}

/**
 * The projects that need attention, most urgent first: off track, then at
 * risk, then the most overdue tasks. It ranks work, never people (§4.6.3
 * rule 6).
 */
export function needAttention(rows: readonly PortfolioProjectRow[]): { row: PortfolioProjectRow; why: AttentionWhy }[] {
  const rank = (h: string | null) => (h === "off_track" ? 0 : h === "at_risk" ? 1 : 2);
  return rows
    .map((row) => ({ row, why: attentionOf(row) }))
    .filter((x): x is { row: PortfolioProjectRow; why: AttentionWhy } => x.why !== null)
    .sort((a, b) => rank(a.why.health) - rank(b.why.health) || b.why.overdue - a.why.overdue || a.row.name.localeCompare(b.row.name));
}

// ── The figures ─────────────────────────────────────────────────────────────

/**
 * The four figures of the Numbers region and the header. Three are the
 * server's `home_totals`, and Need attention counts the rows that it lists.
 * `null` when the read did not send the field (an older gateway), so the
 * page draws no tile for it, never a figure over another set.
 */
export interface HomeFigures {
  active: number | null;
  attention: number | null;
  overdue: number | null;
  dueSoon: number | null;
}

export function homeFigures(summary: NodeSummary): HomeFigures {
  const t = summary.home_totals;
  const rows = summary.project_rows;
  return {
    active: t ? t.projects_active : null,
    attention: rows ? needAttention(rows).length : null,
    overdue: t ? t.overdue : null,
    dueSoon: t ? t.due_next_7d : null,
  };
}

/** True when the member can open no project and no task: a new organization. */
export function isEmptyPortfolio(summary: NodeSummary): boolean {
  return (summary.project_rows?.length ?? 0) === 0 && summary.tasks === 0 && summary.children.length === 0;
}

/**
 * The number tiles (§4.6.7). Need attention opens its list on this page. No
 * page lists exactly the set of the other three, so they carry no link
 * (§4.6.3 rule 3: never a link to a list of another set).
 */
export function homeNumbers(summary: NodeSummary): HomeNumber[] {
  if (isEmptyPortfolio(summary)) return [];
  const f = homeFigures(summary);
  const out: HomeNumber[] = [];
  if (f.active !== null) out.push({ key: "active", label: "Active projects", value: f.active, icon: "FolderKanban" });
  if (f.attention !== null) out.push({ key: "attention", label: "Need attention", value: f.attention, icon: "TriangleAlert", href: ATTENTION_HREF });
  if (f.overdue !== null) out.push({ key: "overdue", label: "Overdue tasks", value: f.overdue, icon: "Clock" });
  if (f.dueSoon !== null) out.push({ key: "due-soon", label: DUE_SOON_LABEL, value: f.dueSoon, icon: "CalendarDays" });
  return out;
}

/** The sentence of the header, as "12 active projects. 3 need attention." */
export function homeSentence(summary: NodeSummary): string {
  if (isEmptyPortfolio(summary)) return "No projects yet. Start one, and its state shows here.";
  const f = homeFigures(summary);
  const parts: string[] = [];
  if (f.active !== null) parts.push(`${f.active} active ${f.active === 1 ? "project" : "projects"}.`);
  if (f.attention !== null) {
    parts.push(f.attention === 0 ? "Nothing needs attention." : `${f.attention} ${f.attention === 1 ? "needs" : "need"} attention.`);
  }
  return parts.join(" ") || "Your projects, at a glance.";
}

/**
 * The words of an empty Places region. A member who sees projects only
 * through grants on them sees no space, and must not read "no spaces yet".
 */
export function placesEmpty(summary: Pick<NodeSummary, "project_rows"> | undefined): { message: string; hint: string } {
  if ((summary?.project_rows?.length ?? 0) > 0) {
    return {
      message: "You can open projects here, but not their spaces.",
      hint: "Each space shows here when you can open it. Need attention and Projects list your projects.",
    };
  }
  return { message: "No spaces yet.", hint: "A space holds the projects of one team. Make one in Projects." };
}

// ── Places ──────────────────────────────────────────────────────────────────

/** One space tile, before the page adds the bar. */
export interface SpaceTile {
  key: string;
  title: string;
  line: string;
  href: string;
  /** The space row of the read, for the bar of tasks by state group. */
  child: SummaryChild;
}

/** The projects of each space, counted over the rows. */
function projectsBySpace(rows: readonly PortfolioProjectRow[] | undefined): Map<string, number> {
  const out = new Map<string, number>();
  for (const r of rows ?? []) {
    if (r.space_id) out.set(r.space_id, (out.get(r.space_id) ?? 0) + 1);
  }
  return out;
}

/**
 * One tile for each space (§4.6.7): its project count, its overdue count and
 * its share done. The bar is the page's (`MixBar`). The tile opens the space
 * roll-up (`NodeDashboard`).
 */
export function spaceTiles(summary: NodeSummary): SpaceTile[] {
  const counts = projectsBySpace(summary.project_rows);
  return summary.children.map((child) => {
    const parts: string[] = [];
    if (summary.project_rows) {
      const n = counts.get(child.id) ?? 0;
      parts.push(`${n} ${n === 1 ? "project" : "projects"}`);
    }
    if (child.tasks === 0) {
      parts.push("No tasks yet");
    } else {
      parts.push(`${child.overdue} overdue`);
      const progress = { tasks: child.tasks, done: child.by_category.done ?? 0, cancelled: child.by_category.cancelled ?? 0 };
      parts.push(`${completionPercent(progress)}% done`);
    }
    return { key: child.id, title: child.name, line: parts.join(" · "), href: nodeHref(child.id), child };
  });
}

// ── Rows ────────────────────────────────────────────────────────────────────

/** The rows of Need attention: the project, its space and its lead, and why. */
export function attentionRows(summary: NodeSummary): HomeRow[] {
  const spaces = new Map(summary.children.map((c) => [c.id, c.name]));
  return needAttention(summary.project_rows ?? []).map(({ row, why }) => {
    const sub = [row.space_id ? spaces.get(row.space_id) : null, row.lead ? `Lead ${personLabel(row.lead)}` : null]
      .filter(Boolean)
      .join(" · ");
    return {
      key: row.id,
      title: row.name,
      sub: sub || undefined,
      meta: attentionWords(why),
      icon: why.health ? (projectHealth(why.health)?.icon ?? "TriangleAlert") : "Clock",
      href: nodeHref(row.id),
    };
  });
}

/** The rows of Recent that a completed project may take, when it has some. */
export const RECENT_DONE_ROOM = 2;

/**
 * Recent (§4.6.7): the newest project updates, then completed projects. The
 * read holds no time of completion, so a completed project claims no time
 * and no order, and the words say "complete", never "newest". It keeps
 * room for up to `RECENT_DONE_ROOM` of them, so five updates never hide
 * every completed project. It returns at most `limit` rows, so the region
 * draws no "See all": no page lists this set.
 */
export function recentRows(summary: NodeSummary, nowMs: number = Date.now(), limit: number = HOME_LIMITS.recent): HomeRow[] {
  const rows = summary.project_rows ?? [];
  const updates = rows
    .filter((r) => r.latest_update?.posted_at)
    .sort((a, b) => (b.latest_update?.posted_at ?? "").localeCompare(a.latest_update?.posted_at ?? ""))
    .map((r): HomeRow => {
      const health = projectHealth(r.latest_update?.health);
      return {
        key: `update-${r.id}`,
        title: `${r.name}: ${health?.label ?? "update"}`,
        meta: relativeTime(r.latest_update?.posted_at, nowMs) || undefined,
        icon: health?.icon ?? "MessageSquare",
        href: nodeHref(r.id),
      };
    });
  const done = rows
    .filter((r) => r.status === "done")
    .map((r): HomeRow => ({ key: `done-${r.id}`, title: `${r.name} is complete`, icon: "CheckCircle2", href: nodeHref(r.id) }));
  const doneRoom = Math.min(done.length, RECENT_DONE_ROOM);
  const shownUpdates = updates.slice(0, limit - doneRoom);
  return [...shownUpdates, ...done.slice(0, limit - shownUpdates.length)];
}

/** The kinds of the needs feed that Needs me shows, in the feed's order. */
const NEEDS_KINDS: ReadonlySet<NeedsKind> = new Set<NeedsKind>(["overdue", "due_today", "notification"]);

/** The sources of those kinds: my due tasks, and my Projects notifications. */
const NEEDS_FROM: ReadonlySet<NeedsApp> = new Set<NeedsApp>(["tasks", "projects"]);

/**
 * Needs me (§4.6.7): my overdue tasks and my tasks due today, then my newest
 * unread notifications. The rows come from the shell's needs feed
 * (`lib/shell/needs.ts`), the one read that My Day and the bell share, in the
 * feed's own order. Home reads no notification list of its own
 * (`seams.test.ts`: only the bell reads it).
 */
export function needsRows(feed: Pick<NeedsFeed, "items">, nowMs: number = Date.now()): HomeRow[] {
  return feed.items
    .filter((i) => NEEDS_FROM.has(i.app) && NEEDS_KINDS.has(i.kind))
    .map((i): HomeRow => {
      const meta = i.kind === "overdue" ? "Overdue" : i.kind === "due_today" ? "Due today" : relativeTime(i.at, nowMs);
      return {
        key: i.id,
        title: i.title,
        sub: i.detail || undefined,
        meta: meta || undefined,
        icon: i.kind === "overdue" ? "AlertCircle" : i.kind === "due_today" ? "Clock" : "Bell",
        href: i.href,
      };
    });
}

/**
 * The sources of Needs me that did not answer, in My Day's words
 * (`failedLines`). `GET /shell/needs` answers 200 when one source fails, so
 * an empty list can be a failure, and Needs me must not say "All clear" then.
 */
export function needsFailed(feed: Pick<NeedsFeed, "sources">): string[] {
  return failedLines({ tasks: feed.sources.tasks, projects: feed.sources.projects });
}

/**
 * True when the feed holds more of my tasks or notifications than Needs me
 * shows, so the region links to My tasks. It draws no count.
 */
export function needsHasMore(feed: Pick<NeedsFeed, "totals" | "capped">, shown: number): boolean {
  const from = ["tasks", "projects"] as const;
  if (from.some((s) => feed.capped.includes(s))) return true;
  return from.reduce((n, s) => n + (feed.totals[s] ?? 0), 0) > shown;
}

/**
 * The read of Needs me, from the needs feed's cached read (§4.6.3 rule 4).
 * A source that did not answer never reads as "All clear": with no rows the
 * region fails with My Day's words, and with rows it draws them and the
 * words under them (`note`).
 */
export function needsRegion(
  read: { data: NeedsFeed | undefined; loading: boolean; error: string | null; refresh?: () => void },
  nowMs: number = Date.now(),
): RegionRead<HomeRow> {
  const rows = read.data ? needsRows(read.data, nowMs) : undefined;
  const missing = read.data ? needsFailed(read.data).join(" ") : "";
  const failedEmpty = rows !== undefined && rows.length === 0 && missing !== "";
  return {
    data: failedEmpty ? undefined : rows,
    loading: failedEmpty ? false : read.loading,
    error: failedEmpty ? missing : read.error ? regionError("what needs you") : null,
    note: missing || null,
    hasMore: read.data && rows ? needsHasMore(read.data, rows.length) : false,
    refresh: read.refresh,
  };
}
