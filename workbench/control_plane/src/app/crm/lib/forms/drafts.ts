// ── The draft of a live form (CRM-M10 WF-3c, task 6092) ─────────────────────
//
// A CRM admin changes a live or a paused form in safety. The changes wait in `pending` of the form, and no
// visitor sees them. Update makes them live (`routes/crm/form_versions.py`). The editor shows the form with its
// draft over it, and these rules say what the draft holds and what it changes, in plain words.

import { closesDay, modelOf, targetSentence, toInput, TYPE_LABELS, type FormModel } from "./editorState";
import { nameOf, partsOf } from "./landing";
import { plain, pageOf } from "./publishWords";
import { moveWords } from "./routing";
import type { Form, FormField, FormIn, FormsLists } from "./types";

/** With the flag on, a save of this form waits for Update. */
export const keepsDraft = (form: Pick<Form, "status"> | null, drafts: boolean): boolean =>
  drafts && (form?.status === "live" || form?.status === "paused");

/** The form as the editor shows it: the draft over the live values. A form with no draft, or with the flag off, is itself. */
export function shownForm<T extends Form>(form: T, drafts = true): T {
  return drafts && form.pending && (form.status === "live" || form.status === "paused") ? { ...form, ...form.pending } : form;
}

/** The same JSON, whatever the order of the keys. The database orders the keys of a draft in its own way. */
export function sameValue(a: unknown, b: unknown): boolean {
  const flat = (v: unknown): unknown => {
    if (v === undefined || v === null || v === "") return null;
    if (Array.isArray(v)) return v.map(flat);
    if (typeof v !== "object") return v;
    return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, flat(x)] as const).filter(([, x]) => x !== null).sort(([x], [y]) => (x < y ? -1 : 1)));
  };
  return JSON.stringify(flat(a)) === JSON.stringify(flat(b));
}

/**
 * The whole draft that a save sends, because the PUT replaces the draft: each key that waits already, and each
 * key that the member changed. A key that the member did not touch is never sent, so a save takes back nothing.
 */
export function draftBody(saved: Form, baseline: FormModel, model: FormModel): Partial<FormIn> {
  const out: Record<string, unknown> = { ...(saved.pending ?? {}) };
  const was = toInput(baseline) as Record<string, unknown>;
  const now = toInput(model) as Record<string, unknown>;
  for (const key of Object.keys(now)) if (JSON.stringify(was[key]) !== JSON.stringify(now[key])) out[key] = now[key];
  return out as Partial<FormIn>;
}

/** The draft with no value for `keys`, so the live values of them stay. */
export function withoutKeys(pending: Partial<FormIn> | null | undefined, keys: readonly string[]): Partial<FormIn> {
  return Object.fromEntries(Object.entries(pending ?? {}).filter(([k]) => !keys.includes(k))) as Partial<FormIn>;
}

// ── What changes, in plain words ────────────────────────────────────────────

/** One part of a form that changes: its name, the keys of it, and a line for each change. */
export type Change = { label: string; keys: string[]; lines: string[] };

const PLACE = ["target", "lead_pipeline_id", "deal_pipeline_id", "deal_stage_id", "routing"];
const LABELS: Record<string, string> = {
  name: "Form name", design: "Words and look", landing: "Page", fields: "Questions",
  ...Object.fromEntries(PLACE.map((k) => [k, "Where answers go"])),
  owner_rule: "Owner of new answers", thank_you: "After the visitor sends it", confirmation_mail: "Thank-you mail",
  show_marketing_box: "Marketing opt-in box", daily_cap: "Daily cap", privacy_contact: "Privacy contact", closes_at: "Last day",
  allowed_origins: "Websites that may show the form", source_tags: "Source tags", campaign_id: "Campaign",
};
/** The order on the screen. */
const ORDER = ["name", "design", "landing", "fields", "target", "owner_rule", "thank_you", "confirmation_mail", "show_marketing_box", "daily_cap", "privacy_contact", "closes_at", "allowed_origins", "source_tags", "campaign_id"];

/** The names of the parts that `keys` of a form belong to, once each. A key of a later server shows as its own words. */
export function partsOfKeys(keys: readonly string[]): string[] {
  return [...new Set(keys.map((k) => LABELS[k] ?? plain(k.replace(/_/g, " "))))];
}

const CUT = 90;
/** Text of a member, quoted. A long one is cut. */
const q = (v: unknown): string => {
  const text = plain(String(v ?? ""));
  return `“${text.length > CUT ? `${[...text].slice(0, CUT).join("")}…` : text}”`;
};
/** "“old” becomes “new”", or what came or went. */
function turns(a: unknown, b: unknown): string {
  const [from, to] = [plain(String(a ?? "")), plain(String(b ?? ""))];
  if (!from) return `${q(to)} is new.`;
  return to ? `${q(from)} becomes ${q(to)}.` : `${q(from)} goes away.`;
}

const WORDS: Record<string, string> = { headline: "Headline", intro: "Line under it", button: "Button" };
const LOOKS: Record<string, string> = { look: "look", columns: "columns", corners: "corners", color: "colour", background: "background", logo: "logo", layout: "layout", picture: "picture", picture_alt: "words of the picture" };

function designLines(a: FormModel, b: FormModel): string[] {
  const was = (a.design ?? {}) as Record<string, unknown>;
  const now = (b.design ?? {}) as Record<string, unknown>;
  const out = Object.keys(WORDS).filter((k) => !sameValue(was[k], now[k])).map((k) => `${WORDS[k]}: ${turns(was[k], now[k])}`);
  const look = Object.keys(LOOKS).filter((k) => !sameValue(was[k], now[k])).map((k) => LOOKS[k]);
  const named = look.length > 1 ? `${look.slice(0, -1).join(", ")} and ${look[look.length - 1]}` : look[0];
  return look.length ? [...out, `The ${named} of the page ${look.length > 1 ? "change" : "changes"}.`] : out;
}

function fieldLines(a: readonly FormField[], b: readonly FormField[]): string[] {
  const out: string[] = [];
  for (const f of b) if (!a.some((x) => x.key === f.key)) out.push(`Adds ${q(f.label)}.`);
  for (const f of a) if (!b.some((x) => x.key === f.key)) out.push(`Takes out ${q(f.label)}.`);
  for (const f of b) {
    const was = a.find((x) => x.key === f.key);
    if (!was || sameValue(was, f)) continue;
    const what: string[] = [];
    if (was.label !== f.label) what.push(`the question becomes ${q(f.label)}`);
    if (was.type !== f.type) what.push(`the type becomes ${TYPE_LABELS[f.type] ?? f.type}`);
    if (was.required !== f.required) what.push(f.required ? "an answer is needed" : "an answer is not needed");
    if (!sameValue(was.options, f.options)) what.push(`the choices are ${(f.options ?? []).map(q).join(", ") || "none"}`);
    if (!sameValue(was.placeholder, f.placeholder)) what.push("the example text changes");
    if (!sameValue(was.show_if, f.show_if)) what.push(f.show_if ? `it shows only for the answer ${q(f.show_if.is)}` : "it always shows");
    if (!sameValue(was.maps_to, f.maps_to)) what.push("the answer saves to another CRM field");
    out.push(`${q(was.label)}: ${what.join(", ") || "its settings change"}.`);
  }
  const kept = (l: readonly FormField[], other: readonly FormField[]) => l.filter((f) => other.some((x) => x.key === f.key)).map((f) => f.key).join();
  if (kept(a, b) !== kept(b, a)) out.push("The order changes.");
  return out;
}

/** The most changed words of a page that the list shows. */
const WORDS_MAX = 8;

/** Each text of a part, by its place in the part. The id of a picture is no text. */
function textsOf(v: unknown, at = ""): [string, string][] {
  if (typeof v === "string") return at === ".kind" || at === ".id" ? [] : [[at, v]];
  if (!v || typeof v !== "object") return [];
  return Object.entries(v).flatMap(([k, x]) => textsOf(x, `${at}.${k}`));
}

/** The words of each part that both pages hold, old and new. The second part of a kind meets the second one. */
function pageWords(a: FormModel, b: FormModel): string[] {
  const named = (m: FormModel) => {
    const seen: Record<string, number> = {};
    return new Map(partsOf(m.landing).map((p) => [`${p.kind}${(seen[p.kind] = (seen[p.kind] ?? 0) + 1)}`, p]));
  };
  const [was, now] = [named(a), named(b)];
  return [...now].flatMap(([key, part]) => {
    const old = was.get(key);
    if (!old) return [];
    const [x, y] = [new Map(textsOf(old)), new Map(textsOf(part))];
    const at = [...new Set([...y.keys(), ...x.keys()])].filter((k) => (x.get(k) ?? "") !== (y.get(k) ?? ""));
    const picture = old.id !== part.id ? [`${nameOf(part)}: the picture changes.`] : [];
    return [...picture, ...at.map((k) => `${nameOf(part)}: ${turns(x.get(k), y.get(k))}`)];
  });
}

function landingLines(a: FormModel, b: FormModel): string[] {
  if (!b.landing) return ["The page becomes a plain form."];
  const names = (m: FormModel) => partsOf(m.landing).map(nameOf);
  const [was, now] = [names(a), names(b)];
  if (!a.landing) return [`The form becomes a landing page: ${now.join(", ")}.`];
  const out = sameValue(was, now) ? [] : [`The parts of the page become: ${now.join(", ")}.`];
  const words = pageWords(a, b);
  out.push(...words.slice(0, WORDS_MAX));
  if (words.length > WORDS_MAX) out.push(`${words.length - WORDS_MAX} more changes of the words.`);
  return out.length ? out : ["The words of the page change."];
}

const list = (all: readonly string[] | undefined, none: string) => (all?.length ? all.map(plain).join(", ") : none);

function linesOf(key: string, a: FormModel, b: FormModel, lists: FormsLists): string[] {
  switch (key) {
    case "name":
    case "privacy_contact":
      return [turns(a[key], b[key])];
    case "design":
      return designLines(a, b);
    case "fields":
      return fieldLines(a.fields, b.fields);
    case "landing":
      return landingLines(a, b);
    case "target": {
      if (a.target === b.target && b.target !== "deal" && !a.routing && !b.routing) {
        const pipe = lists.leadPipelines?.find((p) => p.id === b.lead_pipeline_id)?.name;
        return [pipe ? `New leads go to the pipeline ${q(pipe)}.` : "New leads go to the first pipeline."];
      }
      // `moveWords` says where each answer goes, and how many stay. The count of the answers is not a change.
      const place = b.routing ? moveWords(b, lists, 0).split("\n").slice(0, -2) : [targetSentence(b, lists)];
      const owners = (b.routing?.rules ?? []).flatMap((r) => (r.owner_rule ? [`The answer ${q(r.choice)} goes to ${r.owner_rule.email}.`] : []));
      return [...place, ...owners].map(plain);
    }
    case "owner_rule": {
      const r = b.owner_rule;
      const name = (e: string) => lists.owners.find((o) => o.email === e)?.name || e;
      return [r.kind === "member" ? `New answers go to ${plain(name(r.email))}.` : `New answers go in turn to ${r.emails.map(name).map(plain).join(", ")}.`];
    }
    case "thank_you": {
      const t = b.thank_you;
      if (t.kind === "message") return [`Visitors read ${q(t.text)}.`];
      const page = pageOf(t.url);
      return [`Visitors go to ${page.host}: ${page.address}`];
    }
    case "confirmation_mail":
      return [!b.confirmation_mail ? "The mail goes away." : a.confirmation_mail?.enabled !== b.confirmation_mail.enabled ? `The mail is ${b.confirmation_mail.enabled ? "on" : "off"}.` : "The text or the mailbox of the mail changes."];
    case "show_marketing_box":
      return [b.show_marketing_box ? "The box shows." : "The box does not show."];
    case "daily_cap":
      return [`${a.daily_cap} becomes ${b.daily_cap} answers in one day.`];
    case "closes_at":
      return [b.closes_at ? `The form takes no answers after ${closesDay(b.closes_at)}.` : "The form has no last day."];
    case "allowed_origins":
      return [`${list(b.allowed_origins, "Any website")}.`];
    case "source_tags":
      return [`${list(b.source_tags, "No tag")}.`];
    default:
      return ["Changes."];
  }
}

/** Each part of the form that differs between `from` and `to`, in the order of the editor. */
export function whatChanges(from: FormModel, to: FormModel, lists: FormsLists): Change[] {
  const a = toInput(from) as Record<string, unknown>;
  const b = toInput(to) as Record<string, unknown>;
  const differ = (k: string) => !sameValue(a[k], b[k]);
  return ORDER.map((key) => {
    const keys = key === "target" ? PLACE.filter(differ) : differ(key) ? [key] : [];
    return { label: LABELS[key], keys, lines: keys.length ? linesOf(key, from, to, lists) : [] };
  }).filter((c) => c.keys.length > 0);
}

/** What Update changes on the live page. */
export const draftChanges = (form: Form, lists: FormsLists): Change[] => whatChanges(modelOf(form), modelOf(shownForm(form)), lists);

/** A part that changed on the live form too. `live` says the value of now, where the line of the change does not. */
export type Clash = Change & { live?: string[] };
/** The parts whose line names the new value alone. */
const NEW_ONLY = [...PLACE, "owner_rule", "thank_you", "show_marketing_box", "closes_at", "allowed_origins", "source_tags"];

/** The parts of the draft that `keys` name, for the choice after a 409 `live_changed`. */
export function clashesOf(form: Form, keys: readonly string[], lists: FormsLists): Clash[] {
  const back = whatChanges(modelOf(shownForm(form)), modelOf(form), lists);
  return draftChanges(form, lists)
    .filter((c) => c.keys.some((k) => keys.includes(k)))
    .map((c) => (c.keys.some((k) => NEW_ONLY.includes(k)) ? { ...c, live: back.find((x) => x.label === c.label)?.lines } : c));
}

export const MAIL_CLEARS =
  "The thank-you mail changes, so its approval ends. The form sends no mail until the owner of the mailbox approves it again.";

/** What a person must know before an Update, past the list of the changes. */
export function updateNotes(form: Form, lists: FormsLists): string[] {
  const out: string[] = [];
  const moved = draftChanges(form, lists).some((c) => c.keys.some((k) => PLACE.includes(k)));
  const n = form.submissions_total;
  if (moved && n > 0) out.push(n === 1 ? "The 1 answer you have stays where it is." : `The ${n} answers you have stay where they are.`);
  if (form.pending && "confirmation_mail" in form.pending && form.confirmation_mail_approval?.approved) out.push(MAIL_CLEARS);
  return out;
}

export const updateTitle = (form: Form): string => (form.status === "paused" ? "Update this form?" : "Update the live form?");
export const updateBody = (form: Form): string =>
  form.status === "paused" ? "The form is paused. Visitors see these changes when you resume it." : "Visitors see these changes at once:";

/** The name of a member, else the address. */
export const whoIs = (email: string | null | undefined, lists: FormsLists): string => {
  const at = (email ?? "").trim().toLowerCase();
  return plain(lists.owners.find((o) => o.email.toLowerCase() === at)?.name || email || "");
};

/** "11 Dec 2026, 14:05", in the time of the reader. A day that a reader in each country reads the same way. */
export function whenWords(iso: string | null | undefined, zone?: string): string {
  const d = new Date(iso ?? "");
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: zone });
}

/** "Saved by Asha Rao, 11 Dec 2026, 14:05." */
export function savedWords(form: Pick<Form, "pending_by" | "pending_at">, lists: FormsLists, zone?: string): string {
  const [who, when] = [whoIs(form.pending_by, lists), whenWords(form.pending_at, zone)];
  return who && when ? `Saved by ${who}, ${when}.` : "";
}

/** One old version of a form, from `GET /crm/forms/{id}/versions`. */
export type FormVersion = { number: number; by: string | null; at: string; live: boolean; changed: string[] | null };
export type FormVersionFull = FormVersion & { content: Partial<FormIn>; missing_pictures: string[] };

/** The form as the version held it. A key that the version does not know stays as it is live. */
export const versionModel = (form: Form, content: Partial<FormIn>): FormModel => modelOf({ ...form, ...content });

/** The line of a version in History. */
export function versionWords(v: FormVersion, lists: FormsLists): string {
  const who = v.by ? `Updated by ${whoIs(v.by, lists)}` : "What was live before the next update";
  return v.changed?.length ? `${who}. Changed: ${partsOfKeys(v.changed).join(", ")}.` : `${who}.`;
}

/** True for a row of the Change history that is an Update: the server writes it and its version at one moment. */
export function isVersion(row: { action: string; at: string }, versions: readonly Pick<FormVersion, "at">[]): boolean {
  return row.action === "change" && versions.some((v) => Date.parse(v.at) === Date.parse(row.at));
}

/** What the draft holds after a "Go back", and what did not come back. */
export function restoredWords(form: Form, gone: readonly string[], left: readonly string[]): string[] {
  if (!form.pending) return ["That version is the same as the live form, so there is nothing to update.", ...leftWords(left)];
  const out = ["The old version is here, and visitors do not see it yet. Look at it, then press Update."];
  if (gone.length) out.push(gone.length === 1 ? "1 picture of it is gone. Choose that picture again before you update." : `${gone.length} pictures of it are gone. Choose them again before you update.`);
  return [...out, ...leftWords(left)];
}
const leftWords = (left: readonly string[]): string[] => [
  ...(left.includes("closes_at") ? ["Its last day is past, so the last day did not come back."] : []),
  ...(left.includes("landing") ? ["Landing pages are off for your company, so its page did not come back."] : []),
];

