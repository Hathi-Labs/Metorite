// ── The look of a form (CRM-FORMS WF-1a and UX-6, tasks 5891 and 5016) ─────
//
// The choices that a member has, and the one clean form of them. The server is
// `routes/crm/form_design.py`, and it checks each value again.
// `serverParity.test.ts` holds the two lists equal.

import type { FormDesign, FormLook } from "./types";

export const HEADLINE_MAX = 80;
export const INTRO_MAX = 240;
export const BUTTON_MAX = 30;
export const PICTURE_ALT_MAX = 160;
/** A main colour, as the server's `COLOR_RE`. */
export const COLOR_PATTERN = /^#[0-9a-f]{6}$/i;
export const COLOR_RULE = "A colour is # and six of 0 to 9 and a to f.";

export const LOOKS: { id: FormLook; label: string; note: string }[] = [
  { id: "clean", label: "Clean", note: "The safe choice" },
  { id: "soft", label: "Soft", note: "Rounded and friendly" },
  { id: "bold", label: "Bold", note: "For launches and events" },
  { id: "quiet", label: "Quiet", note: "Lines, and a lot of space" },
  { id: "night", label: "Night", note: "For dark websites" },
  { id: "picture", label: "Picture", note: "Your photo beside the form" },
];

export const CORNERS: { id: "auto" | "square" | "soft" | "round"; label: string }[] = [
  { id: "auto", label: "Automatic" },
  { id: "square", label: "Square" },
  { id: "soft", label: "Soft" },
  { id: "round", label: "Round" },
];

export const lookOf = (d: FormDesign | null | undefined): FormLook => d?.look ?? "clean";

/** The looks that the editor offers. Picture needs `form_kit` of `GET /crm/mode`, or a form that has it (WF-3e). */
export const looksFor = (d: FormDesign | null | undefined, kit: boolean) => LOOKS.filter((l) => l.id !== "picture" || kit || lookOf(d) === "picture");

/** The layouts of WF-3e, with the columns of WF-1a: one choice for a member. */
export const LAYOUTS = [
  { id: "one", label: "One column", note: "The questions, one under the other" },
  { id: "two", label: "Two columns", note: "A phone always shows one" },
  { id: "steps", label: "One at a time", note: "One question at a time, with Next and Back" },
  { id: "line", label: "One line", note: "Best for one or two short questions. A phone shows them one under the other" },
] as const;
export type LayoutId = (typeof LAYOUTS)[number]["id"];

export function layoutOf(d: FormDesign | null | undefined): LayoutId {
  if (d?.layout === "steps" || d?.layout === "line") return d.layout;
  return d?.columns === 2 ? "two" : "one";
}

export const layoutPatch = (id: LayoutId): Pick<FormDesign, "layout" | "columns"> => ({
  layout: id === "steps" || id === "line" ? id : null,
  columns: id === "two" ? 2 : null,
});

/** Does the editor offer the layouts, and not the columns alone? */
export const hasLayouts = (d: FormDesign | null | undefined, kit: boolean): boolean => kit || d?.layout === "steps" || d?.layout === "line";

/** Quiet draws lines and no boxes, so it has no corner to choose. */
export const hasCorners = (d: FormDesign | null | undefined): boolean => lookOf(d) !== "quiet";

/** Night is never see-through, because its words are light. */
export const hasBackground = (d: FormDesign | null | undefined): boolean => lookOf(d) !== "night";

/** What is wrong with the colour, or null. */
export function colorIssue(d: FormDesign | null | undefined): string | null {
  const color = d?.color?.trim();
  return color && !COLOR_PATTERN.test(color) ? COLOR_RULE : null;
}

/**
 * What the API takes: only the keys that change the page, in one order. So a
 * form with no choice sends `{}`, and an old form is not dirty when it opens.
 * The order and the rule are those of the server (`stored_design`).
 */
export function cleanDesign(d: FormDesign | null | undefined): FormDesign {
  const out: FormDesign = {};
  const words = (text: string | null | undefined) => (text ?? "").trim().replace(/\s+/g, " ");
  const headline = words(d?.headline);
  const intro = words(d?.intro);
  const button = words(d?.button);
  const color = d?.color?.trim().toLowerCase();
  if (headline) out.headline = headline;
  if (intro) out.intro = intro;
  if (button) out.button = button;
  if (d?.look && d.look !== "clean") out.look = d.look;
  if (d?.columns === 2) out.columns = 2;
  if (d?.corners) out.corners = d.corners;
  if (color) out.color = color;
  if (d?.background === "clear") out.background = "clear";
  if (d?.logo) out.logo = true;
  if (d?.layout === "line" || d?.layout === "steps") out.layout = d.layout;
  const picture = d?.picture?.trim();
  const alt = words(d?.picture_alt);
  if (picture) out.picture = picture;
  if (picture && alt) out.picture_alt = alt;
  return out;
}
