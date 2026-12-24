/**
 * A remark plugin that turns the names in a chat answer into pill nodes.
 *
 * Spec: `project-docs/specs/projects_ai_chat.md` §15 (WS-27bm S9). Owner
 * request, 2026-09-24: bold names in guillemets and blue mailto links read as
 * raw text, "rather than … pills".
 *
 * The Projects assistant keeps the «guillemets» its tools print around a name
 * (`instructions.md`, Rules). This plugin finds them in the Markdown tree:
 *
 * - `«X»` in a text node becomes a pill node. Code and inline code are never
 *   touched, because they are not text nodes.
 * - `**«X»**` loses the bold, so the name is a pill and not bold plus a pill.
 * - `#5 «X»` becomes ONE task pill that carries the number.
 * - A bare email, and remark-gfm's `mailto:` autolink for it, becomes a
 *   person pill. That is the fallback for a model that drops the marks.
 * - A pill never shows the guillemets. A stray mark left in the text is
 *   dropped too.
 * - With `{ taskRefs: true }`, a bare `#171` becomes a `taskRef` node
 *   (owner report, 2026-10-13). `taskRefs.ts` holds the rules of what counts
 *   as one. `ChatTaskRef.tsx` draws it as the same task pill, or as the plain
 *   text when no visible task has that number.
 * - With `{ taskRefs: true, wordForm }`, the `171` of `task 171` is a node
 *   too (task 1595, `taskRefs.ts` rule 8), and so are the forms of rule 9 for
 *   a task the reply used. `task 171 «Title»` is ONE node that carries the
 *   title. A «name» that is a person, a status, a tag or a project is no
 *   title, and keeps its own pill. `TaskWordRef` draws the node. Only the
 *   chat reply sets `wordForm`, and only a mode with names reads it. A `#171`
 *   is read as it is without the option.
 * - With `{ names: false, taskRefs: true }`, ONLY the bare `#171`s change
 *   (WS-57 TR-5). The task card's description and comments use it: a «mark»
 *   and an email there are the member's own words, and stay as written.
 *
 * The node is `span[data-entity-pill]` in the HTML tree, so `MarkdownBody`
 * draws it through its `span` component, and nothing here knows React.
 * `entityIndex.ts` decides what the pill resolves to.
 *
 * Pure and framework-free, so the node-env vitest can hold it.
 *
 * The fence pattern is `FENCE_SOURCE` in `fencedText.ts`, the one parser of
 * the marks. A surface that is not Markdown draws them with `FencedText`.
 * With `{ emails: false }` the plugin marks only the fenced names: that is the
 * mode of an answer that draws no pills (`MarkdownBody` `fences`).
 */

import { nameKey, resolveEntity, type EntityIndex } from "@/lib/entityIndex";
import { FENCE_SOURCE, QUOTE_SOURCE } from "@/lib/fencedText";
import {
  findTaskRefs,
  findUsedWordRefs,
  splitTaskRefs,
  type TaskRefMatch,
} from "@/lib/taskRefs";

/** The smallest shape of an mdast node this plugin reads and writes. */
export interface MdNode {
  type: string;
  value?: string;
  url?: string;
  children?: MdNode[];
  position?: { start?: { offset?: number }; end?: { offset?: number } };
  data?: {
    hName?: string;
    hProperties?: Record<string, string>;
    hChildren?: { type: "text"; value: string }[];
  };
}

/** The HTML attribute a pill carries, and the attributes it reads. */
export const PILL_ATTR = "data-entity-pill";
export const PILL_TEXT_ATTR = "data-entity-text";
export const PILL_NUMBER_ATTR = "data-entity-number";
/** The attribute of a bare task reference (`#171`). It carries the `#n`. */
export const TASK_REF_ATTR = "data-task-ref";
/** The words right after a bare reference, so the pill can see that the
 *  answer already wrote the title there (review round 1). */
export const TASK_REF_AFTER_ATTR = "data-task-ref-after";
/** The word form `task 171` (task 1595): its digits, and the «title» written
 *  right after them, when there is one. */
export const TASK_WORD_ATTR = "data-task-word";
export const TASK_WORD_TITLE_ATTR = "data-task-word-title";
/** Set when a colon stood between the digits and the «title». */
export const TASK_WORD_COLON_ATTR = "data-task-word-colon";

/** What the plugin reads to find the word form. */
export interface WordFormOptions {
  /** The tasks the reply used, and the names its tools printed. */
  used: EntityIndex;
  /** The index the answer's «name» pills resolve against, when it has one. */
  names?: EntityIndex;
}

const EMAIL_SOURCE = String.raw`[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}`;

/**
 * One scan finds a fenced name (with an optional `#n ` before it) or a bare
 * email. The fenced arm comes first, so an email inside «» is one pill.
 */
const PILL = new RegExp(
  String.raw`(${QUOTE_SOURCE})|${FENCE_SOURCE}|(?<![\w.@+-])(${EMAIL_SOURCE})(?![\w@-])`,
  "g",
);

/** The fenced names only: the mode with no email pills. */
const FENCE_ONLY = new RegExp(`(${QUOTE_SOURCE})|${FENCE_SOURCE}`, "g");

/** A whole run that is one fenced name, for the bold unwrap. */
const ONE_PILL = /^\s*(?:#\d+\s+)?«[^«»\n]{1,200}»\s*$/;

/** Nodes whose inside the plugin leaves alone. */
const SKIP = new Set(["code", "inlineCode", "html", "definition", "linkReference", "image"]);

function pillNode(text: string, number?: string): MdNode {
  const props: Record<string, string> = { [PILL_ATTR]: "1", [PILL_TEXT_ATTR]: text };
  if (number) props[PILL_NUMBER_ATTR] = number;
  return {
    type: "entityPill",
    data: {
      hName: "span",
      hProperties: props,
      // The fallback text if no component draws the pill: never the marks.
      hChildren: [{ type: "text", value: number ? `${number} ${text}` : text }],
    },
  };
}

function taskRefNode(ref: string, after: string): MdNode {
  return {
    type: "taskRef",
    data: {
      hName: "span",
      hProperties: { [TASK_REF_ATTR]: ref, [TASK_REF_AFTER_ATTR]: after.slice(0, 200) },
      // The fallback text if no component draws it: the reference as written.
      hChildren: [{ type: "text", value: ref }],
    },
  };
}

/** A «title» that a word-form number took, and the colon before it. */
interface Titled {
  ref: TaskRefMatch;
  title: string;
  colon: boolean;
}

function taskWordNode(number: string, after: string, titled?: Titled): MdNode {
  const props: Record<string, string> = {
    [TASK_WORD_ATTR]: number,
    [TASK_REF_AFTER_ATTR]: after.slice(0, 200),
  };
  if (titled) props[TASK_WORD_TITLE_ATTR] = titled.title;
  if (titled?.colon) props[TASK_WORD_COLON_ATTR] = "1";
  const words = titled ? `${number}${titled.colon ? ":" : ""} ${titled.title}` : number;
  return {
    // The type of a `#171`, so the punctuation glue reads both alike.
    type: "taskRef",
    data: { hName: "span", hProperties: props, hChildren: [{ type: "text", value: words }] },
  };
}

/** How far past a text run the word-form guards read. */
const AHEAD = 200;

/** The nodes whose words sit on the line of the text around them. */
const PHRASING = new Set([
  "text", "inlineCode", "strong", "emphasis", "delete", "link", "linkReference",
  "image", "imageReference", "footnoteReference", "html", "break",
]);

/**
 * The words these sibling nodes draw, up to the first block. The word-form
 * guards read them, so `task 1: **#7**` is read as `task 1: #7`.
 */
function wordsAhead(nodes: MdNode[]): string {
  let out = "";
  for (const n of nodes) {
    if (!PHRASING.has(n.type) || out.length >= AHEAD) break;
    if (n.type === "break") out += "\n";
    else if (n.type === "text" || n.type === "inlineCode") out += n.value ?? "";
    else if (n.type !== "html") out += wordsAhead(n.children ?? []);
  }
  return out;
}

/**
 * True when a «name» is something else than a task's title: a person, an
 * agent, a status, a tag or a project. A name that any task carries is a
 * title, and so is a name that nothing resolves.
 */
function namesAnother(name: string, words: WordFormOptions): boolean {
  const indexes = words.names ? [words.used, words.names] : [words.used];
  const key = nameKey(name);
  if (indexes.some((i) => i.tasks.some((t) => nameKey(t.title) === key))) return false;
  return indexes.some((i) => {
    const hit = resolveEntity(i, name);
    return hit.kind === "unknown" ? hit.ambiguous : hit.kind !== "task";
  });
}

/**
 * The word-form references of one text run, and the one that takes `title`,
 * the «name» that follows the run. The finders read the whole run, so their
 * guards see the words around a number.
 *
 * `ahead` is what the block draws after the run: a «name», a `#7`, bold words.
 * A number counts only when the finders accept it with those words after it,
 * too. They can refuse a number of the run, and they never add one.
 *
 * - Rule 8 candidates. A «title» right after one is its title (owner, F2).
 * - Rule 9 numbers, for a used task only. A «title» after one, with or
 *   without a colon, joins it when it is that task's title. Any other title
 *   leaves the words as written, so nothing asks the lookup.
 */
function wordRefsOf(
  text: string, words: WordFormOptions, ahead: string, title?: string,
): { refs: TaskRefMatch[]; titled?: Titled } {
  const used = (r: TaskRefMatch) => words.used.tasks.filter((t) => t.number === `#${r.number}`);
  const find = (s: string) => ({
    rule8: findTaskRefs(s, { wordForm: true }).filter((r) => s[r.start] !== "#"),
    rule9: findUsedWordRefs(s),
  });
  const alone = find(text);
  // The whole line decides which rule holds a number: `**task 1**: done` is
  // the colon form of rule 9.
  const whole = ahead ? find(text + ahead) : alone;
  const inRun = new Set([...alone.rule8, ...alone.rule9].map((r) => `${r.start}:${r.end}`));
  const own = (r: TaskRefMatch) => inRun.has(`${r.start}:${r.end}`);
  const extra = whole.rule9.filter((r) => own(r) && used(r).length > 0);
  const rule8 = whole.rule8.filter(own);
  const refs = [...rule8, ...extra].sort((a, b) => a.start - b.start);
  const tail = refs[refs.length - 1];
  if (title === undefined || !tail) return { refs };
  const usedOnly = extra.includes(tail);
  const gap = text.slice(tail.end);
  const colon = usedOnly && /^\s*:\s*$/.test(gap);
  if (!(colon || /^\s*$/.test(gap)) || namesAnother(title, words)) return { refs };
  const agrees = used(tail).some((t) => nameKey(t.title) === nameKey(title));
  if (usedOnly && !agrees) return { refs: refs.slice(0, -1) };
  return { refs, titled: { ref: tail, title, colon } };
}

/**
 * Split the words between two `#171`s at each word-form number. `from` is
 * where `words` starts in its run.
 */
function splitWordRefs(
  words: string, from: number, refs: TaskRefMatch[], titled?: Titled,
): MdNode[] {
  const inside = refs.filter((r) => r.start >= from && r.end <= from + words.length);
  const out: MdNode[] = [];
  let last = 0;
  inside.forEach((r, k) => {
    const start = r.start - from;
    const end = r.end - from;
    if (start > last) out.push({ type: "text", value: words.slice(last, start) });
    const digits = words.slice(start, end);
    if (r === titled?.ref) {
      // The «title» joins the node, and the gap before it goes.
      out.push(taskWordNode(digits, "", titled));
      last = words.length;
      return;
    }
    const next = inside[k + 1];
    out.push(taskWordNode(digits, words.slice(end, next ? next.start - from : words.length)));
    last = end;
  });
  if (last < words.length) out.push({ type: "text", value: words.slice(last) });
  return out;
}

/** remark-gfm links `a@b.io` as `mailto:a@b.io`. Undo that, for the pill. */
function isMailtoAutolink(node: MdNode): boolean {
  if (node.type !== "link" || !node.url?.toLowerCase().startsWith("mailto:")) return false;
  const kids = node.children ?? [];
  if (kids.length !== 1 || kids[0].type !== "text") return false;
  return `mailto:${kids[0].value ?? ""}`.toLowerCase() === node.url.toLowerCase();
}

function textOf(nodes: MdNode[]): string | null {
  let out = "";
  for (const n of nodes) {
    if (n.type === "text") out += n.value ?? "";
    else if (isMailtoAutolink(n)) out += n.children?.[0].value ?? "";
    else return null;
  }
  return out;
}

/**
 * Normalise one parent's children: unwrap a bold or italic that holds one
 * fenced name, turn a mailto autolink back into text, and merge adjacent
 * text, so a name split across nodes by the parser is one run again.
 */
function normalise(children: MdNode[], emails: boolean): MdNode[] {
  const flat: MdNode[] = [];
  for (const child of children) {
    if ((child.type === "strong" || child.type === "emphasis") && child.children) {
      const inner = textOf(child.children);
      if (inner !== null && ONE_PILL.test(inner)) {
        flat.push({ type: "text", value: inner });
        continue;
      }
    }
    if (emails && isMailtoAutolink(child)) {
      flat.push({ type: "text", value: child.children?.[0].value ?? "" });
      continue;
    }
    flat.push(child);
  }
  const merged: MdNode[] = [];
  for (const node of flat) {
    const last = merged[merged.length - 1];
    if (node.type === "text" && last?.type === "text") {
      last.value = (last.value ?? "") + (node.value ?? "");
    } else {
      merged.push(node.type === "text" ? { type: "text", value: node.value ?? "" } : node);
    }
  }
  return merged;
}

/** Split one text value into text and pill nodes. With `refs`, a bare
 *  `#171` in the plain runs becomes a `taskRef` node too. With `words` as
 *  well, so does the `171` of `task 171` (the chat reply, task 1595). */
export function splitText(
  value: string, emails = true, refs = false, words?: WordFormOptions, ahead = "",
): MdNode[] {
  const out: MdNode[] = [];
  let last = 0;
  // A stray guillemet — an unclosed mark, an empty pair — never shows. A
  // padded quotation (`« oui »`) is kept as written (`fencedText.ts` rule 3).
  // `title` is the «name» that follows this run. True when a `task 171` at
  // the end of the run took it, so no name pill draws beside it.
  // `end` is where the run stops in `value`.
  const text = (v: string, end: number, keep = false, title?: string): boolean => {
    const clean = keep ? v : v.replace(/[«»]/g, "");
    if (!clean) return false;
    if (!refs || keep) {
      out.push({ type: "text", value: clean });
      return false;
    }
    const parts = splitTaskRefs(clean);
    const found = words
      ? wordRefsOf(clean, words, (value.slice(end) + ahead).slice(0, AHEAD), title)
      : { refs: [] as TaskRefMatch[] };
    let at = 0;
    parts.forEach((part, k) => {
      const next = parts[k + 1];
      if (part.kind === "ref") {
        out.push(taskRefNode(part.ref, next?.kind === "text" ? next.text : ""));
        at += part.ref.length;
        return;
      }
      out.push(...splitWordRefs(part.text, at, found.refs, found.titled));
      at += part.text.length;
    });
    return found.titled !== undefined;
  };
  for (const m of value.matchAll(emails ? PILL : FENCE_ONLY)) {
    const start = m.index ?? 0;
    // A «name» with no `#n` can be the title of a `task 171` before it.
    const title = m[1] === undefined && !m[2] ? m[3]?.trim() || undefined : undefined;
    const taken = start > last && text(value.slice(last, start), start, false, title);
    last = start + m[0].length;
    if (m[1] !== undefined) {
      text(m[1], last, true);
    } else if (m[3] !== undefined) {
      const name = m[3].trim();
      if (taken) continue;
      if (name) out.push(pillNode(name, m[2]));
      else if (m[2]) text(`${m[2]} `, last);
    } else {
      out.push(pillNode(m[4]));
    }
  }
  if (last < value.length) text(value.slice(last), value.length);
  // Merge the runs the scan split, so the punctuation glue sees one text.
  const merged: MdNode[] = [];
  for (const n of out) {
    const prev = merged[merged.length - 1];
    if (n.type === "text" && prev?.type === "text") prev.value = (prev.value ?? "") + (n.value ?? "");
    else merged.push(n);
  }
  return glueTrailingPunctuation(merged);
}

/** The class of the span that keeps a pill and its punctuation together. */
export const PILL_GROUP_CLASS = "whitespace-nowrap";

/** Punctuation that closes onto a pill: `«X»,` `«X».` `«X»)` `«X»”`. */
const TRAILING = /^[,.;:!?)\]"'”’]+/;
/** An opener right before a pill: `(«X»` `[«X»` `“«X»`. Visual re-check. */
const LEADING = /[(["'“‘]+$/;

/**
 * Keep a pill and the punctuation that touches it on one line (S9 visual
 * review). Without this, a wrap can put the pill at the end of one line and
 * its comma at the start of the next, or leave "Scope (" alone at the end of
 * a line. The group adds no space: each mark touches the pill's tag.
 */
function glueTrailingPunctuation(nodes: MdNode[]): MdNode[] {
  const out: MdNode[] = [];
  for (let k = 0; k < nodes.length; k++) {
    const node = nodes[k];
    if (node.type !== "entityPill" && node.type !== "taskRef") {
      out.push(node);
      continue;
    }
    const prev = out[out.length - 1];
    const next = nodes[k + 1];
    const lead = prev?.type === "text" ? (prev.value ?? "").match(LEADING) : null;
    const trail = next?.type === "text" ? (next.value ?? "").match(TRAILING) : null;
    if (!lead && !trail) {
      out.push(node);
      continue;
    }
    const children: MdNode[] = [];
    if (lead) {
      const before = (prev!.value ?? "").slice(0, -lead[0].length);
      if (before) prev!.value = before;
      else out.pop();
      children.push({ type: "text", value: lead[0] });
    }
    children.push(node);
    if (trail) children.push({ type: "text", value: trail[0] });
    out.push({
      type: "entityPillGroup",
      data: { hName: "span", hProperties: { className: PILL_GROUP_CLASS } },
      children,
    });
    if (trail) {
      const rest = (next!.value ?? "").slice(trail[0].length);
      if (rest) out.push({ type: "text", value: rest });
      k += 1;
    }
  }
  return out;
}

/** The card's source, and where the finder finds a reference in it. */
interface Source {
  text: string;
  /** The offset of each `#` that `findTaskRefs` accepts in the whole source. */
  refs: Set<number>;
}

/**
 * Split one text value into text and `taskRef` nodes, and touch nothing
 * else: the mode with no names (WS-57 TR-5). Exported for its test.
 *
 * With `source`, a reference counts only where the finder also finds it in
 * the Markdown source, as the gateway reads it (`text_links.py`, review
 * round 1). `start` is the node's offset in the source. Two cases:
 *
 * - The node's source equals its value: the reference must start at a `#`
 *   the whole-source finder accepts. So `_#11_` draws no pill, because the
 *   `_` before the `#` rules it out in the source.
 * - The parser decoded an escape or an entity (`\#12`, `&#35;12`): a
 *   reference counts only as often as the finder finds its number in the
 *   node's source. So an escaped `#12` draws no pill.
 */
export function splitRefsOnly(value: string, source?: Source, start?: number, end?: number): MdNode[] {
  const raw = source && start !== undefined && end !== undefined ? source.text.slice(start, end) : value;
  const left = new Map<number, number>();
  if (raw !== value) {
    for (const r of findTaskRefs(raw)) left.set(r.number, (left.get(r.number) ?? 0) + 1);
  }
  const keep = (r: { start: number; number: number }): boolean => {
    if (!source || start === undefined) return true;
    if (raw === value) return source.refs.has(start + r.start);
    const n = left.get(r.number) ?? 0;
    if (n === 0) return false;
    left.set(r.number, n - 1);
    return true;
  };
  const out: MdNode[] = [];
  const pushText = (t: string) => {
    if (!t) return;
    const prev = out[out.length - 1];
    if (prev?.type === "text") prev.value = (prev.value ?? "") + t;
    else out.push({ type: "text", value: t });
  };
  const found = findTaskRefs(value).filter(keep);
  let last = 0;
  found.forEach((r, k) => {
    pushText(value.slice(last, r.start));
    const after = value.slice(r.end, found[k + 1]?.start ?? value.length);
    out.push(taskRefNode(value.slice(r.start, r.end), after));
    last = r.end;
  });
  pushText(value.slice(last));
  return glueTrailingPunctuation(out);
}

function walk(
  node: MdNode, insideLink: boolean, emails: boolean, refs: boolean, names: boolean,
  words: WordFormOptions | undefined, source?: Source, ahead = "",
): void {
  if (!node.children || SKIP.has(node.type)) return;
  const kids = insideLink || !names ? node.children : normalise(node.children, emails);
  const next: MdNode[] = [];
  // What the block draws after this node, when it is words on a line.
  const rest = PHRASING.has(node.type) ? ahead : "";
  for (const [k, child] of kids.entries()) {
    const after = words ? (wordsAhead(kids.slice(k + 1)) + rest).slice(0, AHEAD) : "";
    if (child.type === "text") {
      if (!names) {
        // The task card's text: its words stay as written, «marks» too.
        // Only a `#171` outside a link becomes a node.
        next.push(
          ...(insideLink || !refs
            ? [child]
            : splitRefsOnly(
              child.value ?? "", source, child.position?.start?.offset, child.position?.end?.offset,
            )),
        );
      } else if (insideLink) {
        // No pill inside a link (a control inside a control), and no marks.
        next.push({ ...child, value: (child.value ?? "").replace(/[«»]/g, "") });
      } else {
        next.push(...splitText(child.value ?? "", emails, refs, words, after));
      }
      continue;
    }
    walk(child, insideLink || child.type === "link", emails, refs, names, words, source, after);
    next.push(child);
  }
  node.children = next;
}

/** The plugin's options. `emails: false` marks only the fenced names.
 *  `taskRefs: true` marks each bare `#171` as well. `names: false` marks no
 *  fenced name and no email, and changes no word: only the `#171`s, for the
 *  task card (WS-57 TR-5). `wordForm: true` with `taskRefs` marks the `171`
 *  of `task 171` too. Only the chat reply sets it (task 1595), and the
 *  `names: false` mode never reads it. */
export interface EntityPillOptions {
  emails?: boolean;
  taskRefs?: boolean;
  names?: boolean;
  wordForm?: WordFormOptions;
}

/** The plugin. `remarkPlugins={[remarkGfm, remarkEntityPills]}`. */
export default function remarkEntityPills(options?: EntityPillOptions) {
  const emails = options?.emails !== false;
  const refs = options?.taskRefs === true;
  const names = options?.names !== false;
  const words = options?.wordForm;
  // The source is read in the card's mode only, so the chat's output does
  // not change (`markdownChatGolden.test.ts`).
  return (tree: MdNode, file?: { value?: unknown }) => {
    const text = !names && typeof file?.value === "string" ? file.value : undefined;
    const source = text === undefined
      ? undefined
      : { text, refs: new Set(findTaskRefs(text).map((r) => r.start)) };
    walk(tree, false, emails, refs, names, words, source);
  };
}

// ── A typed bullet ───────────────────────────────────────────────────────────

/** A line that starts with a typed bullet character, not a Markdown marker. */
const TYPED_BULLET = /^(\s*)[•▪‣◦●]\s+/;

/**
 * `• one` on its own line is a list item the model typed by hand (owner
 * report, 2026-10-07). Markdown does not read `•` as a list, so the items ran
 * together into one paragraph. Make each one a `- ` item before the parser
 * runs. Fenced code is left alone. Exported for its test.
 */
export function typedBulletsToList(content: string): string {
  if (!/[•▪‣◦●]/.test(content)) return content;
  let fence: string | null = null;
  return content
    .split("\n")
    .map((line) => {
      const mark = line.match(/^ {0,3}(`{3,}|~{3,})/);
      if (fence !== null) {
        if (mark && mark[1][0] === fence[0] && mark[1].length >= fence.length) fence = null;
        return line;
      }
      if (mark) {
        fence = mark[1];
        return line;
      }
      // A line indented four spaces or a tab can be code: leave it alone.
      if (/^(?: {4}|\t)/.test(line)) return line;
      return line.replace(TYPED_BULLET, "$1- ");
    })
    .join("\n");
}

// ── The missing space before bold ────────────────────────────────────────────

/**
 * `today.**Early stages**` renders as `today.Early stages`: the model left
 * out the space after a full stop. Put it back before the parser runs.
 *
 * Only after `.`, `!` or `?` that follows a letter, and only when a letter
 * follows the `**`. An opening `**` gets the space before it. A closing one
 * (`**Done.**Next`) gets it after, so the bold still closes. A number such
 * as `3.**` is not touched, because a digit is not a letter.
 *
 * Three rules keep it from damaging text (S9 fix round 1):
 *
 * - **Open or closed is counted per paragraph**, across its lines, and a
 *   blank line starts the count again. A bold that opens on one line and
 *   closes on the next is still one bold.
 * - **A line indented four spaces or more is left alone**, because it can be
 *   code. Fenced code and inline code are left alone too, and so is a URL.
 * - **A fence closes only on a fence of the same character that is at least
 *   as long.** A ``` line inside a ```` block does not end the block.
 */
export function spaceBeforeBold(content: string): string {
  if (!content.includes("**")) return content;
  const lines = content.split("\n");
  let fence: { char: string; len: number } | null = null;
  const state = { bolds: 0 };
  return lines
    .map((line) => {
      const mark = line.match(/^ {0,3}(`{3,}|~{3,})/);
      if (fence !== null) {
        if (
          mark &&
          mark[1][0] === fence.char &&
          mark[1].length >= fence.len &&
          line.slice(line.indexOf(mark[1]) + mark[1].length).trim() === ""
        ) {
          fence = null;
        }
        return line;
      }
      if (mark) {
        fence = { char: mark[1][0], len: mark[1].length };
        state.bolds = 0;
        return line;
      }
      if (line.trim() === "") {
        state.bolds = 0;
        return line;
      }
      if (/^(?: {4}|\t)/.test(line)) return line;
      return fixLine(line, state);
    })
    .join("\n");
}

/**
 * Split a line into text and inline code, the CommonMark way: a run of N
 * backticks opens a code span, and only the next run of exactly N closes it.
 * So ``a`b`` is one span. A run with no closing partner is plain text.
 * Returns the parts with code at the odd indexes. Exported for its test.
 */
export function splitCodeSpans(line: string): string[] {
  const parts: string[] = [];
  let text = "";
  let k = 0;
  while (k < line.length) {
    if (line[k] !== "`") {
      text += line[k];
      k += 1;
      continue;
    }
    let n = 0;
    while (line[k + n] === "`") n += 1;
    // Find the next run of exactly n backticks.
    let close = -1;
    let j = k + n;
    while (j < line.length) {
      if (line[j] !== "`") {
        j += 1;
        continue;
      }
      let m = 0;
      while (line[j + m] === "`") m += 1;
      if (m === n) {
        close = j;
        break;
      }
      j += m;
    }
    if (close === -1) {
      text += line.slice(k, k + n);
      k += n;
      continue;
    }
    parts.push(text, line.slice(k, close + n));
    text = "";
    k = close + n;
  }
  parts.push(text);
  return parts;
}

function fixLine(line: string, state: { bolds: number }): string {
  // Only the text between inline code spans is touched.
  const parts = splitCodeSpans(line);
  return parts
    .map((part, i) => {
      if (i % 2 === 1) return part;
      let out = "";
      let k = 0;
      while (k < part.length) {
        if (part.startsWith("**", k)) {
          const before = part.slice(0, k);
          const prev = part[k - 1] ?? "";
          const prevPrev = part[k - 2] ?? "";
          const after = part[k + 2] ?? "";
          const token = before.split(/\s/).pop() ?? "";
          const isUrl = /:\/\/|^www\./i.test(token);
          if (
            /[.!?]/.test(prev) &&
            /\p{L}/u.test(prevPrev) &&
            /\p{L}/u.test(after) &&
            !isUrl
          ) {
            out += state.bolds % 2 === 0 ? " **" : "** ";
          } else {
            out += "**";
          }
          state.bolds += 1;
          k += 2;
          continue;
        }
        out += part[k];
        k += 1;
      }
      return out;
    })
    .join("");
}
