// ── The look of a form (CRM-FORMS WF-1a and UX-6, tasks 5891 and 5016) ─────
//
// The choices that a member has, and the one clean form of them. The server is
// `routes/crm/form_design.py`, and it checks each value again.
// `serverParity.test.ts` holds the two lists equal.

import type { FormDesign, FormLook } from "./types";

export const HEADLINE_MAX = 80;
export const INTRO_MAX = 240;
export const BUTTON_MAX = 30;
/** A main colour, as the server's `COLOR_RE`. */
export const COLOR_PATTERN = /^#[0-9a-f]{6}$/i;
export const COLOR_RULE = "A colour is # and six of 0 to 9 and a to f.";

export const LOOKS: { id: FormLook; label: string; note: string }[] = [
  { id: "clean", label: "Clean", note: "The safe choice" },
  { id: "soft", label: "Soft", note: "Rounded and friendly" },
  { id: "bold", label: "Bold", note: "For launches and events" },
  { id: "quiet", label: "Quiet", note: "Your website shows behind it" },
  { id: "night", label: "Night", note: "For dark websites" },
];

export const CORNERS: { id: "auto" | "square" | "soft" | "round"; label: string }[] = [
  { id: "auto", label: "Automatic" },
  { id: "square", label: "Square" },
  { id: "soft", label: "Soft" },
  { id: "round", label: "Round" },
];

export const lookOf = (d: FormDesign | null | undefined): FormLook => d?.look ?? "clean";

/** Quiet draws lines and no boxes, so it has no corner to choose. */
export const hasCorners = (d: FormDesign | null | undefined): boolean => lookOf(d) !== "quiet";

/** Quiet is always see-through. Night never is, because its words are light. */
export const hasBackground = (d: FormDesign | null | undefined): boolean => !["quiet", "night"].includes(lookOf(d));

/** A colour that is not valid, or null. The server refuses it. */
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
  return out;
}
