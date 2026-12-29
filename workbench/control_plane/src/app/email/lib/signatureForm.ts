// The signature form (WS-17 SG-3b, `email_app_master_plan.md` §23.3.1,
// §23.3.9 and §23.3.10). Pure functions, so the runner (no DOM) tests each rule.
// `components/SignatureForm.tsx` draws them.
//
// The browser never renders a signature by itself (D-EM-65). The preview route
// draws each layout with the renderer of the send.
import { failureWords } from "@/lib/failureWords";

import table from "./signatureLayouts.json";
import { savesDone, type SignatureSave } from "./signatureSave";
import type { AssistantSettings } from "./types";

export type SignatureLayout = "classic" | "stacked" | "minimal" | "photo" | "compact";
export type ReplyMode = "full" | "short" | "none";
export type SignatureTextField =
  | "name" | "title" | "company" | "phone" | "mobile" | "email" | "website" | "address" | "legal";
export type SignatureField = SignatureTextField | "links" | "logo" | "photo";

export interface SignaturePicture { url: string; width: number; height: number }
export interface SignatureLink { label: string; url: string }

/** The field map of §23.3.1, as the renderer reads it. */
export type SignatureFields = Partial<Record<SignatureTextField, string>> & {
  accent?: string;
  links?: SignatureLink[];
  logo?: SignaturePicture | null;
  photo?: SignaturePicture | null;
};

/** The answer of `GET /email/signature/settings`. */
export interface SignatureSettings {
  account_id: string;
  mode: "custom" | "template" | "company";
  layout: SignatureLayout | null;
  fields: SignatureFields;
  reply_mode: ReplyMode;
  layouts?: string[];
  image_upload?: boolean;
}

/** The body of `PUT /email/signature/settings`. The route refuses any other key. */
export type SignatureSettingsBody = Pick<
  SignatureSettings, "account_id" | "mode" | "layout" | "fields" | "reply_mode"
>;

export interface SignaturePreview { layout: SignatureLayout; html: string; text: string }

/** The five layouts, in the order of the gallery, with the words of the form. */
export const LAYOUTS: { id: SignatureLayout; name: string; note: string }[] = [
  { id: "classic", name: "Logo beside", note: "Your logo at the left, then your details" },
  { id: "stacked", name: "Logo above", note: "A wide logo on top, then your details" },
  { id: "minimal", name: "Text only", note: "A plain style, with no picture" },
  { id: "photo", name: "Photo beside", note: "Your photo at the left, then your details" },
  { id: "compact", name: "One line", note: "Your name, title, company and phone" },
];

export const layoutName = (id: SignatureLayout | null): string =>
  LAYOUTS.find((l) => l.id === id)?.name ?? "";

/** The most characters of each text field, and the most links. The same file
 *  feeds `test_email_signature_render.py`, which holds it to the renderer. */
export const CAPS: Record<SignatureTextField, number> = table.caps;
export const MAX_LINKS: number = table.maxLinks;

/** True when `layout` draws `field`. The form hides each other field, and it
 *  keeps the value for a change of layout. */
export function shows(layout: SignatureLayout, field: SignatureField): boolean {
  return (table.layouts[layout] as string[]).includes(field);
}

// ── The start of the form (§23.3.1) ─────────────────────────────────────────

/** What the form reads of the member. Each part can be absent. */
export interface SignatureProfile {
  person?: {
    name?: string | null;
    preferred_name?: string | null;
    title?: string | null;
    phone?: string | null;
    links?: Record<string, unknown> | null;
  } | null;
  /** The name of the signed-in session, for a member with no `people` row. */
  sessionName?: string | null;
  /** The address of the mailbox. */
  mailbox?: string | null;
  company?: string | null;
}

const line = (v: unknown): string => (typeof v === "string" ? v.trim().replace(/\s+/g, " ") : "");

/** The words that a person expects for the two keys of the profile form. */
const LINK_NAMES: Record<string, string> = { linkedin: "LinkedIn", github: "GitHub" };
const linkLabel = (key: string): string =>
  LINK_NAMES[key.toLowerCase()] ?? key.charAt(0).toUpperCase() + key.slice(1);

/** True when the renderer makes a link of `url`: https, or a bare host. */
export function canLink(url: string): boolean {
  const u = url.trim();
  if (/[\s"'<>\\]/.test(u)) return false;
  if (/^https:\/\/.+/i.test(u)) return true;
  return /^[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?:\/.*)?$/.test(u);
}

/** The first four links of the profile. `people.links` is an object, and the
 *  key gives the label. A value that is no web address stays out. */
export function profileLinks(links: Record<string, unknown> | null | undefined): SignatureLink[] {
  return Object.entries(links ?? {})
    .map(([key, value]) => ({ label: linkLabel(key.trim()), url: line(value) }))
    .filter((l) => l.label && canLink(l.url))
    .slice(0, MAX_LINKS);
}

/** The first fields of a new signature. The phone stays out (SG-Q3), because
 *  it is private and a signature goes outside. The address of the mailbox stays
 *  out, because the recipient has it. */
export function prefill(p: SignatureProfile): SignatureFields {
  const name =
    line(p.person?.preferred_name) || line(p.person?.name) || line(p.sessionName) || line(p.mailbox);
  return cleanFields({
    name,
    title: line(p.person?.title),
    company: line(p.company),
    links: profileLinks(p.person?.links),
  });
}

/** The phone that "Use my profile phone" puts in, or "" for no button. */
export const profilePhone = (p: SignatureProfile): string => line(p.person?.phone);

const TEXT_FIELDS = Object.keys(table.caps) as SignatureTextField[];

/** The fields that a save and a preview send: each value on one line, inside
 *  its cap, and no empty value. */
export function cleanFields(f: SignatureFields): SignatureFields {
  const out: SignatureFields = {};
  for (const key of TEXT_FIELDS) {
    const value = line(f[key]).slice(0, CAPS[key]).trim();
    if (value) out[key] = value;
  }
  if (f.accent) out.accent = f.accent;
  const links = (f.links ?? [])
    .map((l) => ({ label: line(l.label), url: line(l.url) }))
    .filter((l) => l.url)
    .slice(0, MAX_LINKS);
  if (links.length) out.links = links;
  if (f.logo) out.logo = f.logo;
  if (f.photo) out.photo = f.photo;
  return out;
}

const storedHtml = (s: Pick<AssistantSettings, "signature">): string => (s.signature ?? "").trim();

/** True for a mailbox that never had a signature, of either kind. */
const isNew = (row: SignatureSettings, stored: string): boolean =>
  row.mode !== "template" && !stored && row.layout === null;

/** The fields that the form opens with: the saved ones, else the profile. */
export function startFields(row: SignatureSettings, profile: SignatureProfile): SignatureFields {
  return Object.keys(row.fields ?? {}).length ? { ...row.fields } : prefill(profile);
}

/** SG-Q2: a new signature starts with Short for replies. An existing mailbox
 *  keeps what it has. */
export function startReply(
  row: SignatureSettings, settings: Pick<AssistantSettings, "signature">,
): ReplyMode {
  return isNew(row, storedHtml(settings)) ? "short" : row.reply_mode;
}

// ── The states (§23.3.9) ────────────────────────────────────────────────────

/** What the window shows. `saved` is a layout signature in use, and `html` is
 *  the free editor. */
export type SignatureView = "gallery" | "form" | "saved" | "html";

export function firstView(
  row: SignatureSettings, settings: Pick<AssistantSettings, "signature">,
): SignatureView {
  if (row.mode === "template" && row.layout) return "saved";
  return storedHtml(settings) ? "html" : "gallery";
}

/** What the first read gives. `off` is the window of before SG-3b. */
export type SignatureOpen =
  | { kind: "off" }
  | { kind: "failed"; error: string }
  | { kind: "ready"; row: SignatureSettings; person: SignatureProfile["person"] };

export interface SignatureOpenApi {
  getSignatureSettings(accountId: string): Promise<SignatureSettings>;
  getMyProfile(): Promise<{ person?: SignatureProfile["person"] }>;
}

/** The first read. No other answer of the gateway tells the state of the flag,
 *  so this one request asks for it. A 404 is the flag off, and then nothing else
 *  goes out. A profile that does not load leaves its fields empty. A save of the
 *  last window ends first, so no old signature comes back. */
export async function openSignature(
  accountId: string, api: SignatureOpenApi,
): Promise<SignatureOpen> {
  let row: SignatureSettings;
  await savesDone(accountId);
  try {
    row = await api.getSignatureSettings(accountId);
  } catch (e) {
    if ((e as { status?: number }).status === 404) return { kind: "off" };
    return { kind: "failed", error: failureWords(e, "Your signature did not load. Try again.") };
  }
  const person = await api.getMyProfile().then((me) => me?.person ?? null, () => null);
  return { kind: "ready", row, person };
}

// ── The saves ───────────────────────────────────────────────────────────────

export function layoutBody(
  accountId: string, layout: SignatureLayout, fields: SignatureFields, reply: ReplyMode,
): SignatureSettingsBody {
  return {
    account_id: accountId, mode: "template", layout, fields: cleanFields(fields), reply_mode: reply,
  };
}

/** The reply choice of a free signature: it has no short form, so `short`
 *  gives the full one. */
export const customReply = (reply: ReplyMode): "full" | "none" => (reply === "none" ? "none" : "full");

/** The body that puts the free HTML in use, or null when the row says it
 *  already. It keeps the layout and the fields, so "Try a layout" finds them. */
export function customBody(
  row: SignatureSettings, now: { layout: SignatureLayout | null; fields: SignatureFields; reply: ReplyMode },
): SignatureSettingsBody | null {
  const same = customReply(now.reply) === customReply(row.reply_mode);
  if (row.mode !== "template" && same) return null;
  return {
    account_id: row.account_id, mode: "custom", layout: now.layout,
    fields: cleanFields(now.fields),
    reply_mode: same ? row.reply_mode : customReply(now.reply),
  };
}

const ASK_OWNER = "Only a person who manages this mailbox can change it. Ask the owner of the mailbox.";
const NOT_YOURS = `Your signature was not saved. ${ASK_OWNER}`;
const isNotYours = (e: unknown): boolean => (e as { status?: number } | null)?.status === 404;

/** The words of a refused save. The server's sentence names the next step. A
 *  404 is a mailbox that the member may only send from (`shared_mailbox.md`). */
export function saveError(e: unknown): string {
  if (isNotYours(e)) return NOT_YOURS;
  return failureWords(e, "Your signature was not saved. Try again.");
}

/** The words of a refused "Fix it". */
export function fixError(e: unknown): string {
  if (isNotYours(e)) return `Your signature was not changed. ${ASK_OWNER}`;
  return failureWords(e, "Your signature was not changed. Try again.");
}

export type HtmlSave =
  | { ok: true; html: SignatureSave & { ok: true }; row: SignatureSettings | null }
  /** `html` is set when the first save went in and the second did not. */
  | { ok: false; error: string; html: (SignatureSave & { ok: true }) | null };

/** "Edit as HTML": the HTML goes in first. Only then does `custom` go in. So a
 *  refused HTML leaves the layout in use, and no mail goes out with an old text.
 *  `stored` is the mode in use before the save, for the words of a failure. */
export async function saveAsHtml(
  html: string, body: SignatureSettingsBody | null, stored: SignatureSettings["mode"],
  api: {
    saveHtml(html: string): Promise<SignatureSave>;
    saveSignatureSettings(body: SignatureSettingsBody): Promise<SignatureSettings>;
  },
): Promise<HtmlSave> {
  const first = await api.saveHtml(html);
  if (!first.ok) return { ok: false, error: isNotYours(first) ? NOT_YOURS : first.error, html: null };
  if (!body) return { ok: true, html: first, row: null };
  try {
    return { ok: true, html: first, row: await api.saveSignatureSettings(body) };
  } catch (e) {
    // A mailbox in `custom` uses the new text already. Only the reply choice failed.
    const left = stored === "template" ? "but your mail does not use it yet"
      : "but your choice for replies is not";
    const next = isNotYours(e) ? ASK_OWNER : failureWords(e, "Try again.");
    return { ok: false, html: first, error: `Your text is saved, ${left}. ${next}` };
  }
}

// ── What the window and the settings card show ─────────────────────────────

/** The text of the settings card. A layout signature is not in `signature`, so
 *  the card reads the text that the server gives for new mail. With one pasted
 *  signature, or with the flag off, it is `signature`, as before SG-3b. */
export function cardSignature(s: AssistantSettings): string {
  const text = (s.signature_text ?? "").trim();
  const layout = !!text && (!storedHtml(s) || (s.signature_texts_held?.length ?? 0) > 1);
  return layout ? text : s.signature;
}

/** The settings of now with the signature of a later read. The read can end
 *  after another save, so it changes the signature only, and only of the same
 *  mailbox. */
export function withSignatureOf(now: AssistantSettings, read: AssistantSettings): AssistantSettings {
  if (now.account_id !== read.account_id) return now;
  return {
    ...now,
    signature: read.signature,
    signature_text: read.signature_text,
    signature_text_reply: read.signature_text_reply,
    signature_text_forward: read.signature_text_forward,
    signature_texts_held: read.signature_texts_held,
    signature_texts_earlier: read.signature_texts_earlier,
  };
}

/** The colour that the server gave the name, so the picker starts on it. No
 *  colour of a signature is written in the client. */
export function shownAccent(html: string): string | null {
  return /color:(#[0-9a-f]{6});font-weight:bold/i.exec(html)?.[1] ?? null;
}

export type PreviewLook = "light" | "dark" | "phone";

// The gallery draws a grey box in the place of a logo or a photo that the member
// did not add yet. Without it, three of the five layouts look the same. The
// address has the shape that the renderer asks for, and no request goes to it.
const SAMPLE_PATH = `/email/signature-image/00000000-0000-0000-0000-000000000000/${"0".repeat(43)}.png`;
const SAMPLE = `https://sample.invalid${SAMPLE_PATH}`;
const CLEAR_PIXEL = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";

/** The fields of one card of the gallery, with the box for a missing picture. */
export function galleryFields(layout: SignatureLayout, fields: SignatureFields): SignatureFields {
  const out = { ...fields };
  if (shows(layout, "logo") && !out.logo) {
    out.logo = { url: SAMPLE, width: 240, height: layout === "stacked" ? 60 : 120 };
  }
  if (shows(layout, "photo") && !out.photo) out.photo = { url: SAMPLE, width: 80, height: 80 };
  return out;
}

/** The document of a preview frame. It has no script and it loads https pictures
 *  only. `data:` is for the grey box of the gallery. Its ground is the browser's
 *  own page colour. A dark mail app turns the text and leaves the pictures, and
 *  the filter does the same. */
export function previewDocument(html: string, look: PreviewLook): string {
  const turn = "filter:invert(1) hue-rotate(180deg)";
  const dark = look === "dark" ? `html{${turn}}img{${turn}}` : "";
  return (
    '<!doctype html><html lang="en"><head><meta charset="utf-8">' +
    "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; img-src https: data:; style-src 'unsafe-inline'\">" +
    `<style>img[src^="data:"]{background:GrayText;opacity:.3}</style>` +
    "<style>:root{color-scheme:light}html{background:Canvas}body{margin:0;padding:16px;overflow-wrap:anywhere}" +
    `${dark}</style></head><body>${html.replaceAll(SAMPLE, CLEAR_PIXEL)}</body></html>`
  );
}
