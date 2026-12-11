// ── The journey of one record (CRX 5a, task 6105) ─────────────────────────
//
// `GET /crm/leads/{id}/journey` and the one of a deal, behind
// `CRM_JOURNEY_STRIP_ORGS`. ⚠️ The route owns each time, each note and the order.
// This file holds the words of one cell and the fold of a long journey.
//
// Pure, so the rules have tests without a browser.

import { dwellLabel, shortDate } from "./format";
import { longerThanLimit, medianLabel } from "./stageTime";

export type JourneyItem = {
  kind: "stage" | "converted";
  half: "lead" | "deal";
  stage: string | null;
  gone: boolean;
  at: string | null;
  seconds: number | null;
  basis: "recorded" | "estimated" | "unknown";
  note: string | null;
  now: boolean;
  outcome: "won" | "lost" | null;
  lost_reason: string | null;
  reopened: boolean;
  /** CRX 5b: the median of the recorded visits in the stage of now. Absent: none. */
  usual?: { median_days: number; samples: number };
  /** CRX 5b: the warning days of the stage, when this deal is past them. */
  past_limit_days?: number;
};

export type JourneyRecord = { id: string; name: string };

export type Journey = {
  lead: JourneyRecord | null;
  deal: JourneyRecord | null;
  items: JourneyItem[];
  /** Where it came from (CRX 5d). A company that keeps no touch has none. */
  first_touch?: { words: string; at: string | null };
};

/** The two record kinds that have a journey. */
export type JourneyEntity = "leads" | "deals";

/** True for a record kind with a journey. */
export function hasJourney(entity: string): entity is JourneyEntity {
  return entity === "leads" || entity === "deals";
}

/** The cells that a panel and a phone show before the member asks for the rest. */
export const JOURNEY_LAST = 4;

/** How many of the first items a panel folds away. The end always shows. */
export function journeyHidden(items: JourneyItem[], all: boolean): number {
  return all ? 0 : Math.max(0, items.length - JOURNEY_LAST);
}

/** The name of one cell. */
export function cellTitle(item: JourneyItem): string {
  if (item.kind === "converted") return "Became a deal";
  return item.stage ?? "A deleted stage";
}

/** The time that one visit lasted, in words. Empty for the end of a journey. */
export function cellTime(item: JourneyItem): string {
  if (item.kind === "converted" || item.outcome) return "";
  const length = dwellLabel(item.seconds);
  if (length === null) return "Time not known";
  const words = item.basis === "estimated" ? `About ${length}` : length;
  return item.now ? `${words} so far` : words;
}

/** The second line of one cell: the day, and how long it lasted. */
export function cellLine(item: JourneyItem): string {
  const day = item.at ? shortDate(item.at) : "";
  const from = item.kind === "converted" && item.stage ? `from ${item.stage}` : "";
  return [day, cellTime(item), from].filter(Boolean).join(" · ");
}

/** The usual time of the stage of now (CRX 5b) and the visits that it is over, or
 *  null with too few recorded visits. */
export function cellUsual(item: JourneyItem): { median: string; visits: string } | null {
  if (!item.now || !item.usual) return null;
  return { median: `Median ${medianLabel(item.usual.median_days)}`, visits: `${item.usual.samples} visits` };
}

/** The marks of one cell: what it ended as, and what is odd about it. */
export function cellMarks(item: JourneyItem): { text: string; tone: "neutral" | "warning" | "success" | "destructive" }[] {
  const marks: ReturnType<typeof cellMarks> = [];
  if (item.outcome === "won") marks.push({ text: "Won", tone: "success" });
  if (item.outcome === "lost") {
    marks.push({ text: item.lost_reason ? `Lost: ${item.lost_reason}` : "Lost", tone: "destructive" });
  }
  if (item.reopened) marks.push({ text: "Opened again", tone: "neutral" });
  if (item.past_limit_days) marks.push({ text: longerThanLimit(item.past_limit_days), tone: "warning" });
  if (item.gone) marks.push({ text: "Deleted stage", tone: "neutral" });
  return marks;
}

/** Each note of the journey once, in order. They say why a time is not exact. */
export function journeyNotes(items: JourneyItem[]): string[] {
  return [...new Set(items.map((i) => i.note).filter((n): n is string => Boolean(n)))];
}

/** The sentence of a record that has not moved yet, or null. */
export function emptyLine(items: JourneyItem[], entity: JourneyEntity): string | null {
  if (items.length > 1 || items.some((i) => i.outcome)) return null;
  return `No moves recorded yet. Each stage that this ${entity === "deals" ? "deal" : "lead"} goes through shows here, with the time it stays.`;
}

/**
 * The other record of the journey, for the button of the strip:
 * the lead on a deal, and the deal on a lead.
 */
export function otherRecord(
  journey: Journey,
  entity: JourneyEntity,
): { entity: JourneyEntity; id: string; label: string } | null {
  const other = entity === "deals" ? journey.lead : journey.deal;
  if (!other) return null;
  return entity === "deals"
    ? { entity: "leads", id: other.id, label: "Open the lead" }
    : { entity: "deals", id: other.id, label: "Open the deal" };
}
