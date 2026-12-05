/**
 * The file forms of the one Studio IDE (ONE-4, `ai_studio.md` §6.3). Dark behind `NEXT_PUBLIC_STUDIO_ONE_IDE`.
 *
 * Interaction: the member clicks an object, a view or a page in the Files pane. It opens as a tab with
 * a switch, Visual or Code. Visual is the form of the old Data, Views or Pages tab. Code is the JSON of
 * that one part of the draft. An edit on either side changes the one working copy of the draft
 * (`draftEditor.ts`), and the one save sends it (`draftSave.ts`). A TSX file has no form, so it opens
 * in code only, in the Files editor.
 *
 * Why the part, and not the file text of the server: the folder text of ONE-3 comes only from the
 * server split (`studio_folder.py`), and the IDE holds no copy of it. So the code view shows the part
 * of the draft manifest that the form edits, and a code edit puts the part back with `replaceItem`.
 * Both sides then give the same draft, and the same save body. `fileForms.test.ts` is the fence.
 *
 * Pure. The page and `FileFormTab.tsx` are the callers.
 */
import { ITEM_KEYS, replaceItem, type ItemList } from "./draftEdit";

/** The kinds of part that open as a form. */
export type FormKind = "object" | "view" | "page";

/** One part of the draft that opens as a form: its kind and its name (the object name, the view or page id). */
export interface FormPart {
  kind: FormKind;
  name: string;
}

/** The two sides of the switch on a form tab. */
export type FormSide = "visual" | "code";

const LIST: Record<FormKind, ItemList> = { object: "objects", view: "views", page: "pages" };
const KINDS: readonly FormKind[] = ["object", "view", "page"];

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const str = (v: unknown): string => (typeof v === "string" ? v : "");

/** The key of a part, such as `object:stations`. A tab id adds a prefix to it. */
export const partKey = (p: FormPart): string => `${p.kind}:${p.name}`;

/** The part of a key, or null for a key that names no part. */
export function partOfKey(key: string): FormPart | null {
  const at = key.indexOf(":");
  if (at < 0) return null;
  const kind = key.slice(0, at) as FormKind;
  const name = key.slice(at + 1);
  return KINDS.includes(kind) && name ? { kind, name } : null;
}

/** The item of the draft that the part names, or null when the draft does not hold it. */
export function partItem(manifest: unknown, p: FormPart): Obj | null {
  if (!isObj(manifest)) return null;
  const list = LIST[p.kind];
  const items = Array.isArray(manifest[list]) ? (manifest[list] as unknown[]) : [];
  const found = items.find((x) => isObj(x) && str(x[ITEM_KEYS[list]]) === p.name);
  return isObj(found) ? found : null;
}

/** The keys of every part that the draft holds, for the tabs that must close when a part goes. */
export function partKeys(manifest: unknown): string[] {
  if (!isObj(manifest)) return [];
  const out: string[] = [];
  for (const kind of KINDS) {
    const list = LIST[kind];
    for (const x of Array.isArray(manifest[list]) ? (manifest[list] as unknown[]) : []) {
      const name = isObj(x) ? str(x[ITEM_KEYS[list]]) : "";
      if (name) out.push(partKey({ kind, name }));
    }
  }
  return out;
}

/** The text of the code side: the part as JSON, two spaces deep. Null when the draft does not hold the part. */
export function partText(manifest: unknown, p: FormPart): string | null {
  const item = partItem(manifest, p);
  return item === null ? null : JSON.stringify(item, null, 2);
}

/** What a typed text of the code side does. */
export type PartCode =
  /** The text parses: the new draft, as the text that the one Code action of the editor takes. */
  | { kind: "draft"; manifest: unknown; text: string }
  /** The text does not parse. The editor holds it as a fault with its line, and a save is refused. */
  | { kind: "broken"; text: string }
  /** The text parses, but the draft cannot take it. Nothing changes, and the sentence says why. */
  | { kind: "refused"; message: string };

const NAME_WORD: Record<FormKind, string> = { object: "name", view: "id", page: "id" };

/**
 * Read a typed text of the code side. A text that parses goes into the draft with `replaceItem`. A
 * text that does not parse goes to the editor as is, so the editor refuses the save with the line of
 * the member's own text. A text that is not one JSON object, or that changes the name, is refused.
 */
export function partCode(manifest: unknown, p: FormPart, text: string): PartCode {
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    return { kind: "broken", text };
  }
  const key = ITEM_KEYS[LIST[p.kind]];
  if (!isObj(value)) return { kind: "refused", message: `The ${p.kind} is one JSON object, in curly braces. Nothing changed.` };
  if (str(value[key]) !== p.name) {
    return {
      kind: "refused",
      message: `The ${NAME_WORD[p.kind]} stays "${p.name}", because other parts use it. Put it back to apply your edit. Nothing changed.`,
    };
  }
  if (partItem(manifest, p) === null) return { kind: "refused", message: `The draft no longer holds the ${p.kind} "${p.name}". Nothing changed.` };
  const next = replaceItem(manifest, LIST[p.kind], p.name, value);
  return { kind: "draft", manifest: next, text: JSON.stringify(next, null, 2) };
}
