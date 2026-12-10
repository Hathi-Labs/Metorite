// ── The parts of a landing page (CRM-FORMS WF-4, slice LP-2, task 5900) ─────
//
// The Page card of the editor builds `landing`: 1 to 8 parts in the order of
// the page, and exactly one `form`. This file holds the rules with no React, so
// a test can run them. The limits are those of `form_landing.py`, and
// `serverParity.test.ts` fails when one differs. The server checks each part
// again. A part here that is not ready never goes to the preview.

import type { Landing } from "./types";

export const PARTS_MAX = 8;
export const TITLE_MAX = 80;
export const POINT_MAX = 60;
export const POINT_TEXT_MAX = 200;
export const TEXT_MAX = 1200;
export const QUOTE_MAX = 300;
export const NAME_MAX = 80;
export const QUESTION_MAX = 120;
export const ANSWER_MAX = 600;
export const POINTS_MIN = 2;
export const POINTS_MAX = 6;
export const QUESTIONS_MAX = 8;

/** The kinds that LP-2 offers. LP-3 adds `picture`. */
export const KINDS = ["form", "points", "text", "quote", "questions"] as const;
export type PartKind = (typeof KINDS)[number];

/** The plain name of each kind. A member never reads the word "kind". */
export const KIND_NAMES: Record<PartKind, string> = {
  form: "The form",
  points: "Key points",
  text: "Text",
  quote: "What a customer says",
  questions: "Questions",
};

/** One line under each name, in the list that offers a part. */
export const KIND_NOTES: Record<PartKind, string> = {
  form: "Your questions and the send button.",
  points: "Two to six short reasons, side by side.",
  text: "A few paragraphs.",
  quote: "A few words from one customer.",
  questions: "Questions that visitors ask, with your answers.",
};

export type Part = { kind: PartKind } & Record<string, unknown>;

const kindOf = (p: { kind: string }): PartKind | null => ((KINDS as readonly string[]).includes(p.kind) ? (p.kind as PartKind) : null);
const str = (v: unknown): string => (typeof v === "string" ? v : "");
const rows = (v: unknown): Record<string, unknown>[] => (Array.isArray(v) ? (v as Record<string, unknown>[]) : []);

/** The page that "Make this a landing page" starts: the form alone. */
export const startLanding = (): Landing => ({ parts: [{ kind: "form" }] });

/** A part with nothing typed yet. */
export function blankPart(kind: PartKind): Part {
  switch (kind) {
    case "form":
      return { kind, title: "" };
    case "points":
      return { kind, title: "", items: [{ title: "", text: "" }, { title: "", text: "" }] };
    case "text":
      return { kind, title: "", text: "" };
    case "quote":
      return { kind, text: "", name: "", role: "" };
    case "questions":
      return { kind, title: "", items: [{ question: "", answer: "" }] };
  }
}

export const partsOf = (landing: Landing | null | undefined): Part[] => (landing?.parts ?? []) as Part[];

/** The name of a part for a list, and for the publish confirm. A kind that this editor does not know keeps its own word. */
export const nameOf = (p: { kind: string }): string => {
  const k = kindOf(p);
  return k ? KIND_NAMES[k] : "A part";
};

/** The kinds that "Add a part" offers: not the second form, and none once the page is full. */
export function addable(landing: Landing | null | undefined): PartKind[] {
  const parts = partsOf(landing);
  if (parts.length >= PARTS_MAX) return [];
  const hasForm = parts.some((p) => p.kind === "form");
  return KINDS.filter((k) => k !== "form" || !hasForm);
}

/** A blank part of `kind` at the end of the page. */
export function addPart(landing: Landing, kind: PartKind): Landing {
  return addable(landing).includes(kind) ? { parts: [...landing.parts, blankPart(kind)] } : landing;
}

/** Move the part at `index` by `by` places. A move off the ends does nothing. */
export function movePart(landing: Landing, index: number, by: -1 | 1): Landing {
  const to = index + by;
  if (index < 0 || index >= landing.parts.length || to < 0 || to >= landing.parts.length) return landing;
  const parts = [...landing.parts];
  [parts[index], parts[to]] = [parts[to], parts[index]];
  return { parts };
}

/** Take a part out. The form stays: the page needs it. */
export function removePart(landing: Landing, index: number): Landing {
  if (landing.parts[index]?.kind === "form") return landing;
  return { parts: landing.parts.filter((_, i) => i !== index) };
}

/** Put a removed part back at its place, or at the end when the page is shorter now. */
export function restorePart(landing: Landing, part: Part, index: number): Landing {
  if (landing.parts.length >= PARTS_MAX) return landing;
  const parts = [...landing.parts];
  parts.splice(Math.min(index, parts.length), 0, part);
  return { parts };
}

export function patchPart(landing: Landing, index: number, patch: Record<string, unknown>): Landing {
  return { parts: landing.parts.map((p, i) => (i === index ? { ...p, ...patch } : p)) };
}

/** True when the count of letters is close to the limit: the field then shows it. */
export const nearLimit = (length: number, limit: number): boolean => length >= Math.floor(limit * 0.8);

// ── What is ready ───────────────────────────────────────────────────────────

/** The things that stop a part from saving, in plain words. An empty list: the part is ready. */
export function partProblems(p: { kind: string } & Record<string, unknown>): string[] {
  const name = nameOf(p);
  const out: string[] = [];
  const need = (value: unknown, what: string) => {
    if (!str(value).trim()) out.push(`${name}: write ${what}.`);
  };
  switch (kindOf(p)) {
    case "points": {
      const items = rows(p.items);
      if (items.length < POINTS_MIN) out.push(`${name}: add at least ${POINTS_MIN} points.`);
      if (items.some((i) => !str(i.title).trim())) out.push(`${name}: give each point a title.`);
      break;
    }
    case "text":
      need(p.text, "the text");
      break;
    case "quote":
      need(p.text, "what the customer says");
      need(p.name, "the customer's name");
      break;
    case "questions": {
      const items = rows(p.items);
      if (items.length < 1) out.push(`${name}: add at least 1 question.`);
      if (items.some((i) => !str(i.question).trim() || !str(i.answer).trim())) out.push(`${name}: write each question and its answer.`);
      break;
    }
    default:
      break;
  }
  return out;
}

/** The problems of the whole page. */
export function landingProblems(landing: Landing | null | undefined): string[] {
  if (!landing) return [];
  const out = landing.parts.flatMap((p) => partProblems(p));
  if (landing.parts.length > PARTS_MAX) out.push(`A page has ${PARTS_MAX} parts at most.`);
  return out;
}

/** The page for the preview: a part that is not ready waits, so one empty box never stops the page from showing. */
export function readyLanding(landing: Landing | null | undefined): Landing | null {
  if (!landing) return null;
  return { parts: landing.parts.filter((p) => kindOf(p) !== null && partProblems(p).length === 0) };
}

/** The plain name of each part in page order, for the publish confirm. */
export const partNames = (landing: Landing | null | undefined): string[] => partsOf(landing).map(nameOf);
