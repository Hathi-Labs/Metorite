// ── The setup check of the stages (CRM tidy 3a, task 6057) ─────────────────
//
// A quiet list of proposals for an admin, in CRM settings, where the stages
// are edited. It reads the stages and the count of records in a few of them.
// It writes nothing. Each proposal is a plan that the card runs on a click,
// through the stage route that exists (`PATCH /crm/statuses/{kind}/{id}`),
// and each write goes to the change log with an Undo.
//
// Three kinds of proposal:
//
// - `lost`: a stage with a word of lost in its name that is not marked Lost.
// - `alike`: two stages whose names differ only by a letter or a case. No
//   route moves the records of a stage in bulk, so the proposal says "Rename
//   one" and does not offer a merge.
// - `order`: a Won or Lost stage that stands before an open one in the saved
//   order.
//
// Pure, so the rules have tests without a browser. No import of `api`.

import { orderStageList } from "./board";
import { localStore } from "./emptyStages";
import { CLAMPED_PROBABILITY, POSITION_STEP } from "./settings";
import type { Status, StatusKind, StatusType } from "./types";

/** The largest count of proposals that the card draws. */
export const MAX_PROPOSALS = 5;

/** The words of a stage that says lost. One list, here. */
const LOST_WORDS = /\b(reject(?:ed|ion)?|junk|not interested|lost)\b/i;

export type Tidy =
  | {
      id: string;
      kind: "lost";
      entity: StatusKind;
      status: Status;
    }
  | {
      id: string;
      kind: "alike";
      entity: StatusKind;
      /** The stage to rename. The later of the two in the saved order. */
      status: Status;
      other: Status;
    }
  | {
      id: string;
      kind: "order";
      entity: StatusKind;
      /** The new position of each stage that moves. */
      patches: Array<{ id: string; from: number; to: number }>;
      /** The closed stages that stand before an open one. */
      closed: Status[];
    };

/** The stage ids whose record count the card reads, to write the numbers. */
export function idsToCount(list: readonly Tidy[]): string[] {
  const ids: string[] = [];
  for (const t of list) {
    if (t.kind === "lost") ids.push(t.status.id);
    if (t.kind === "alike") ids.push(t.status.id, t.other.id);
  }
  return ids;
}

const isClosed = (type: StatusType) => type === "won" || type === "lost";
const live = (s: Status) => !s.hidden && !s.source_gone_at;

/** True when the name of a stage says lost and the stage is not marked Lost. */
export function saysLost(status: Pick<Status, "name" | "type">): boolean {
  return status.type !== "lost" && status.type !== "won" && LOST_WORDS.test(status.name);
}

/** The name with case, spaces, marks and a plural s taken off. */
export function likeness(name: string): string {
  return name
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter(Boolean)
    .map((w) => (w.length > 3 ? w.replace(/s$/, "") : w))
    .join("");
}

/**
 * The proposals for one kind, in the order the card shows them. `several`
 * means the Deal stages card only reads (two pipelines or more), so no order
 * proposal is made there.
 */
export function proposalsFor(
  entity: StatusKind,
  statuses: readonly Status[],
  opts: { several?: boolean } = {}
): Tidy[] {
  const ordered = orderStageList(entity === "deal" ? "deals" : "leads", statuses.filter(live), "native");
  const out: Tidy[] = [];
  for (const status of ordered) {
    if (saysLost(status)) out.push({ id: `lost:${entity}:${status.id}`, kind: "lost", entity, status });
  }
  const closedFirst = ordered.some((s, i) => isClosed(s.type) && ordered.slice(i + 1).some((n) => !isClosed(n.type)));
  if (closedFirst && !opts.several) {
    const open = ordered.filter((s) => !isClosed(s.type));
    const won = ordered.filter((s) => s.type === "won");
    const lost = ordered.filter((s) => s.type === "lost");
    const target = [...open, ...won, ...lost];
    const patches = target
      .map((s, i) => ({ id: s.id, from: s.position, to: (i + 1) * POSITION_STEP }))
      .filter((p) => p.from !== p.to);
    const closed = ordered.filter((s, i) => isClosed(s.type) && ordered.slice(i + 1).some((n) => !isClosed(n.type)));
    out.push({ id: `order:${entity}:${closed.map((s) => s.id).join(",")}`, kind: "order", entity, patches, closed });
  }
  const seen = new Map<string, Status>();
  for (const status of ordered) {
    const key = likeness(status.name);
    const first = key ? seen.get(key) : undefined;
    if (first && first.name !== status.name) {
      out.push({ id: `alike:${entity}:${first.id}:${status.id}`, kind: "alike", entity, status, other: first });
    } else if (key && !first) {
      seen.set(key, status);
    }
  }
  return out;
}

/** The proposals of both kinds. Lost first, then order, then alike. */
export function allProposals(
  input: {
    deal: readonly Status[];
    lead: readonly Status[];
    kinds?: readonly StatusKind[];
    /** The list of this kind only reads (pipelines), so no order proposal. */
    reads?: readonly StatusKind[];
  }
): Tidy[] {
  const kinds = input.kinds ?? (["deal", "lead"] as const);
  const all = [
    ...(kinds.includes("deal") ? proposalsFor("deal", input.deal, { several: input.reads?.includes("deal") }) : []),
    ...(kinds.includes("lead") ? proposalsFor("lead", input.lead, { several: input.reads?.includes("lead") }) : []),
  ];
  const rank = { lost: 0, order: 1, alike: 2 } as const;
  return all
    .map((t, i) => ({ t, i }))
    .sort((a, b) => rank[a.t.kind] - rank[b.t.kind] || a.i - b.i)
    .map((x) => x.t);
}

/** The proposals still to show: not postponed, and no more than the limit. */
export function shownProposals(all: readonly Tidy[], later: ReadonlySet<string>): Tidy[] {
  return all.filter((t) => !later.has(t.id));
}

const noun = (entity: StatusKind, n: number) =>
  entity === "deal" ? (n === 1 ? "deal" : "deals") : n === 1 ? "lead" : "leads";

export type TidyWords = {
  /** The question, with the numbers. */
  title: string;
  /** What the click does to the numbers. Empty when it changes none. */
  effect: string;
  /** The button. */
  action: string;
};

/**
 * The words of one proposal. `counts` maps a stage id to its count of records.
 * A stage with no count read draws no number, so the line never invents one.
 */
export function wordsOf(t: Tidy, counts: Readonly<Record<string, number | undefined>>): TidyWords {
  if (t.kind === "lost") {
    const n = counts[t.status.id];
    const holds = n === undefined ? "" : ` holds ${n} ${noun(t.entity, n)} and`;
    const title = `${t.status.name}${holds} is not marked Lost. Mark it as Lost?`;
    const kept =
      "Its win chance becomes 0%. The board draws it with Won and Lost at the end.";
    const effect =
      t.entity === "deal"
        ? `${n === undefined ? "Its deals" : `Its ${n} ${noun("deal", n)}`} leave the open pipeline and the forecast. ${kept}`
        : `No lead moves and no count changes. ${kept}`;
    return { title, effect, action: "Mark as Lost" };
  }
  if (t.kind === "alike") {
    const a = counts[t.other.id];
    const b = counts[t.status.id];
    const holds =
      a === undefined || b === undefined
        ? ""
        : ` ${t.other.name} holds ${a} and ${t.status.name} holds ${b}.`;
    return {
      title: `“${t.other.name}” and “${t.status.name}” look the same.${holds}`,
      effect: "Nothing here moves records from one stage to another. Rename one so that people can tell them apart.",
      action: `Rename “${t.status.name}”`,
    };
  }
  const list = t.closed.map((s) => s.name);
  const names = list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}` : list[0];
  return {
    title: `${names} ${t.closed.length === 1 ? "stands" : "stand"} before an open stage in the saved order. Move ${t.closed.length === 1 ? "it" : "them"} to the end?`,
    effect: "The lists, the reports and the settings then read the same order as the board.",
    action: "Move to the end",
  };
}

/** The line of a proposal that a click settled. */
export function doneLine(t: Tidy): string {
  if (t.kind === "lost") return `${t.status.name} is now marked Lost.`;
  if (t.kind === "alike") return `${t.status.name} has a new name.`;
  return "Won and Lost now stand after the open stages.";
}

/** The `PATCH` body that marks a stage Lost. Both values go together (D-CRM-10). */
export function markLostBody(): Record<string, unknown> {
  return { type: "lost", probability: CLAMPED_PROBABILITY.lost ?? 0 };
}

/** The body that puts a stage back: its type and its win chance. */
export function unmarkBody(status: Pick<Status, "type" | "probability">): Record<string, unknown> {
  return { type: status.type, probability: status.probability ?? 0 };
}

// ── "Not now" ──────────────────────────────────────────────────────────────
//
// The browser keeps each postponed proposal for one week, for each member and
// organization, with the key shape of `boardShape.ts`. A blocked store loses
// the postponement and nothing else.


export const TIDY_LATER_PREFIX = "metorite:crm:tidy-later:";
/** A postponed proposal comes back after this long. */
export const TIDY_LATER_MS = 7 * 24 * 60 * 60 * 1000;

type LaterStore = Pick<Storage, "getItem" | "setItem">;

export function tidyLaterKey(scope: string | null | undefined): string | null {
  return scope && scope.includes("|") ? `${TIDY_LATER_PREFIX}${scope}` : null;
}

/** The ids that are postponed now. Never throws. */
export function readLater(
  scope: string | null | undefined,
  now: number = Date.now(),
  store: LaterStore | null = localStore()
): Set<string> {
  const key = tidyLaterKey(scope);
  if (!key || !store) return new Set();
  try {
    const saved = JSON.parse(store.getItem(key) ?? "{}") as Record<string, unknown>;
    return new Set(
      Object.entries(saved)
        .filter(([, at]) => typeof at === "number" && now - at < TIDY_LATER_MS)
        .map(([id]) => id)
    );
  } catch {
    return new Set();
  }
}

/** Postpone one proposal. Never throws. */
export function writeLater(
  scope: string | null | undefined,
  id: string,
  now: number = Date.now(),
  store: LaterStore | null = localStore()
): void {
  const key = tidyLaterKey(scope);
  if (!key || !store) return;
  try {
    const saved = JSON.parse(store.getItem(key) ?? "{}") as Record<string, number>;
    const fresh = Object.fromEntries(Object.entries(saved).filter(([, at]) => now - at < TIDY_LATER_MS));
    store.setItem(key, JSON.stringify({ ...fresh, [id]: now }));
  } catch {
    // Blocked site data: the proposal comes back at the next visit.
  }
}
