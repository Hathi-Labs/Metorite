// The state of the signature window (WS-17 SG-3b, fix round 1). Pure functions,
// so the runner (no DOM) tests each step. `components/SignatureSetup.tsx` holds
// one state and draws it.
//
// Three rules live here:
// 1. A change of a field builds on the state of NOW. An upload that ends late
//    never puts old text back.
// 2. The "saved" view shows and saves the stored signature. The changes that
//    the member left in the form stay, and the view says so.
// 3. The member's own text and the text drawn from a layout are two drafts. One
//    never writes over the other.
import {
  cleanFields, firstView, layoutBody, startReply,
  type ReplyMode, type SignatureFields, type SignatureLayout, type SignatureSettings,
  type SignatureSettingsBody, type SignatureView,
} from "./signatureForm";
import type { AssistantSettings } from "./types";

/** One text of the editor. */
export interface SignatureDraft {
  html: string;
  /** True after the member acts in the editor. The editor rewrites the HTML when
   *  it loads it and reports a change. That report is not an edit. */
  touched: boolean;
  /** The layout and the fields that the text was drawn from. "" for own text. */
  from: string;
}

export interface SignatureWindow {
  row: SignatureSettings;
  views: SignatureView[];
  layout: SignatureLayout | null;
  /** Null until the member changes a field, so a profile that is still loading
   *  fills the form when it comes. */
  edited: SignatureFields | null;
  reply: ReplyMode;
  own: SignatureDraft;
  drawn: SignatureDraft | null;
  /** The draft that the editor shows. */
  editing: "own" | "drawn";
}

type W = SignatureWindow;
const ownText = (html: string): SignatureDraft => ({ html, touched: false, from: "" });

export function openWindow(
  row: SignatureSettings, settings: Pick<AssistantSettings, "signature">,
): W {
  return {
    row, views: [firstView(row, settings)], layout: row.layout, edited: null,
    reply: startReply(row, settings), own: ownText(settings.signature || ""), drawn: null,
    editing: "own",
  };
}

export const viewOf = (w: W): SignatureView => w.views[w.views.length - 1];
export const goTo = (w: W, view: SignatureView): W => ({ ...w, views: [...w.views, view] });
/** Back also leaves the drawing, so an editor below it shows the own text. The
 *  drawing keeps its edit for the next "Edit as HTML". */
export const goBack = (w: W): W => ({ ...w, views: w.views.slice(0, -1), editing: "own" });

/** From the form, a pick goes back to the form, so Back never loops. */
export function pickLayout(w: W, layout: SignatureLayout): W {
  const fromForm = w.views[w.views.length - 2] === "form";
  return { ...w, layout, views: fromForm ? w.views.slice(0, -1) : [...w.views, "form"] };
}

/** One change of the form. `start` is what the form shows before the first
 *  change. The patch holds the changed fields only. */
export const changeFields = (w: W, start: SignatureFields, patch: SignatureFields): W =>
  ({ ...w, edited: { ...(w.edited ?? start), ...patch } });

// ── The saved view ──────────────────────────────────────────────────────────

/** True when the form holds a layout or a field that the store does not. */
export function hasOpenChanges(w: W): boolean {
  if (w.row.mode !== "template") return false;
  const fields = JSON.stringify(cleanFields(w.edited ?? w.row.fields));
  return w.layout !== w.row.layout || fields !== JSON.stringify(cleanFields(w.row.fields));
}

export const dropChanges = (w: W): W =>
  ({ ...w, layout: w.row.layout, edited: null, reply: w.row.reply_mode });

/** The save of the saved view: the stored signature with the reply choice. The
 *  open changes of the form never go with it. */
export function savedBody(w: W): SignatureSettingsBody | null {
  const { account_id, layout, fields } = w.row;
  return layout ? layoutBody(account_id, layout, fields, w.reply) : null;
}

/** The store answered a save. The open changes stay in the form. */
export const keepRow = (w: W, row: SignatureSettings): W => ({ ...w, row: { ...w.row, ...row } });

// ── The two drafts of the editor ────────────────────────────────────────────

export const draftOf = (w: W): SignatureDraft => (w.editing === "drawn" && w.drawn) || w.own;

const putDraft = (w: W, draft: SignatureDraft): W =>
  w.editing === "drawn" ? { ...w, drawn: draft } : { ...w, own: draft };

export const touchDraft = (w: W): W =>
  draftOf(w).touched ? w : putDraft(w, { ...draftOf(w), touched: true });

export const editDraft = (w: W, html: string): W =>
  draftOf(w).touched ? putDraft(w, { ...draftOf(w), html }) : w;

export const openOwnText = (w: W): W => goTo({ ...w, editing: "own" }, "html");

/** "Edit as HTML" on the layout that the member sees. An edit of the same
 *  drawing stays. `again` is true when a changed detail replaces an edit. */
export function openDrawing(w: W, from: string, html: string): { next: W; again: boolean } {
  const same = !!w.drawn?.touched && w.drawn.from === from;
  const drawn = same ? w.drawn : { html, touched: false, from };
  return {
    next: goTo({ ...w, editing: "drawn", drawn }, "html"),
    again: !!w.drawn?.touched && !same,
  };
}

/** "Use my earlier signature": the member's own text, with an edit that is not
 *  saved. The own draft itself does not change. */
export const withOwnText = (w: W): W => putDraft(w, { ...draftOf(w), html: w.own.html, touched: false });

/** True when a save of the drawing writes over the member's own text. */
export const replacesOwnText = (w: W): boolean =>
  w.editing === "drawn" && !!w.own.html.trim() && w.own.html.trim() !== draftOf(w).html.trim();

/** The HTML save went in. Only the member's own text is in use now, so the
 *  window has no layout view to go back to. */
export const htmlSaved = (w: W, html: string, row: SignatureSettings | null): W => ({
  ...(row ? keepRow(w, row) : w),
  views: ["html"], editing: "own", own: ownText(html), drawn: null,
});

/** The HTML is in the store, and the second save failed. The editor shows what
 *  the store holds, and the views stay for another try. */
export const htmlHalfSaved = (w: W, html: string): W =>
  ({ ...putDraft(w, { ...draftOf(w), html, touched: false }), own: ownText(html) });

/** The line above the editor. It says what the mail carries NOW, which the
 *  stored mode decides, and then what a save does. */
export function editorLine(w: W, stored: string): string {
  if (w.editing === "own") return "Or pick a layout, and we draw it with your name and company.";
  const now = w.row.mode === "template" ? "Your mail keeps the layout"
    : stored.trim() ? "Your mail keeps your own signature" : "Your mail has no signature";
  const save = replacesOwnText(w) ? "Save replaces the earlier signature that you wrote."
    : "An edit can change its spacing and colours.";
  return `${now} until you save here. ${save}`;
}
