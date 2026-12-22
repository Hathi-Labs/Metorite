/**
 * A panel view: a `generative_ui` spec with `surface: "panel"` (task 6442).
 *
 * The chat opens a panel view in the side panel (`sidePanelStore.openGenUI`).
 * Two places open one: the live stream, when the element arrives
 * (`AgentChat`), and the chip in the transcript (`MessageBubble`). Both name
 * the tab with {@link genUiPanelId}, so one element is one tab, never two.
 * Both name the view with {@link genUiPanelTitle}, so the chip and the tab say
 * the same words.
 *
 * {@link GenUiPanelHostContext} says whether a side panel draws here. The
 * phone sheet has none, so there the transcript draws the view inline and
 * never a chip that opens nothing.
 */
import { createContext, useContext } from "react";
import { genUiTitle } from "@/lib/chatPlacement";
import { plainTitle } from "@/lib/fencedText";

/** The chip and the tab say this when the spec names nothing. */
export const PANEL_VIEW_FALLBACK = "Interactive view";

/** A title longer than this is cut, so the chip stays one line. */
const TITLE_MAX = 60;

/** True for a spec that asks for the side panel. */
export function isPanelView(spec: unknown): boolean {
  return Boolean(spec && typeof spec === "object"
    && (spec as Record<string, unknown>).surface === "panel");
}

/** A short, stable hash of a string (FNV-1a, 32 bits), in base 36. */
function hash(text: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return (h >>> 0).toString(36);
}

/**
 * The tab id of a panel view. A blocking view keeps its `request_id`. Any
 * other view is named by its content, so the stream and the transcript give
 * the same id for the same element, and two different views two ids.
 */
export function genUiPanelId(spec: unknown): string {
  const rec = (spec && typeof spec === "object" ? spec : {}) as Record<string, unknown>;
  if (typeof rec.request_id === "string" && rec.request_id) return rec.request_id;
  let text: string;
  try {
    text = stableJson(spec);
  } catch {
    text = String(spec);
  }
  return `v-${hash(text)}`;
}

/**
 * JSON with the keys of each object in sorted order. The server keeps the
 * events in a `jsonb` column, and `jsonb` orders keys its own way, so a
 * reloaded spec must hash the same as the live one.
 */
function stableJson(value: unknown): string {
  return JSON.stringify(value, (_key, v: unknown) => {
    if (!v || typeof v !== "object" || Array.isArray(v)) return v;
    const rec = v as Record<string, unknown>;
    return Object.fromEntries(Object.keys(rec).sort().map((k) => [k, rec[k]]));
  }) ?? "";
}

/** The first heading in a code string: `<h1>`–`<h3>`, or a Markdown `#`. */
function headingIn(code: string): string {
  const tag = /<h[1-3][^>]*>([\s\S]*?)<\/h[1-3]>/i.exec(code);
  if (tag) {
    // Drop inner tags and JSX expressions, and keep the words.
    const words = tag[1].replace(/<[^>]*>/g, " ").replace(/\{[^}]*\}/g, " ")
      .replace(/&amp;/g, "&").replace(/&nbsp;/g, " ").replace(/\s+/g, " ").trim();
    if (words) return words;
  }
  const md = /^\s{0,3}#{1,3}\s+(.+)$/m.exec(code);
  return md ? md[1].trim() : "";
}

/** The first title or heading in a tree, depth first, at most 6 levels down. */
function titleInTree(node: unknown, depth: number): string {
  if (!node || typeof node !== "object" || depth > 6) return "";
  if (Array.isArray(node)) {
    for (const child of node) {
      const t = titleInTree(child, depth + 1);
      if (t) return t;
    }
    return "";
  }
  const n = node as Record<string, unknown>;
  const props = (n.props && typeof n.props === "object" ? n.props : {}) as Record<string, unknown>;
  const data = (props.data && typeof props.data === "object" ? props.data : {}) as Record<string, unknown>;
  for (const v of [props.title, data.title, props.heading]) {
    if (typeof v === "string" && v.trim()) return v.trim();
  }
  if ((n.type === "html" || n.type === "react") && typeof props.code === "string") {
    const h = headingIn(props.code);
    if (h) return h;
  }
  for (const key of ["root", "view", "children"]) {
    const t = titleInTree(n[key], depth + 1);
    if (t) return t;
  }
  return "";
}

/**
 * The name of a panel view: its `title`, else a title or heading inside it,
 * else {@link PANEL_VIEW_FALLBACK}. Plain words, at most {@link TITLE_MAX}
 * characters.
 */
export function genUiPanelTitle(spec: unknown): string {
  const raw = genUiTitle(spec) || titleInTree(spec, 0);
  const words = plainTitle(raw).replace(/\s+/g, " ").trim();
  if (!words) return PANEL_VIEW_FALLBACK;
  return words.length > TITLE_MAX ? `${words.slice(0, TITLE_MAX - 1).trimEnd()}…` : words;
}

/**
 * Whether a side panel draws beside this chat. True by default: `/chat` and
 * Projects mount `SidePanelEditor`, and the desktop dock does too. The phone
 * sheet says false.
 */
export const GenUiPanelHostContext = createContext<boolean>(true);

export function useGenUiPanelHost(): boolean {
  return useContext(GenUiPanelHostContext);
}
