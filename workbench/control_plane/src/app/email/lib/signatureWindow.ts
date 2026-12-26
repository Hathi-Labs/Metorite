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

/** The layout and the fields of one drawing. */
export interface SignatureSource {
  layout: SignatureLayout;
  fields: SignatureFields;
}

/** One text of the editor. */
export interface SignatureDraft {
  html: string;
  /** The text that the editor started from: as it came, and as the editor wrote
   *  it at the load. A text that is neither of them is an edit. */
  first: string[];
  /** True after the member acts in the editor. The editor rewrites the HTML when
   *  it loads it and reports a change. That report is not an edit. */
  touched: boolean;
  /** The source of the drawing as one string. The own text in the place of a
   *  drawing keeps it, so its edit comes back too. "" for own text outside one. */
  from: string;
  /** What a save of this text stores beside it. Null for own text, which stores
   *  the layout and the fields of the form. */
  source: SignatureSource | null;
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
  /** True when a changed detail made a new drawing in the place of an edit. */
  redrawn: boolean;
}

type W = SignatureWindow;
const ownText = (html: string): SignatureDraft => ({ html, first: [html], touched: false, from: "", source: null });
/** A click alone is not an edit. */
const isEdited = (d: SignatureDraft | null): boolean => !!d?.touched && !d.first.includes(d.html);

export function openWindow(
  row: SignatureSettings, settings: Pick<AssistantSettings, "signature">,
): W {
  return {
    row, views: [firstView(row, settings)], layout: row.layout, edited: null,
    reply: startReply(row, settings), own: ownText(settings.signature || ""), drawn: null,
    editing: "own", redrawn: false,
  };
}

export const viewOf = (w: W): SignatureView => w.views[w.views.length - 1];
export const goTo = (w: W, view: SignatureView): W => ({ ...w, views: [...w.views, view] });
/** Back also leaves the drawing, so an editor below it shows the own text. The
 *  drawing keeps its edit for the next "Edit as HTML". */
export const goBack = (w: W): W => ({ ...w, views: w.views.slice(0, -1), editing: "own", redrawn: false });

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
  draftOf(w).touched ? putDraft(w, { ...draftOf(w), html })
    : putDraft(w, { ...draftOf(w), first: [draftOf(w).first[0], html] });

export const openOwnText = (w: W): W => goTo({ ...w, editing: "own" }, "html");

/** "Edit as HTML" on the layout that the member sees. An edited text comes back
 *  while the layout and the fields are the same. A text with no edit gives the
 *  drawing. `w` is the state of NOW: the drawing comes from the server,
 *  and the window can change during that wait. A member who left the view that
 *  asked for the drawing keeps the view of now. */
export function openDrawing(w: W, asked: SignatureView, source: SignatureSource, html: string): W {
  if (viewOf(w) !== asked) return w;
  const from = JSON.stringify([source.layout, source.fields]);
  const edited = isEdited(w.drawn);
  const same = w.drawn?.from === from;
  const drawn = edited && same ? w.drawn : { ...ownText(html), from, source };
  return goTo({ ...w, editing: "drawn", drawn, redrawn: edited && !same }, "html");
}

/** What the save of the editor stores beside the text: the layout and the fields
 *  of the drawing on screen. Changes in the form that the drawing does not show
 *  never go with it. */
export const htmlSource = (w: W, form: { layout: SignatureLayout | null; fields: SignatureFields }) =>
  draftOf(w).source ?? form;

/** "Use my earlier signature": the member's own text, with an edit that is not
 *  saved. The own draft itself does not change. The text takes the place of the
 *  drawing and keeps its source. So the next "Edit as HTML" shows the layout, or
 *  the words that the member typed here. */
export const withOwnText = (w: W): W => {
  const { from, source } = draftOf(w);
  return { ...putDraft(w, { ...ownText(w.own.html), from, source }), redrawn: false };
};

/** True when a save of the drawing writes over the member's own text. */
export const replacesOwnText = (w: W): boolean =>
  w.editing === "drawn" && !!w.own.html.trim() && w.own.html.trim() !== draftOf(w).html.trim();

/** The HTML save went in. Only the member's own text is in use now, so the
 *  window has no layout view to go back to. */
export const htmlSaved = (w: W, html: string, row: SignatureSettings | null): W => ({
  ...(row ? keepRow(w, row) : w),
  views: ["html"], editing: "own", own: ownText(html), drawn: null, redrawn: false,
});

/** The HTML is in the store, and the second save failed. The editor shows what
 *  the store holds, and the views stay for another try. */
export const htmlHalfSaved = (w: W, html: string): W =>
  ({ ...putDraft(w, { ...draftOf(w), html, first: [html], touched: false }), own: ownText(html) });

/** The line above the editor. It says what the mail carries NOW, which the
 *  stored mode decides, and then what a save does. A text that was never stored
 *  is not in the mail, so a save replaces nothing. */
export function editorLine(w: W, stored: string): string {
  if (w.editing === "own") return "Or pick a layout, and we draw it with your name and company.";
  const now = w.row.mode === "template" ? "Your mail keeps the layout"
    : stored.trim() ? "Your mail keeps your own signature" : "Your mail has no signature";
  const save = stored.trim() && replacesOwnText(w) ? "Save replaces the earlier signature that you wrote."
    : "An edit can change its spacing and colours.";
  return `${now} until you save here. ${save}`;
}
