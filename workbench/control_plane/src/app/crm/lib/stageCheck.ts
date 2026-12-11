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

/**
 * May the check offer "Mark as Lost" for this stage? Its Undo must work.
 * - A deal stage needs a win chance of 0 already. The route sets a win chance
 *   for every pipeline, and an Undo cannot put each pipeline's own value back.
 * - A deal stage needs another visible Lost stage. Without one, the Undo would
 *   retype the only Lost stage and the route refuses it (422).
 */
export function canMarkLost(entity: StatusKind, status: Status, all: readonly Status[]): boolean {
  if (entity !== "deal") return true;
  if ((status.probability ?? 0) !== 0) return false;
  return all.some((s) => s.id !== status.id && s.type === "lost" && !s.hidden);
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
    if (!saysLost(status) || !canMarkLost(entity, status, ordered)) continue;
    // The id holds the facts, so "Not now" holds until a fact changes.
    out.push({ id: `lost:${entity}:${status.id}:${status.name}:${status.type}`, kind: "lost", entity, status });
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
    const facts = ordered.map((s) => `${s.id}@${s.position}`).join(",");
    out.push({ id: `order:${entity}:${facts}`, kind: "order", entity, patches, closed });
  }
  const seen = new Map<string, Status>();
  for (const status of ordered) {
    const key = likeness(status.name);
    const first = key ? seen.get(key) : undefined;
    if (first && first.name !== status.name) {
      out.push({
        id: `alike:${entity}:${first.id}:${first.name}:${status.id}:${status.name}`,
        kind: "alike",
        entity,
        status,
        other: first,
      });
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
    const kept = "A move into it then asks for a lost reason.";
    const effect =
      t.entity === "deal"
        ? `${n === undefined ? "Its deals" : `Its ${n} ${noun("deal", n)}`} leave the open pipeline and the forecast. ${kept}`
        : `No lead moves and no count changes. Its win chance becomes 0%. ${kept}`;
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
    effect: "This writes the saved order. The board, the lists and the reports then show them last.",
    action: "Move to the end",
  };
}

/** The line of a proposal that a click settled. */
export function doneLine(t: Tidy): string {
  if (t.kind === "lost") return `${t.status.name} is now marked Lost.`;
  if (t.kind === "alike") return `${t.status.name} has a new name.`;
  return "Won and Lost now stand after the open stages.";
}

/**
 * The `PATCH` body that marks a stage Lost. A lead status sends the type and
 * the win chance together (D-CRM-10). A deal stage sends the type only: its
 * win chance is 0 already (`canMarkLost`), and a win chance in the body would
 * be written to every pipeline.
 */
export function markLostBody(entity: StatusKind): Record<string, unknown> {
  return entity === "deal" ? { type: "lost" } : { type: "lost", probability: CLAMPED_PROBABILITY.lost ?? 0 };
}

/** The body that puts a stage back, with the same keys that the write used. */
export function unmarkBody(entity: StatusKind, status: Pick<Status, "type" | "probability">): Record<string, unknown> {
  return entity === "deal" ? { type: status.type } : { type: status.type, probability: status.probability ?? 0 };
}

/** Has the write of this proposal landed? Read from the stages on screen. */
export function isDone(t: Tidy, deal: readonly Status[], lead: readonly Status[]): boolean {
  const list = t.entity === "deal" ? deal : lead;
  const now = (id: string) => list.find((s) => s.id === id);
  if (t.kind === "lost") return now(t.status.id)?.type === "lost";
  if (t.kind === "alike") {
    const s = now(t.status.id);
    return !!s && s.name !== t.status.name;
  }
  return t.patches.every((p) => now(p.id)?.position === p.to);
}

// ── "Not now" ──────────────────────────────────────────────────────────────
//
// The browser keeps each postponed proposal, for each member and organization,
// with the key shape of `boardShape.ts`. The id of a proposal holds the facts
// that it reads, so it comes back when a fact changes and not before. A blocked
// store loses the postponement and nothing else.

export const TIDY_LATER_PREFIX = "metorite:crm:tidy-later:";

type LaterStore = Pick<Storage, "getItem" | "setItem">;

export function tidyLaterKey(scope: string | null | undefined): string | null {
  return scope && scope.includes("|") ? `${TIDY_LATER_PREFIX}${scope}` : null;
}

/** The ids that are postponed. Never throws. */
export function readLater(scope: string | null | undefined, store: LaterStore | null = localStore()): Set<string> {
  const key = tidyLaterKey(scope);
  if (!key || !store) return new Set();
  try {
    const saved = JSON.parse(store.getItem(key) ?? "[]") as unknown;
    return new Set(Array.isArray(saved) ? saved.filter((v): v is string => typeof v === "string") : []);
  } catch {
    return new Set();
  }
}

/** Postpone one proposal. Never throws. */
export function writeLater(
  scope: string | null | undefined,
  id: string,
  store: LaterStore | null = localStore()
): void {
  const key = tidyLaterKey(scope);
  if (!key || !store) return;
  try {
    store.setItem(key, JSON.stringify([...readLater(scope, store), id]));
  } catch {
    // Blocked site data: the proposal comes back at the next visit.
  }
}
