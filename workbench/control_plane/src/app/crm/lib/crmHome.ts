/**
 * The CRM Home, as data (AH-5, task 5136, `navigation_shell.md` §4.6.9a).
 *
 * Pure, with no React, so a test reaches each rule. `app/crm/home/page.tsx`
 * draws what these functions return, through the App Home frame
 * (`components/appHome/`).
 *
 * The rules:
 *
 * - **Every figure comes from one read**, `GET /crm/home` (AH-4,
 *   `routes/crm/home.py`). The page sums nothing and counts nothing
 *   (§4.6.3 rule 1, D253.5). Money never adds two currencies: each figure
 *   draws its first currency, then "+" and each other one.
 * - **A hidden part shows no zero.** In Mirror mode, and when a Zoho module
 *   plays a core slot, the read sets a part to null and names it in
 *   `hidden`. The page then draws no tile, no place and no row for it.
 * - **Two open counts, two rules, two labels.** The header counts the deals
 *   of the pipeline report: the stage types of `header.open_deals_types`. A
 *   pipeline tile counts the deal list with `state=open`: each stage type
 *   except those of `places.open_count_excludes`. So a tile counts an on-hold
 *   deal, and the header does not. Each label names its own rule.
 * - **Each number links to the list of exactly its set** (§4.6.3 rule 3).
 *   "Closing this month" and "Won this month" open the deal list with the
 *   filters of the read: `state`, `close_*` and `closed_*`. That list covers
 *   every pipeline (`listOnly`), as the tile does.
 * - **The names are the CRM's names** (`crm_settings.labels`, D238.6). A CRM
 *   that calls its contacts "Patients" reads "Patients" here too.
 * - **A target is the server's line** (CRX 9c, `lib/targets.ts`). The sentence
 *   says it, so the number tiles stay four. No line reads "No target", never 0%.
 *
 * Fence: `crmHome.test.ts`.
 */
import { HOME_LIMITS, type HomeNumber, type HomeRow } from "@/components/appHome/model";
import { relativeTime } from "@/lib/taskCard";

import { CrmError, call } from "./api";
import { homeTargetWords, type HomeTargets } from "./targets";
import type { EntitySlug } from "./types";
import {
  DEFAULT_VIEW,
  openRecord,
  selectLayout,
  selectPipeline,
  selectRecordTab,
  selectTab,
  serializeView,
  type CrmView,
  type SheetParam,
} from "./urlState";
import { sourceSingular, viewLabel, type SourceLabels } from "./views";

// ── The read ────────────────────────────────────────────────────────────────

/** The amount of one other currency. */
export interface HomeOther {
  currency: string;
  amount: number;
  weighted?: number;
}

/** A figure in money: a first currency, and each other one apart. */
export interface HomeMoney {
  currency: string;
  amount: number;
  others: HomeOther[];
}

export interface HomeDealCount extends HomeMoney {
  count: number;
}

export interface HomeStage {
  status_id: string;
  name: string;
  type: string;
  count: number;
}

export interface HomePipelineTile extends HomeMoney {
  /** Null for the one tile of a CRM with no deal pipeline. */
  id: string | null;
  name: string;
  is_default: boolean;
  /** True when the tile counts one pipeline. False: the whole board. */
  scoped: boolean;
  open_count: number;
  stages: HomeStage[];
}

export interface HomeNeedsItem {
  kind: string;
  record_id: string;
  name: string | null;
  stage?: string | null;
  subject?: string | null;
  at?: string | null;
  limit_days?: number | null;
}

export interface HomeRecentItem {
  /** `stage_move`, `won`, `lost` or `lead`. */
  kind: string;
  record_id: string;
  name: string | null;
  from?: string | null;
  to?: string | null;
  at: string;
}

/** The answer of `GET /crm/home` (`routes/crm/home.py`, `CrmHome`). */
export interface CrmHomeBody {
  mode: "native" | "mirror" | string;
  hidden: string[];
  overlays?: Record<string, string>;
  zone: string;
  crm_zone: string;
  today: string;
  /** Today in the CRM zone. Absent on a gateway before AH-5. */
  crm_today?: string;
  month_start: string;
  header: { open_deals: number | null; open_deals_types: string[]; pipelines: number | null };
  numbers: {
    open: (HomeDealCount & { weighted: number; others: HomeOther[] }) | null;
    closing_this_month: HomeDealCount | null;
    won_this_month: (HomeDealCount & { closed_without_date: number }) | null;
    my_overdue_followups: number;
  };
  places: {
    pipelines: HomePipelineTile[] | null;
    pipelines_total: number | null;
    open_count_excludes: string[];
    leads: number | null;
    contacts: number | null;
    companies: number | null;
  };
  needs_me: {
    overdue_deals: HomeNeedsItem[] | null;
    close_passed_deals: HomeNeedsItem[] | null;
    due_today: HomeNeedsItem[];
    new_leads: HomeNeedsItem[] | null;
    more: Record<string, boolean>;
  };
  recent: { items: HomeRecentItem[]; more: boolean };
  /**
   * CRX 9c (task 6151): the company line and the member's own line of this
   * month and this quarter. Absent while `CRM_TARGETS_ORGS` leaves the org out,
   * and in Mirror mode. Then the Home draws no target tile.
   */
  targets?: HomeTargets;
  /**
   * CRX 11b-1 (task 6241): the records of each list that name a place. Absent
   * while `CRM_PLACES_ORGS` leaves the org out, and in Mirror mode. An
   * overlaid slot is null.
   */
  places_filled?: Record<"leads" | "contacts" | "companies", HomePlaceFill | null>;
}

export interface HomePlaceFill {
  with_place: number;
  total: number;
}

/** The answer of a read when `APP_HOME_ORGS` leaves the org out (404 `app_home_off`). */
export const HOME_OFF = Object.freeze({ off: true as const });
export type HomeRead = CrmHomeBody | typeof HOME_OFF;

export function isHomeOff(read: HomeRead | undefined): read is typeof HOME_OFF {
  return Boolean(read && "off" in read && read.off === true);
}

/**
 * The one read of the CRM Home. A 404 `app_home_off` is no failure: the flag
 * left the org out after the shell read said it was on. The page then opens
 * `/crm`, as it does with the flag off.
 */
export async function fetchCrmHome(): Promise<HomeRead> {
  try {
    return await call<CrmHomeBody>("/home");
  } catch (err) {
    if (err instanceof CrmError && err.status === 404 && err.code === "app_home_off") return HOME_OFF;
    throw err;
  }
}

/**
 * The cache key of the read. It holds the member and the organization
 * (`chatScope`), so two members on one browser never share an answer. It
 * starts with `crm:`, so each CRM write reads it again (`invalidate("crm:")`).
 * Null while the member is not known: then the page reads nothing.
 */
export function crmHomeKey(memberScope: string | null): string | null {
  return memberScope ? `crm:home:${memberScope}` : null;
}

// ── Where each part goes ────────────────────────────────────────────────────

/** The route of the CRM Home. `nav.ts` names it as the `home` of the CRM. */
export const CRM_HOME_HREF = "/crm/home";

/** The pane whose "Open on" the Home sets, and where it sends a member while off. */
export const CRM_PANE = "/crm";

/** The job of the header. The CRM page owns the form (`shellJobs.ts`). */
export const NEW_DEAL_HREF = "/crm?do=new-deal";

/** CRM Reports. The Open pipeline tile and "Full reports" open it. */
export const REPORTS_HREF = "/crm?tab=reports";

/** My Day. "My overdue follow-ups" opens it (§4.6.9a, the link table). */
export const MY_DAY_HREF = "/";

/**
 * A CRM view as a link. A bare `/crm` can land on another list in Mirror
 * mode (`landing`), so a Deals link always names its tab.
 */
export function crmHref(view: CrmView): string {
  const qs = serializeView(view);
  if (view.tab !== "deals") return qs ? `${CRM_PANE}?${qs}` : CRM_PANE;
  return qs ? `${CRM_PANE}?tab=deals&${qs}` : `${CRM_PANE}?tab=deals`;
}

/** The record kinds of the read, by their sheet parameter. */
const SHEET_OF: Record<string, { tab: EntitySlug; param: SheetParam }> = {
  deal: { tab: "deals", param: "deal" },
  lead: { tab: "leads", param: "lead" },
  contact: { tab: "contacts", param: "contact" },
  organization: { tab: "organizations", param: "organization" },
};

/** One record, opened over its list. A follow-up opens on the Timeline. */
export function recordHref(kind: string, id: string, timeline = false): string {
  const sheet = SHEET_OF[kind] ?? SHEET_OF.deal;
  const opened = openRecord(selectTab(DEFAULT_VIEW, sheet.tab), sheet.param, id);
  return crmHref(timeline ? selectRecordTab(opened, "timeline") : opened);
}

/** A core list, on its own tab. */
export function listHref(tab: EntitySlug): string {
  return crmHref(selectTab(DEFAULT_VIEW, tab));
}

/** The board of one pipeline. A tile that counts the whole board opens the board. */
export function pipelineHref(tile: Pick<HomePipelineTile, "id" | "scoped">): string {
  const board = selectLayout(DEFAULT_VIEW, "board");
  return crmHref(tile.scoped && tile.id ? selectPipeline(board, tile.id) : board);
}

/** The deal list of a Home link: a list, with the deal filters of the read. */
function dealList(over: Partial<CrmView>): string {
  return crmHref({ ...DEFAULT_VIEW, layout: "list", ...over });
}

/** The last day of the month that `monthStart` (`YYYY-MM-DD`) opens. */
export function monthEnd(monthStart: string): string {
  const [y, m] = monthStart.split("-").map(Number);
  const last = new Date(Date.UTC(y, m, 0)).getUTCDate();
  return `${monthStart.slice(0, 8)}${String(last).padStart(2, "0")}`;
}

/**
 * "Closing this month": open deals (not won or lost) with a close date in
 * the month of the CRM zone. The read counts the same filters.
 */
export function closingHref(body: Pick<CrmHomeBody, "month_start">): string {
  return dealList({ state: "open", ranges: { close_from: body.month_start, close_to: monthEnd(body.month_start) } });
}

/**
 * "Won this month": won deals by `closed_at`, from the month start to today
 * in the CRM zone. Null on a gateway that sends no `crm_today`: then the
 * tile is no link, never a link to another set.
 */
export function wonHref(body: Pick<CrmHomeBody, "month_start" | "crm_today">): string | null {
  if (!body.crm_today) return null;
  return dealList({ state: "won", closed: { closed_from: body.month_start, closed_to: body.crm_today } });
}

// ── The words ───────────────────────────────────────────────────────────────

/** How the page writes a short amount (`useCompactMoney`), and the CRM's names. */
export interface HomeWords {
  money: (amount: number | null | undefined, currency?: string) => string;
  labels: SourceLabels | null;
}

/** The parts that the read hides. A hidden part draws nothing, never a zero. */
export function isHidden(body: Pick<CrmHomeBody, "hidden">, key: string): boolean {
  return body.hidden.includes(key);
}

/** "₹42 L + USD 5K": the first currency, then each other one. Never one sum. */
export function moneyWords(
  words: Pick<HomeWords, "money">,
  figure: Pick<HomeMoney, "currency" | "amount" | "others">,
  pick: (o: HomeOther) => number | undefined = (o) => o.amount,
  first: number = figure.amount,
): string {
  const parts = [words.money(first, figure.currency)];
  for (const other of figure.others ?? []) parts.push(words.money(pick(other) ?? 0, other.currency));
  return parts.join(" + ");
}

/** A stage type as words: `on_hold` reads "on hold". */
export function typeWord(type: string): string {
  return type.replace(/_/g, " ");
}

/** "open or ongoing": the stage types of a rule, as words. */
function typesWords(types: readonly string[]): string {
  return types.map(typeWord).join(" or ");
}

/** The plural name of the deals, in a sentence: "deals", or the CRM's name. */
function dealsWord(words: Pick<HomeWords, "labels">): string {
  return viewLabel("deals", words.labels).toLowerCase();
}

/** The name of one record of a core list: "Deal", or the CRM's name. */
export function singularOf(entity: EntitySlug, labels: SourceLabels | null): string {
  const fallback: Record<EntitySlug, string> = { deals: "Deal", leads: "Lead", contacts: "Contact", organizations: "Company" };
  return sourceSingular(entity, labels) ?? fallback[entity];
}

/** The label of the header job: "New deal", or the CRM's name. */
export function newDealLabel(labels: SourceLabels | null): string {
  return `New ${singularOf("deals", labels).toLowerCase()}`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** A day of the read (`YYYY-MM-DD`) as "5 Dec", with no zone shift. */
export function dayWords(iso: string | null | undefined): string {
  if (!iso) return "";
  const [, m, d] = iso.slice(0, 10).split("-").map(Number);
  if (!m || !d) return "";
  return `${d} ${MONTHS[m - 1] ?? ""}`;
}

// ── An empty CRM ────────────────────────────────────────────────────────────

/**
 * True when the CRM holds no record at all: a new organization (§4.6.3 rule
 * 7). It then sees one next act in each region, never a row of zeros. A
 * hidden part counts as unknown, so a Mirror CRM is never "empty" by it.
 */
export function isEmptyCrm(body: CrmHomeBody): boolean {
  const n = body.numbers;
  const p = body.places;
  const none = (v: number | null | undefined) => v === 0;
  return (
    n.open !== null && none(n.open.count) &&
    (p.pipelines ?? []).every((t) => t.stages.every((s) => s.count === 0)) &&
    p.pipelines !== null &&
    none(p.leads) && none(p.contacts) && none(p.companies) &&
    n.my_overdue_followups === 0 &&
    body.recent.items.length === 0
  );
}

// ── The header ──────────────────────────────────────────────────────────────

/**
 * The sentence of the header, as "₹42 L in 18 open or ongoing deals. 6 close
 * this month." The count is the pipeline report's, and the words name its
 * rule (`header.open_deals_types`).
 */
export function homeSentence(body: CrmHomeBody, words: HomeWords): string {
  if (isEmptyCrm(body)) return `No ${dealsWord(words)} yet. Add one, and the state of your CRM shows here.`;
  const parts: string[] = [];
  const open = body.numbers.open;
  const count = body.header.open_deals;
  if (open && count !== null && !isHidden(body, "header.open_deals")) {
    const noun = `${typesWords(body.header.open_deals_types)} ${count === 1 ? singularOf("deals", words.labels).toLowerCase() : dealsWord(words)}`;
    parts.push(`${moneyWords(words, open)} in ${count} ${noun}.`);
  }
  const closing = body.numbers.closing_this_month;
  if (closing && !isHidden(body, "numbers.closing_this_month")) {
    parts.push(closing.count === 0 ? "None close this month." : `${closing.count} ${closing.count === 1 ? "closes" : "close"} this month.`);
  }
  // CRX 9c: the targets, as one more sentence. None without the key.
  const target = homeTargetWords(body.targets, words.money);
  if (parts.length === 0) {
    const due = body.numbers.my_overdue_followups;
    const base = due > 0 ? `${due} of your follow-ups ${due === 1 ? "is" : "are"} overdue.` : "Your CRM, at a glance.";
    return target ? `${base} ${target}` : base;
  }
  if (target) parts.push(target);
  return parts.join(" ");
}

// ── Numbers ─────────────────────────────────────────────────────────────────

/** The label of each number tile. */
export const NUMBER_LABELS = Object.freeze({
  open: "Open pipeline, weighted",
  closing: "Closing this month",
  won: "Won this month",
  followups: "My overdue follow-ups",
});

/**
 * The number tiles (§4.6.9a). A hidden figure draws no tile. Each tile links
 * to the page that lists exactly its set.
 */
export function homeNumbers(body: CrmHomeBody, words: HomeWords): HomeNumber[] {
  if (isEmptyCrm(body)) return [];
  const n = body.numbers;
  const out: HomeNumber[] = [];
  if (n.open && !isHidden(body, "numbers.open")) {
    out.push({
      key: "open",
      label: NUMBER_LABELS.open,
      value: moneyWords(words, n.open, (o) => o.weighted, n.open.weighted),
      unit: `of ${moneyWords(words, n.open)}`,
      icon: "TrendingUp",
      href: REPORTS_HREF,
    });
  }
  if (n.closing_this_month && !isHidden(body, "numbers.closing_this_month")) {
    const c = n.closing_this_month;
    out.push({
      key: "closing",
      label: NUMBER_LABELS.closing,
      value: c.count,
      unit: c.count > 0 ? moneyWords(words, c) : undefined,
      icon: "CalendarClock",
      href: closingHref(body),
    });
  }
  if (n.won_this_month && !isHidden(body, "numbers.won_this_month")) {
    const w = n.won_this_month;
    out.push({
      key: "won",
      label: NUMBER_LABELS.won,
      value: w.count,
      unit: w.count > 0 ? moneyWords(words, w) : undefined,
      icon: "Trophy",
      href: wonHref(body) ?? undefined,
    });
  }
  out.push({
    key: "followups",
    label: NUMBER_LABELS.followups,
    value: n.my_overdue_followups,
    icon: "AlarmClock",
    href: MY_DAY_HREF,
  });
  return out;
}

// ── Places ──────────────────────────────────────────────────────────────────

/** One place tile, before the page adds the stage bar. */
export interface CrmPlace {
  key: string;
  title: string;
  line: string;
  href: string;
  icon: string;
  /** The lanes of a pipeline, for the stage bar. Absent on a list tile. */
  stages?: HomeStage[];
}

/**
 * The line of a pipeline tile, as "20 not won or lost · ₹45 L". The count is
 * the deal list's (`state=open`), so it holds an on-hold deal, and the words
 * name that rule (`places.open_count_excludes`), not the header's.
 */
export function pipelineLine(
  tile: HomePipelineTile,
  excludes: readonly string[],
  words: Pick<HomeWords, "money">,
): string {
  const counted = `${tile.open_count} not ${typesWords(excludes)}`;
  return tile.open_count === 0 ? counted : `${counted} · ${moneyWords(words, tile)}`;
}

/**
 * The places (§4.6.9a): one tile for each deal pipeline, then Leads,
 * Contacts and Companies. A hidden part draws no tile. A pipeline tile shows
 * no weighted value.
 */
export function placeTiles(body: CrmHomeBody, words: HomeWords): CrmPlace[] {
  if (isEmptyCrm(body)) return [];
  const p = body.places;
  const out: CrmPlace[] = [];
  if (p.pipelines && !isHidden(body, "places.pipelines")) {
    for (const tile of p.pipelines) {
      out.push({
        key: `pipeline:${tile.id ?? "board"}`,
        title: tile.scoped ? tile.name : viewLabel("deals", words.labels),
        line: pipelineLine(tile, p.open_count_excludes, words),
        href: pipelineHref(tile),
        icon: "KanbanSquare",
        stages: tile.stages,
      });
    }
  }
  const lists: Array<{ key: "leads" | "contacts" | "companies"; tab: EntitySlug; icon: string; line: (n: number) => string }> = [
    { key: "leads", tab: "leads", icon: "UserPlus", line: (n) => `${n} not converted` },
    { key: "contacts", tab: "contacts", icon: "Users", line: (n) => `${n} ${n === 1 ? "record" : "records"}` },
    { key: "companies", tab: "organizations", icon: "Building2", line: (n) => `${n} ${n === 1 ? "record" : "records"}` },
  ];
  for (const list of lists) {
    const count = p[list.key];
    if (count === null || isHidden(body, `places.${list.key}`)) continue;
    out.push({
      key: list.key,
      title: viewLabel(list.tab, words.labels),
      line: list.line(count),
      href: listHref(list.tab),
      icon: list.icon,
    });
  }
  return out;
}

/**
 * The "Places filled" lines (CRX 11b-1), as "312 of 763 companies have a
 * place": companies, then leads, then contacts. A hidden list, and a list with
 * no record, draw no line. With no key in the read, there is no line.
 */
export function placesFilledLines(body: CrmHomeBody, words: Pick<HomeWords, "labels">): Array<{ key: string; text: string }> {
  const filled = body.places_filled;
  if (!filled) return [];
  const lists = [
    { key: "companies", tab: "organizations" },
    { key: "leads", tab: "leads" },
    { key: "contacts", tab: "contacts" },
  ] as const;
  return lists.flatMap(({ key, tab }) => {
    const fill = filled[key];
    if (!fill || fill.total === 0 || isHidden(body, `places.${key}`)) return [];
    const one = fill.total === 1;
    const noun = (one ? singularOf(tab, words.labels) : viewLabel(tab, words.labels)).toLowerCase();
    return [{ key, text: `${fill.with_place} of ${fill.total} ${noun} ${one ? "has" : "have"} a place` }];
  });
}

/** "All pipelines" opens the Deals board, where the picker lists each one. */
export const ALL_PLACES_HREF = `${CRM_PANE}?tab=deals`;

// ── Needs me ────────────────────────────────────────────────────────────────

/**
 * Needs me (§4.6.9a), most urgent first: my deals past their close date, my
 * deals past their stage limit, my follow-ups due today, and my new leads.
 * A deal on two lists shows once, at its first place. A hidden kind draws
 * no row.
 */
export function needsRows(body: CrmHomeBody, words: HomeWords, nowMs: number = Date.now()): HomeRow[] {
  const n = body.needs_me;
  const out: HomeRow[] = [];
  const seen = new Set<string>();
  const push = (row: HomeRow, kind: string, id: string) => {
    const at = `${kind}:${id}`;
    if (seen.has(at)) return;
    seen.add(at);
    out.push(row);
  };
  const dealNoun = singularOf("deals", words.labels);
  const name = (item: HomeNeedsItem, noun: string) => item.name?.trim() || `${noun} with no name`;
  if (n.close_passed_deals && !isHidden(body, "needs_me.close_passed_deals")) {
    for (const item of n.close_passed_deals) {
      push(
        {
          key: `passed:${item.record_id}`,
          title: name(item, dealNoun),
          sub: item.stage || undefined,
          meta: item.at ? `Close date ${dayWords(item.at)}` : "Close date passed",
          icon: "CalendarX",
          href: recordHref("deal", item.record_id),
        },
        "deal",
        item.record_id,
      );
    }
  }
  if (n.overdue_deals && !isHidden(body, "needs_me.overdue_deals")) {
    for (const item of n.overdue_deals) {
      push(
        {
          key: `overdue:${item.record_id}`,
          title: name(item, dealNoun),
          sub: item.stage || undefined,
          meta: item.limit_days ? `Over ${item.limit_days} ${item.limit_days === 1 ? "day" : "days"} in stage` : "Over its stage limit",
          icon: "AlertCircle",
          href: recordHref("deal", item.record_id),
        },
        "deal",
        item.record_id,
      );
    }
  }
  for (const item of n.due_today) {
    const entity = SHEET_OF[item.kind]?.tab ?? "deals";
    push(
      {
        key: `due:${item.kind}:${item.record_id}`,
        title: item.subject?.trim() || "Follow-up",
        sub: name(item, singularOf(entity, words.labels)),
        meta: "Due today",
        icon: "Clock",
        href: recordHref(item.kind, item.record_id, true),
      },
      `due:${item.kind}`,
      item.record_id,
    );
  }
  if (n.new_leads && !isHidden(body, "needs_me.new_leads")) {
    const leadNoun = singularOf("leads", words.labels);
    for (const item of n.new_leads) {
      push(
        {
          key: `lead:${item.record_id}`,
          title: name(item, leadNoun),
          sub: `New ${leadNoun.toLowerCase()} for you`,
          meta: relativeTime(item.at, nowMs) || undefined,
          icon: "UserPlus",
          href: recordHref("lead", item.record_id),
        },
        "lead",
        item.record_id,
      );
    }
  }
  return out;
}

/** True when the read holds more rows of a kind than it sent, so the region links to My Day. */
export function needsHasMore(body: Pick<CrmHomeBody, "needs_me">): boolean {
  return Object.values(body.needs_me.more ?? {}).some(Boolean);
}

// ── Recent ──────────────────────────────────────────────────────────────────

/**
 * Recent (§4.6.9a): deals that moved stage, were won or were lost in the
 * last 7 days, and the newest leads, newest first, in the read's order. In
 * Mirror mode the read holds the leads only.
 */
export function recentRows(body: CrmHomeBody, words: HomeWords, nowMs: number = Date.now()): HomeRow[] {
  const dealNoun = singularOf("deals", words.labels);
  const leadNoun = singularOf("leads", words.labels);
  return body.recent.items.slice(0, HOME_LIMITS.recent).map((item): HomeRow => {
    const label = item.name?.trim() || `${item.kind === "lead" ? leadNoun : dealNoun} with no name`;
    const meta = relativeTime(item.at, nowMs) || undefined;
    if (item.kind === "lead") {
      return { key: `lead:${item.record_id}:${item.at}`, title: label, sub: `New ${leadNoun.toLowerCase()}`, meta, icon: "UserPlus", href: recordHref("lead", item.record_id) };
    }
    const base = { key: `${item.kind}:${item.record_id}:${item.at}`, title: label, meta, href: recordHref("deal", item.record_id) };
    if (item.kind === "won") return { ...base, sub: item.to ? `Won · ${item.to}` : "Won", icon: "CircleCheck" };
    if (item.kind === "lost") return { ...base, sub: item.to ? `Lost · ${item.to}` : "Lost", icon: "CircleX" };
    const from = item.from ? ` from ${item.from}` : "";
    return { ...base, sub: `Moved to ${item.to ?? "a new stage"}${from}`, icon: "ArrowRightLeft" };
  });
}

/**
 * The words of an empty Recent. In Mirror mode the sync keeps no stage move,
 * so the region says that it shows new leads only.
 */
export function recentEmpty(body: Pick<CrmHomeBody, "hidden">, labels: SourceLabels | null): { message: string; hint: string } {
  const leads = viewLabel("leads", labels).toLowerCase();
  if (isHidden(body, "recent.stage_moves")) {
    return {
      message: `No new ${leads} in the last 7 days.`,
      hint: "The Zoho sync keeps no stage moves, so moved, won and lost deals do not show here.",
    };
  }
  return { message: "Nothing changed in the last 7 days.", hint: `Stage moves, won and lost deals and new ${leads} show here.` };
}
