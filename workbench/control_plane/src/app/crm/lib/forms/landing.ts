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
export const ALT_MAX = 160;
export const CAPTION_MAX = 160;
export const PICTURES_MAX = 3;
/** The most bytes of one picture file (`form_pictures.UPLOAD_MAX`). */
export const PICTURE_BYTES = 5 * 1024 * 1024;
/** The most letters of the whole page as the server stores it (`form_landing.LANDING_MAX`). */
export const LANDING_MAX = 16000;

/** The kinds of a part. */
export const KINDS = ["form", "points", "text", "quote", "questions", "picture"] as const;
export type PartKind = (typeof KINDS)[number];

/** The plain name of each kind. A member never reads the word "kind". */
export const KIND_NAMES: Record<PartKind, string> = {
  form: "The form",
  points: "Key points",
  text: "Text",
  quote: "What a customer says",
  questions: "Questions",
  picture: "A picture",
};

/** One line under each name, in the list that offers a part. */
export const KIND_NOTES: Record<PartKind, string> = {
  form: "Your questions and the send button.",
  points: "Two to six short reasons, side by side.",
  text: "A few paragraphs.",
  quote: "A few words from one customer.",
  questions: "Questions that visitors ask, with your answers.",
  picture: "A photo or a drawing, with a line under it.",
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
    case "picture":
      return { kind, id: "", alt: "", caption: "" };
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
  const count = (k: PartKind) => parts.filter((p) => p.kind === k).length;
  const most: Partial<Record<PartKind, number>> = { form: 1, picture: PICTURES_MAX };
  return KINDS.filter((k) => count(k) < (most[k] ?? PARTS_MAX));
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

/** Move the part at `index` to the top. A picture there shows beside the headline. */
export function firstPart(landing: Landing, index: number): Landing {
  const part = landing.parts[index];
  if (!part || index === 0) return landing;
  return { parts: [part, ...landing.parts.filter((_, i) => i !== index)] };
}

/**
 * Put the picture `id` into the picture part that held `was` when its upload began ("" for a blank part).
 * A save or a change of the chat can make the page a new object while a file goes up, so this looks at the
 * page as it is now. Null: no part holds `was`, so there is no place for it.
 */
export function placePicture(landing: Landing | null | undefined, was: string, id: string): Landing | null {
  const at = landing?.parts.findIndex((p) => p.kind === "picture" && str(p.id) === was) ?? -1;
  return landing && at >= 0 ? patchPart(landing, at, { id }) : null;
}

/** What the editor says when a picture has no place on the page any more. */
export const LATE_PICTURE = "The picture was not added, because the page changed while it was read. Add it again.";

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
export function partProblems(p: { kind: string } & Record<string, unknown>, label?: string): string[] {
  const name = label ?? nameOf(p);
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
    case "picture":
      if (!str(p.id)) out.push(`${name}: choose a picture.`);
      else need(p.alt, "what it shows");
      break;
    default:
      break;
  }
  return out;
}

/** What is wrong with a picture file before it is sent, or null. The server reads the bytes and checks again. */
export function pictureIssue(file: { size: number; type: string; name: string }): string | null {
  const ok = file.type ? ["image/png", "image/jpeg"].includes(file.type) : /\.(png|jpe?g)$/i.test(file.name);
  if (!ok) return "Use a PNG or a JPEG picture.";
  return file.size > PICTURE_BYTES ? "This picture is larger than 5 MB. Make it smaller, then add it again." : null;
}

/** The words of a picture in the preview while the member has not written them. No page goes live with them. */
export const NO_WORDS_YET = "This picture has no words yet.";

/**
 * The letters of the page as the server writes it: an empty text is no key, and a
 * separator is ", " or ": " (`form_landing._size`). A little high, never low.
 */
export function pageSize(value: unknown): number {
  const write = (v: unknown): string => {
    if (typeof v === "string") return JSON.stringify(v.trim());
    if (Array.isArray(v)) return `[${v.map(write).join(", ")}]`;
    if (v && typeof v === "object") {
      return `{${Object.entries(v).filter(([, x]) => x !== "" && x !== null && x !== undefined).map(([k, x]) => `${JSON.stringify(k)}: ${write(x)}`).join(", ")}}`;
    }
    return JSON.stringify(v);
  };
  return write(value).length;
}

export const TOO_LONG = "The page is too long. Make a text shorter or take a part out.";

/** The problems of the whole page. A kind that the page holds twice gets a number, so two lines never read the same. */
export function landingProblems(landing: Landing | null | undefined): string[] {
  if (!landing) return [];
  const seen: Record<string, number> = {};
  const total: Record<string, number> = {};
  for (const p of landing.parts) total[p.kind] = (total[p.kind] ?? 0) + 1;
  const out = landing.parts.flatMap((p) => {
    seen[p.kind] = (seen[p.kind] ?? 0) + 1;
    return partProblems(p, total[p.kind] > 1 ? `${nameOf(p)} ${seen[p.kind]}` : undefined);
  });
  if (landing.parts.length > PARTS_MAX) out.push(`A page has ${PARTS_MAX} parts at most.`);
  if (pageSize(landing) > LANDING_MAX) out.push(TOO_LONG);
  return out;
}

/**
 * The page for the preview: a part that is not ready waits, so one empty box never stops the page from showing.
 * A picture shows as soon as the server holds it, before the member writes what it shows.
 */
export function readyLanding(landing: Landing | null | undefined): Landing | null {
  if (!landing) return null;
  const parts = landing.parts.map((p) => (p.kind === "picture" && str(p.id) && !str(p.alt).trim() ? { ...p, alt: NO_WORDS_YET } : p));
  return { parts: parts.filter((p) => kindOf(p) !== null && partProblems(p).length === 0) };
}

/** The plain name of each part in page order, for the publish confirm. */
export const partNames = (landing: Landing | null | undefined): string[] => partsOf(landing).map(nameOf);

// ── Undo (the Page card) ────────────────────────────────────────────────────

/** What Undo holds: the whole page before the first change, the page that the change made, and what to say. */
export type Undo = { before: Landing | null; beforeIds: string[]; after: Landing | null; what: string; removed: number };

/** The Undo after a remove. A second remove keeps the page before the FIRST one, so one Undo brings back both. */
export function undoAfterRemove(prev: Undo | null, landing: Landing, ids: string[], next: Landing, part: { kind: string }): Undo {
  const first = prev && prev.removed > 0 && prev.after === landing ? prev : { before: landing as Landing | null, beforeIds: ids, removed: 0 };
  const removed = first.removed + 1;
  return {
    before: first.before,
    beforeIds: first.beforeIds,
    after: next,
    removed,
    what: removed === 1 ? `Removed ${nameOf(part).toLowerCase()}.` : `Removed ${removed} parts.`,
  };
}

/** The Undo after "Make it a plain form": it holds the whole page. */
export const undoAfterPlain = (landing: Landing, ids: string[]): Undo => ({
  before: landing, beforeIds: ids, after: null, what: "The page is a plain form now.", removed: 0,
});

/**
 * The Undo to show. It shows only while the page is the very object that the change made.
 * After a Discard, a save or a change of the chat the page is another object, so an old part never returns.
 */
export const undoShown = (undo: Undo | null, landing: Landing | null): Undo | null => (undo && undo.after === landing ? undo : null);
