// ── The Company map: the types, the chart spec, the panel and the words (MAP-2, task 5811) ──
//
// The route is `GET /crm/reports/company-map` (`routes/crm/company_map.py`, MAP-3).
// Its module docstring owns the rule of each figure. Spec: `proactive_agent.md` §13.10.
//
// ⚠️ The screen works out no figure. It sorts the leaks for the panel, cuts
// each figure to a short word, and gives each part its colour. Each number
// comes from the route, and the "why" of a leak too.
//
// Pure, so each rule has a test without a browser.

import { productName } from "@/lib/brand";
import { hashSlot } from "@/lib/categorical";
import { compactMoney } from "@/app/crm/lib/format";

/** The link of one record: the one helper of the CRM reports. */
export { recordHref } from "@/app/crm/lib/funnel";

export type Split = "segment" | "channel" | "team";
export type NumberSystem = "indian" | "international";

export type MapPart = { key: string; label: string; records: number; value: number };

export type MapStage = {
  key: "enquiries" | "quotes" | "won";
  label: string;
  records: number;
  value: number;
  parts: MapPart[];
  /** The records of the stage that went on: the enquiries with a quote, or the won quotes. */
  went_on: number;
  /** The records of the period that still wait in the stage. */
  waiting_records: number;
  /** Their money. Null for Enquiries and Orders won. */
  waiting_value: number | null;
  /** What waits in the stage now, of any entry day. Another figure than the period. */
  now_records: number;
  now_value: number | null;
  median_days: number | null;
  median_samples: number;
};

export type LeakReason = { label: string; records: number; value: number | null; attributed: boolean };
export type MapWhy = { key: string; label: string; share: number; rate: number | null };

export type MoneyLeak = {
  key: string;
  at: MapStage["key"];
  label: string;
  records: number;
  value: number;
  parts: MapPart[];
  reasons: LeakReason[];
  why: MapWhy | null;
};

/** A leak of a count. It has no value, by the shape of the answer (MAP-Q3). */
export type CountLeak = Omit<MoneyLeak, "value">;

export type CompanyMapReport = {
  stretch: "sales";
  period: "12m";
  split: Split;
  date_from: string;
  date_to: string;
  zone: string;
  scope: "all" | "owner";
  owner: string | null;
  currency: string;
  other_currencies: { currency: string; quotes: number; won: number; lost: number }[];
  quote_source: string;
  discounts_known: boolean;
  stages: MapStage[];
  money_leaks: MoneyLeak[];
  count_leaks: CountLeak[];
  later: { key: string; label: string }[];
  undated: number;
  /** Leads that converted to a deal that does not name them: the deal counts for them. */
  converted_apart: number;
  estimated: number;
  answer_days: number;
};

export type MapRecord = {
  id: string;
  kind: "lead" | "deal";
  name: string;
  owner_email: string | null;
  stage: string;
  entered_at: string | null;
  amount: number | null;
  currency: string | null;
};

export type MapRecords = { total: number; page: number; page_size: number; rows: MapRecord[] };

/** What the member picked on the canvas: one stage, or one leak. */
export type MapPick = { kind: "stage"; key: MapStage["key"] } | { kind: "leak"; key: string };

export const SPLITS: { value: Split; label: string }[] = [
  { value: "segment", label: "Segment" },
  { value: "channel", label: "Channel" },
  { value: "team", label: "Team" },
];

/** The one line under the stages of the books (MAP-1 brings their figures). */
export const LATER_LINE = "Comes when the books are connected";

const plural = (n: number, one: string, many: string) => `${n.toLocaleString("en-IN")} ${n === 1 ? one : many}`;

/** Each figure is short money in the member's number system: "₹2.3 L". */
export function money(value: number, currency: string, system: NumberSystem = "indian"): string {
  return compactMoney(value, currency, system);
}

/**
 * The place of a part in the palette of a chart. It comes from the KEY of the
 * part, never from its rank, so a segment keeps its colour on each page and
 * for each member. "Other" and the part with no value are grey (`undefined`).
 */
export function slotOf(key: string): number | undefined {
  if (key === "none" || key === "other") return undefined;
  return hashSlot(key);
}

// ── The stages ─────────────────────────────────────────────────────────────

/**
 * The words under the name of a stage: rupees a year, its records, what is
 * open now, and the median days in the stage. Short lines, so two stages
 * never touch.
 *
 * "Now" is another figure than the period (rule 4 of `company_map.py`). For
 * Enquiries it counts each enquiry of any entry day with no quote that is not
 * lost, the ones not answered too. So its words say "open with no quote", and
 * never "waiting".
 *
 * `head` gives the short words of the canvas, where a stage has the room of
 * one step only: "now 131 open". The panel and the phone get the whole line.
 */
export function stageLines(stage: MapStage, report: CompanyMapReport, system?: NumberSystem, head = false): string[] {
  const cur = report.currency;
  const year = `${money(stage.value, cur, system)} a year`;
  const days = stage.median_days !== null ? [`median ${stage.median_days} days here`] : [];
  if (stage.key === "enquiries") {
    const now = `now ${stage.now_records.toLocaleString("en-IN")} open${head ? "" : " with no quote"}`;
    return [year, plural(stage.records, "enquiry", "enquiries"), now, ...days];
  }
  if (stage.key === "quotes") {
    const now = `now ${money(stage.now_value ?? 0, cur, system)} open`;
    return [year, plural(stage.records, "quote", "quotes"), now, ...days];
  }
  return [year, plural(stage.records, "order", "orders")];
}

/** The words of a leak under its name on the canvas. */
export function leakLines(leak: MoneyLeak | CountLeak, report: CompanyMapReport, system?: NumberSystem): string[] {
  if ("value" in leak) return [`${money(leak.value, report.currency, system)} a year`];
  return [plural(leak.records, leak.at === "enquiries" ? "enquiry" : "record", leak.at === "enquiries" ? "enquiries" : "records")];
}

const isMoney = (leak: MoneyLeak | CountLeak): leak is MoneyLeak => "value" in leak;

/** Every leak, the leaks with money first. */
export function allLeaks(report: CompanyMapReport): (MoneyLeak | CountLeak)[] {
  return [...report.money_leaks, ...report.count_leaks];
}

/**
 * The spec of the canvas: the kind `valueflow` of `lib/charts/kinds.mjs`. The
 * stages of the books stand grey at the right, with no figure and no band. A
 * picked stage stays, and the others fade.
 */
export function mapSpec(report: CompanyMapReport, pick: MapPick | null, system?: NumberSystem): Record<string, unknown> {
  const at = new Map(report.stages.map((s, i) => [s.key, i]));
  const enquiries = report.stages[0];
  const won = report.stages[report.stages.length - 1];
  const fade = (key: string) => pick !== null && pick.kind === "stage" && pick.key !== key;
  const leaks = allLeaks(report).filter((l) => l.records > 0);
  const drawn = (parts: MapPart[]) => parts.filter((p) => p.value > 0).map((p) => ({ value: p.value, slot: slotOf(p.key) }));
  return {
    type: "valueflow",
    labels: enquiries.parts.filter((p) => p.value > 0).map((p) => `${p.label} · ${money(p.value, report.currency, system)}`),
    stages: [
      ...report.stages.map((s) => ({ label: s.label, lines: stageLines(s, report, system, true), value: s.value, fade: fade(s.key) })),
      ...report.later.map((l, i) => ({ label: l.label, lines: i === 0 ? [LATER_LINE] : [], value: 0, grey: true })),
    ],
    // A band or a leak with no money in the currency of the map draws no band:
    // the kind refuses an empty list, and a figure of 0 has no width.
    bands: [
      // From Enquiries to Quotes: the quotes of each part.
      { from: 0, parts: drawn(enquiries.parts) },
      // From Quotes to Orders won: the won money of each part.
      { from: 1, parts: drawn(won.parts) },
    ].filter((b) => b.parts.length > 0),
    leaks: leaks.map((l) => {
      const parts = isMoney(l) ? drawn(l.parts) : [];
      return {
        at: at.get(l.at) ?? 0,
        label: l.label,
        // A leak with money in another currency only: its count, in its own tone.
        lines: parts.length > 0 || !isMoney(l) ? leakLines(l, report, system) : [plural(l.records, "quote", "quotes")],
        ...(parts.length > 0 ? { parts } : { count: true, ...(isMoney(l) ? { tone: "red" } : {}) }),
      };
    }),
  };
}

/** The mark that a click on the canvas picked, by its index in `[...stages, ...leaks]`. */
export function pickOf(report: CompanyMapReport, index: number): MapPick | null {
  const stages = report.stages.length;
  if (index < stages) return { kind: "stage", key: report.stages[index].key };
  // The grey stages of the books follow the stages, and they open nothing.
  const leaks = allLeaks(report).filter((l) => l.records > 0);
  const leak = leaks[index - stages - report.later.length];
  return leak ? { kind: "leak", key: leak.key } : null;
}

// ── The panel "Where to look first" ────────────────────────────────────────

export type PanelRow = {
  key: string;
  rank: number;
  label: string;
  /** "₹50K a year", or "12 enquiries" for a leak of a count. */
  figure: string;
  /** True for a leak of a count: it has no value (MAP-Q3). */
  count: boolean;
  /** The bar split by part, each width a share of the row. */
  bar: { key: string; label: string; share: number; slot?: number }[];
  /** The one line that says why. */
  why: string | null;
  records: number;
};

/**
 * The leaks of the stretch on screen, the most rupees a year first. A leak of
 * a count comes after each leak with a value, the most records first. A leak
 * with no record has no row.
 */
export function panelRows(report: CompanyMapReport, system?: NumberSystem): PanelRow[] {
  const withMoney = report.money_leaks.filter((l) => l.records > 0).sort((a, b) => b.value - a.value || b.records - a.records);
  const counts = report.count_leaks.filter((l) => l.records > 0).sort((a, b) => b.records - a.records || a.label.localeCompare(b.label));
  return [...withMoney, ...counts].map((leak, i) => {
    const money_ = isMoney(leak);
    const size = (p: MapPart) => (money_ ? p.value : p.records);
    const total = leak.parts.reduce((n, p) => n + size(p), 0);
    return {
      key: leak.key,
      rank: i + 1,
      label: leak.label,
      figure: leakLines(leak, report, system)[0],
      count: !money_,
      bar: leak.parts.filter((p) => size(p) > 0).map((p) => ({
        key: p.key, label: p.label, share: total > 0 ? size(p) / total : 0, slot: slotOf(p.key),
      })),
      why: whyLine(leak),
      records: leak.records,
    };
  });
}

/**
 * The one line that says why: "Auto loses 83% of its quotes by value." The
 * route gives the part and both figures, and this only words them.
 */
export function whyLine(leak: MoneyLeak | CountLeak): string | null {
  const why = leak.why;
  if (!why) return null;
  const pct = (n: number) => `${Math.round(n)}%`;
  if (isMoney(leak)) {
    return why.rate !== null
      ? `${why.label} loses ${pct(why.rate)} of its quotes by value.`
      : `${why.label} holds ${pct(why.share)} of it.`;
  }
  const verb = leak.key === "not_answered" ? "wait with no answer" : "end before a quote";
  return why.rate !== null
    ? `${pct(why.rate)} of the enquiries of ${why.label} ${verb}.`
    : `${why.label} holds ${pct(why.share)} of them.`;
}

// ── The stage panel ────────────────────────────────────────────────────────

/** Where one stage leaks, and what moves it, in words. */
export function stagePanel(report: CompanyMapReport, key: MapStage["key"], system?: NumberSystem): {
  title: string; sub: string; fate: string | null; leaks: { label: string; figure: string }[]; moves: string[];
} {
  const stage = report.stages.find((s) => s.key === key) ?? report.stages[0];
  const cur = report.currency;
  const lines = stageLines(stage, report, system);
  const leaks = allLeaks(report)
    .filter((l) => l.at === key && l.records > 0)
    .flatMap((l) => (isMoney(l) && l.reasons.length > 0
      ? l.reasons.map((r) => ({ label: `${l.label}: ${r.label}`, figure: money(r.value ?? 0, cur, system) }))
      : [{ label: l.label, figure: leakLines(l, report, system)[0] }]));
  const moves: string[] = [];
  const next = report.stages[report.stages.findIndex((s) => s.key === key) + 1];
  // `went_on` counts the records of THIS stage that went on. A lead with two
  // deals is one enquiry and two quotes, so the next stage's count is no rate.
  if (next && stage.records > 0) {
    moves.push(`${Math.round((100 * stage.went_on) / stage.records)}% of ${stage.label.toLowerCase()} (by count) reach ${next.label.toLowerCase()}.`);
  }
  if (stage.median_days !== null) {
    moves.push(`${next ? `The median time to ${next.label.toLowerCase()} is` : "The median time is"} ${stage.median_days} days, over ${plural(stage.median_samples, "record", "records")}.`);
  } else if (next) {
    moves.push(`Too few records show their dates to give a median time to ${next.label.toLowerCase()}.`);
  }
  if (stage.key === "won") moves.push(LATER_LINE + ".");
  return { title: stage.label, sub: lines.join(" · "), fate: fateLine(report, stage, system), leaks, moves };
}

/**
 * What became of the records of a stage in the period. The parts add up to
 * the stage, as the route gives them (rule 4 of `company_map.py`).
 */
export function fateLine(report: CompanyMapReport, stage: MapStage, system?: NumberSystem): string | null {
  const n = (x: number) => x.toLocaleString("en-IN");
  const leak = (key: string) => allLeaks(report).find((l) => l.key === key)?.records ?? 0;
  if (stage.key === "enquiries") {
    return `Of ${plural(stage.records, "enquiry", "enquiries")}: ${n(stage.went_on)} went on to a quote, `
      + `${n(leak("not_answered"))} not answered, ${n(leak("lost_before_quote"))} lost before a quote, ${n(stage.waiting_records)} still open.`;
  }
  if (stage.key === "quotes") {
    const open = stage.waiting_value !== null ? ` (${money(stage.waiting_value, report.currency, system)})` : "";
    return `Of ${plural(stage.records, "quote", "quotes")}: ${n(stage.went_on)} won, ${n(leak("lost"))} lost, ${n(stage.waiting_records)} still open${open}.`;
  }
  return null;
}

// ── The records of a leak ──────────────────────────────────────────────────

/** The last answer of the list of a leak, and the read that it answers. */
export type RecordsState = { key: string; data: MapRecords | null; failed: boolean };

/** What the list of a leak draws now. */
export type RecordsView =
  | { kind: "first" }
  | { kind: "failed"; data: MapRecords | null }
  | { kind: "list"; data: MapRecords; busy: boolean };

/**
 * The list of a leak while it reads (DESIGN_SYSTEM.md §9). The skeleton shows
 * only on the first read. On a page turn the old rows and the pager stay,
 * dimmed and busy, until the next page arrives, so the panel never jumps. A
 * failed read keeps the old rows too, under its alert.
 */
export function recordsView(state: RecordsState, want: string): RecordsView {
  if (state.key === want && state.failed) return { kind: "failed", data: state.data };
  if (state.data) return { kind: "list", data: state.data, busy: state.key !== want };
  return { kind: "first" };
}

/** The words of the pager: what it shows, what it reads now, or what did not load. */
export function pagerText(page: number, total: number, size: number, state: "here" | "busy" | "failed"): string {
  const pages = Math.max(1, Math.ceil(total / size));
  if (state === "busy") return `Reading page ${page} of ${pages}`;
  if (state === "failed") return `Page ${page} of ${pages} did not load`;
  return `Page ${page} of ${pages}`;
}

// ── The phone ──────────────────────────────────────────────────────────────

export type PhoneStage = {
  key: string;
  label: string;
  figure: string;
  /** The width of the bar, a share of the largest stage. */
  share: number;
  lines: string[];
  /** Each leak of the stage in words. A leak of a count has no value. */
  leaks: { text: string; count: boolean }[];
  grey: boolean;
};

/** On a phone the stages draw as a list, each with its figure, its bar and its leaks. */
export function phoneStages(report: CompanyMapReport, system?: NumberSystem): PhoneStage[] {
  const most = Math.max(0, ...report.stages.map((s) => s.value));
  return [
    ...report.stages.map((s) => ({
      key: s.key,
      label: s.label,
      figure: money(s.value, report.currency, system),
      share: most > 0 ? s.value / most : 0,
      lines: stageLines(s, report, system).slice(1),
      leaks: allLeaks(report).filter((l) => l.at === s.key && l.records > 0)
        .map((l) => ({ text: `${l.label} ${leakLines(l, report, system)[0]}`, count: !isMoney(l) })),
      grey: false,
    })),
    ...report.later.map((l, i) => ({
      key: l.key, label: l.label, figure: "", share: 0, lines: i === 0 ? [LATER_LINE] : [], leaks: [], grey: true,
    })),
  ];
}

// ── The other words ────────────────────────────────────────────────────────

/** The line under the bar: the period, the scope and the figure of the stretch. */
export function stripLine(report: CompanyMapReport, system?: NumberSystem): string {
  const [enq, , won] = report.stages;
  const top = panelRows(report, system).find((r) => !r.count);
  const parts = [`${plural(enq.records, "enquiry", "enquiries")} became ${money(won.value, report.currency, system)} of orders won.`];
  if (top) parts.push(`The biggest leak is ${top.label.toLowerCase()}: ${top.figure}.`);
  return parts.join(" ");
}

/** The notes under the canvas, so no figure hides a rule. */
export function mapNotes(report: CompanyMapReport): string[] {
  const out: string[] = [
    report.scope === "owner"
      ? "Only the enquiries you own, with each of their deals."
      : "Every enquiry and deal of the CRM that you can open.",
    "A quote is worth the amount of its deal. This map does not read the quotes of a deal. A lead with two deals is one enquiry and two quotes.",
    `An enquiry is not answered when it waits in its first stage for more than ${report.answer_days} days, with no move and no activity that a person logged.`,
    "Two cases can read wrong. A reply by mail or a call that nobody logged in the CRM counts as no answer. A task that an import or a workflow made counts as an answer.",
  ];
  if (report.split === "team") {
    out.push("Team is the owner of the enquiry. A deal counts in the part of its enquiry, also when another person owns the deal.");
  }
  if (!report.discounts_known) out.push("Discounts do not show: the CRM keeps no history of a deal amount.");
  if (report.undated > 0) {
    out.push(`${plural(report.undated, "record has", "records have")} no entry date, so the 12 months leave ${report.undated === 1 ? "it" : "them"} out.`);
  }
  if (report.converted_apart > 0) {
    out.push(`${plural(report.converted_apart, "converted lead counts", "converted leads count")} as ${report.converted_apart === 1 ? "its deal" : "their deals"}, because no deal names ${report.converted_apart === 1 ? "it" : "them"}.`);
  }
  if (report.estimated > 0) {
    out.push(`${plural(report.estimated, "enquiry has", "enquiries have")} no recorded moves, so ${report.estimated === 1 ? "its" : "their"} way is an estimate.`);
  }
  for (const o of report.other_currencies) {
    out.push(`${o.currency} deals count, and their money is not drawn: ${compactMoney(o.quotes, o.currency)} of quotes.`);
  }
  out.push(`A day is a day in ${report.zone}.`);
  return out;
}

/** "Ask Mira about this": the words that wait in the chat, with the leak named. */
export function askText(report: CompanyMapReport, leakKey: string, system?: NumberSystem): string {
  const leak = allLeaks(report).find((l) => l.key === leakKey);
  if (!leak) return "";
  const figure = leakLines(leak, report, system)[0];
  const why = whyLine(leak);
  return [
    `In our sales flow, "${leak.label}" is ${figure} over the last 12 months (${report.date_from} to ${report.date_to}).`,
    why ?? "",
    `Look at these records in the CRM and tell me why they leak, and what to do first.`,
  ].filter(Boolean).join(" ");
}

/** The words of a failed read. */
export function mapError(status: number | undefined): string {
  if (status === 404) return "The Company map is not on for your company yet.";
  if (status === 403) return "You cannot open the CRM, so the map has nothing to show you. An admin can give you access.";
  if (status === 409) return `The map needs a CRM that ${productName()} runs. A Mirror CRM keeps no history of stage moves here.`;
  return "The map did not load. Try again.";
}

/**
 * The key of the list of one leak. A new leak, scope or split opens a new
 * list at page 1, so no page and no row of the old list stays on screen.
 */
export function recordsKey(leak: string, mine: boolean, split: Split): string {
  return `${leak}|${mine ? "mine" : "all"}|${split}`;
}

/** The words of a list with no record: the map and the list read at two times. */
export function recordsEmpty(mine: boolean): string {
  return mine
    ? "None of the enquiries you own is in this list now. Turn off Only mine to see each one."
    : "No record is in this list now. The CRM changed after the map was read.";
}
