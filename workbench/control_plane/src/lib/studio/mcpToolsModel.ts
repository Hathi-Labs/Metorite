/**
 * The pure half of `/studio/mcp-tools` (WS-STU B1b-4).
 *
 * An admin reads the MCP tools of the connected servers and approves the text
 * of each one. This file reads the catalog rows, makes their text visible,
 * builds the path-safe URLs and holds the words. It draws nothing.
 *
 * ⚠️ The rule of this screen: the admin sees ALL of the text that the hash
 * covers, or cannot approve. The hash covers the tool name, the title, the
 * description, the four hints and both schemas (B1b-6). So the text that the
 * page shows is never cut here. The gateway sends it whole up to 8,000 code
 * points. A text over that cap shows cut, and then Approve is off. A tool with
 * a hidden character, or with no input schema, has no Approve either.
 *
 * ⚠️ The description comes from a server that the org does not own. It is
 * untrusted text. Each character that a reader cannot see, and each space
 * other than U+0020, shows as a visible mark such as `[U+200B]`
 * (`visibleText`). The page draws the result as plain text. It is never HTML
 * and never markdown.
 *
 * ⚠️ `textHash` is the hash that the catalog row SHOWED. The browser never
 * computes a hash. The server compares it with the hash of the current text.
 *
 * Fences: `mcpToolsModel.test.ts`.
 */

/**
 * The most code points of one description. The gateway cuts at this bound
 * (`mcp_actions.APPROVE_DESCRIPTION_MAX`, B1b-6 S3), and it counts code points,
 * not UTF-16 units.
 */
export const MAX_DESCRIPTION_CHARS = 8_000;
/** The most code points of the short text of a list row. The detail of the tool shows the whole text. */
export const PREVIEW_CHARS = 280;
/** The most characters of one name. */
export const MAX_NAME_CHARS = 120;
/** The grammar of a server key (`MCP_SERVER_NAME` of the gateway). */
export const SERVER_RE = /^[a-z0-9][a-z0-9-]{0,48}[a-z0-9]$/;
/** The grammar of a tool name (`MCP_TOOL_NAME` of the gateway). */
export const TOOL_RE = /^[A-Za-z0-9_][A-Za-z0-9_-]{0,63}$/;
/** A hash that the server sends and takes: 64 lowercase hex characters. */
export const HASH_RE = /^[0-9a-f]{64}$/;

/** The four hints, in the order of `MCP_HINT_NAMES`, with the words of the page. */
export const HINTS = [
  { key: "readOnlyHint", label: "Read only" },
  { key: "destructiveHint", label: "Destructive" },
  { key: "idempotentHint", label: "Idempotent" },
  { key: "openWorldHint", label: "Open world" },
] as const;

export const WAITS = "Waits for approval";
export const APPROVED = "Approved";
export const NO_SERVERS =
  "No MCP server with tools shows here. Connect a server in Integrations, or ask for the right to use one. Then refresh it.";
export const STALE_NOTE =
  "This list may be out of date. Refresh a server to read its tools again.";
export const NO_MANAGE =
  "Only a member with the right to manage integrations approves a tool. Ask the owner of your organization.";
export const CHANGED_AFTER_LOOK =
  "This tool changed after you looked at it. The page read it again. Read the new text, then approve it.";
export const CHANGED_READ_FAILED =
  "This tool changed after you looked at it. The page could not read the list again. Try again, then read the new text.";
export const LIST_STALE_SENTENCE =
  "The list of this server is out of date. Refresh the server, then approve the tool.";
export const NOT_AN_ACTION = "This tool has a name that the page cannot send. It cannot be approved here.";
/** B1b-6 S3: what the approval covers. It replaces the old note that the schema was not covered. */
export const COVERS_NOTE =
  "The approval covers the title, the description and the schemas that you see here.";
/** A description at the bound of the page. */
export const AT_LIMIT_NOTE =
  "This text has 8,000 characters, the limit of the page. The text may be cut.";
/** B1b-6 S3: why Approve is not there. One sentence for each case. */
export const WHY_HIDDEN =
  "This tool has a hidden character in its text. You cannot approve it. Ask the owner of the server to remove the character.";
export const WHY_TOO_LARGE =
  "This tool has more text than the page can show. You cannot approve it.";
export const WHY_NO_INPUT_SCHEMA =
  "This tool has no input schema, so the page cannot show what it takes. You cannot approve it.";
/**
 * A schema box (`max-h-64`, `text-xs`, `p-2`) shows about 15 rows. Lines that wrap use more rows.
 * Arithmetic at 390 px: 256 px high, less 16 px of padding and 2 px of border, at 16 px a row, gives 15 rows.
 * The box is about 340 px wide, and a mono `text-xs` character is about 7.2 px, so a row holds about 47 characters.
 * The rule below stays under both numbers, so it may add the note to a box that does not scroll, but never omits it from one that does.
 */
export const SCHEMA_ROWS_SAFE = 12;
export const SCHEMA_ROW_CHARS_SAFE = 40;
/** The sentence that says the box scrolls. Hidden scroll bars give no other cue. */
export const SCROLL_SENTENCE = "Scroll in the box to read all of them.";
/** The line count of a schema text. */
export const schemaLines = (text: string): number => text.split("\n").length;
/** True when the box may scroll: many lines, or one line that wraps. */
export const schemaMayScroll = (text: string): boolean =>
  schemaLines(text) > SCHEMA_ROWS_SAFE || text.split("\n").some((l) => l.length > SCHEMA_ROW_CHARS_SAFE);
/** The note under a schema box. It always names the count, and adds the scroll sentence when the box may scroll. */
export const scrollNote = (lines: number, mayScroll = true): string =>
  `${lines} lines.${mayScroll ? ` ${SCROLL_SENTENCE}` : ""}`;
/** The note under a schema, or null when the schema is absent. */
export const schemaNote = (text: string | null): string | null =>
  text === null ? null : scrollNote(schemaLines(text), schemaMayScroll(text));
export const NO_OUTPUT_SCHEMA = "The tool has no output schema.";
export const NO_INPUT_SCHEMA = "The tool has no input schema.";
export const NO_TITLE = "The tool has no title.";
export const SCHEMA_MARKED = "The server sent a schema that the page cannot show.";
/** A description over the bound of the server. Approve is off. */
export const OVER_LIMIT_NOTE =
  "This text is longer than the server sends. The page cannot show all of it, so you cannot approve it here.";
/** A description with a visible mark. */
export const MARK_NOTE =
  "A mark such as [U+200B] is a character that you cannot see, or a space that is not a plain space.";

/** One MCP row of `GET /studio/actions`, as the page keeps it. */
export interface McpTool {
  id: string;
  server: string;
  tool: string;
  klass: "A" | "B";
  changed: boolean;
  textHash: string;
  /** The whole description, with each hidden character as a visible mark. Never cut, unless `whole` is false. */
  description: string;
  /** The short text of the list row. It is cut, and no Approve sits beside it. */
  preview: string;
  /** The code points of the description that the server sent. */
  chars: number;
  /** True when the description has `MAX_DESCRIPTION_CHARS` code points or more: the server may have cut it. */
  atLimit: boolean;
  /** False when the description is longer than the bound, so the page shows it cut. Approve is then off. */
  whole: boolean;
  /** The count of visible marks in the description. */
  marks: number;
  /** B1b-6 S3: the title that the hash covers, or null. */
  title: string | null;
  /** The canonical input schema as pretty JSON, or null when the row has none. */
  inputSchema: string | null;
  /** The canonical output schema as pretty JSON, or null. */
  outputSchema: string | null;
  /** The raw text had a hidden character. The tool cannot be approved. */
  hiddenText: boolean;
  /** The text is over the approve cap, or a schema is marked. The tool cannot be approved. */
  tooLarge: boolean;
  hints: Record<string, boolean | null>;
}

/**
 * The characters that show as a mark (`visibleText`). They are decided by
 * Unicode property, over code points (the `u` flag): each default ignorable
 * code point, each control except the newline, each format, surrogate,
 * private use and unassigned code point, the line and paragraph separators,
 * each space other than U+0020, U+2800 and U+FFFC.
 */
const MARKED = new RegExp(
  "^[\\p{Default_Ignorable_Code_Point}\\p{Cc}\\p{Cf}\\p{Cs}\\p{Co}\\p{Cn}\\p{Zl}\\p{Zp}\\p{Zs}\\u2800\\uFFFC]$",
  "u",
);

/** True when the code point *ch* shows as a mark. U+0020 and the newline never do. */
export function isMarked(ch: string): boolean {
  return ch !== " " && ch !== "\n" && MARKED.test(ch);
}

/** The mark of one code point: `[U+200B]`, `[U+1F600]`. */
export function markOf(ch: string): string {
  const cp = ch.codePointAt(0) ?? 0;
  return `[U+${cp.toString(16).toUpperCase().padStart(4, "0")}]`;
}

/**
 * *raw* with each marked code point as its mark. It walks code points, so a
 * lone surrogate is one code point, and it is marked. Nothing is cut, and no
 * character becomes a space.
 */
export function visibleText(raw: string): { text: string; marks: number } {
  let text = "";
  let marks = 0;
  for (const ch of raw) {
    if (isMarked(ch)) {
      text += markOf(ch);
      marks += 1;
    } else {
      text += ch;
    }
  }
  return { text, marks };
}

/** A text cut to *limit* code points. Control, bidi and zero-width marks become spaces. A cut ends with `...`. For names and sentences only, never for a text that is approved. */
export function clip(value: unknown, limit: number = MAX_NAME_CHARS): string {
  const raw = typeof value === "string" ? value : value == null ? "" : String(value);
  const points = Array.from(raw, (ch) => (isMarked(ch) ? " " : ch));
  return points.length > limit ? `${points.slice(0, Math.max(0, limit - 3)).join("")}...` : points.join("");
}

/** The description of a row as the page keeps it. */
export function readDescription(value: unknown, cut?: unknown): Pick<McpTool, "description" | "preview" | "chars" | "atLimit" | "whole" | "marks"> {
  const raw = typeof value === "string" ? value : "";
  const points = Array.from(raw);
  const chars = points.length;
  // B1b-6 S1: the gateway says whether it cut the text (`description_cut`). A
  // real boolean decides. An older row without it keeps the guess by length.
  const known = typeof cut === "boolean";
  const whole = chars <= MAX_DESCRIPTION_CHARS && cut !== true;
  const shown = visibleText(whole ? raw : points.slice(0, MAX_DESCRIPTION_CHARS).join(""));
  const short = visibleText(points.slice(0, PREVIEW_CHARS).join("")).text;
  return {
    description: shown.text,
    preview: chars > PREVIEW_CHARS ? `${short}...` : short,
    chars,
    atLimit: known ? cut === true : chars >= MAX_DESCRIPTION_CHARS,
    whole,
    marks: shown.marks,
  };
}

/** The notes of a description, in the order that the page draws them. The schema note is always there. */
export function descriptionNotes(t: Pick<McpTool, "atLimit" | "whole" | "marks">): string[] {
  const out: string[] = [];
  if (!t.whole) out.push(OVER_LIMIT_NOTE);
  else if (t.atLimit) out.push(AT_LIMIT_NOTE);
  if (t.marks > 0) out.push(MARK_NOTE);
  out.push(COVERS_NOTE);
  return out;
}

const SCHEMA_MARKS = ["_too_large", "_unreadable"];

/** A schema of a row as pretty JSON with each hidden character marked, or null when there is none. A marker object gives `marked`. */
export function readSchema(value: unknown): { text: string | null; marked: boolean } {
  if (value === null || value === undefined) return { text: null, marked: false };
  const rec = asRec(value);
  if (SCHEMA_SHAPE_MARKED(rec)) return { text: SCHEMA_MARKED, marked: true };
  return { text: visibleText(JSON.stringify(value, null, 2) ?? "").text, marked: false };
}
const SCHEMA_SHAPE_MARKED = (rec: Record<string, unknown>): boolean => SCHEMA_MARKS.some((k) => rec[k] === true);

/** The one sentence that says why Approve is not there, or null. Hidden text first, then size, then no input schema. */
export function whyNotApprovable(t: Pick<McpTool, "hiddenText" | "tooLarge" | "inputSchema">): string | null {
  if (t.hiddenText) return WHY_HIDDEN;
  if (t.tooLarge) return WHY_TOO_LARGE;
  if (t.inputSchema === null) return WHY_NO_INPUT_SCHEMA;
  return null;
}

export const validServer = (s: unknown): s is string => typeof s === "string" && SERVER_RE.test(s);
export const validTool = (t: unknown): t is string => typeof t === "string" && TOOL_RE.test(t);
export const validHash = (h: unknown): h is string => typeof h === "string" && HASH_RE.test(h);

/** `/api/studio/mcp/<server>/refresh`, or null when the key breaks the grammar. */
export function refreshPath(server: string): string | null {
  return validServer(server) ? `/api/studio/mcp/${encodeURIComponent(server)}/refresh` : null;
}

/** `/api/studio/mcp/<server>/tools/<tool>/approve`, or null when a name breaks the grammar. */
export function approvePath(server: string, tool: string): string | null {
  if (!validServer(server) || !validTool(tool)) return null;
  return `/api/studio/mcp/${encodeURIComponent(server)}/tools/${encodeURIComponent(tool)}/approve`;
}

const asRec = (v: unknown): Record<string, unknown> =>
  v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};

/**
 * The MCP rows of the catalog answer. A row of another source, and a row
 * whose server, tool or hash the grammar refuses, give nothing. The text is
 * read here, once, so no caller draws a raw one.
 */
export function mcpTools(actions: unknown): McpTool[] {
  if (!Array.isArray(actions)) return [];
  const out: McpTool[] = [];
  for (const a of actions) {
    const r = asRec(a);
    if (r.source !== "mcp") continue;
    const server = r.server;
    const tool = r.mcp_tool;
    if (!validServer(server) || !validTool(tool)) continue;
    const h = asRec(r.hints);
    const inp = readSchema(r.input_schema);
    const outp = readSchema(r.output_schema);
    const title = typeof r.tool_title === "string" ? visibleText(r.tool_title).text : null;
    const hints: Record<string, boolean | null> = {};
    for (const { key } of HINTS) hints[key] = typeof h[key] === "boolean" ? (h[key] as boolean) : null;
    out.push({
      id: `mcp:${server}.${tool}`,
      server,
      tool,
      klass: r.class === "A" ? "A" : "B",
      // Anything but a plain `false` is "waits": fail closed.
      changed: r.changed !== false,
      textHash: validHash(r.text_hash) ? r.text_hash : "",
      ...readDescription(r.description, r.description_cut),
      title,
      inputSchema: inp.text,
      outputSchema: outp.text,
      hiddenText: r.hidden_text === true,
      tooLarge: r.too_large === true || inp.marked || outp.marked,
      hints,
    });
  }
  return out;
}

export interface ServerGroup {
  server: string;
  tools: McpTool[];
}

/** The tools grouped by server. The servers sort by name. The tools keep the order of the list. */
export function groupByServer(tools: readonly McpTool[], unlisted: readonly string[] = []): ServerGroup[] {
  const by = new Map<string, McpTool[]>(unlisted.map((server) => [server, []]));
  for (const t of tools) by.set(t.server, [...(by.get(t.server) ?? []), t]);
  return [...by.keys()].sort().map((server) => ({ server, tools: by.get(server) ?? [] }));
}

/** B1b-5: the connected servers that have no tool list yet, from `servers`. */
export function unlistedServers(servers: unknown): string[] {
  if (!Array.isArray(servers)) return [];
  const out: string[] = [];
  for (const s of servers) {
    const r = asRec(s);
    const name = r.server;
    if (r.listed === false && validServer(name)) out.push(name);
  }
  return out;
}

export const NOT_READ_YET = "Not read yet";
export const NOT_READ_NOTE = "This server has no tool list yet. Refresh the server to read its tools.";

/** The plain state of a tool. */
export const stateWords = (t: Pick<McpTool, "changed">): string => (t.changed ? WAITS : APPROVED);

/** The words of one hint: `Read only: yes`, `no`, or `not said`. */
export function hintWords(hints: Record<string, boolean | null>): string[] {
  return HINTS.map(({ key, label }) => {
    const v = hints[key];
    return `${label}: ${v === true ? "yes" : v === false ? "no" : "not said"}`;
  });
}

/**
 * Who sees the Approve button. A tool that is approved, a tool with no shown
 * hash, a tool whose text shows cut and a member without
 * `integrations:manage` get none. The server
 * refuses the rest, so this is a courtesy and not the boundary.
 */
export function canApprove(
  tool: Pick<McpTool, "changed" | "textHash" | "server" | "tool" | "whole" | "hiddenText" | "tooLarge" | "inputSchema">,
  capabilities: readonly string[] | null | undefined,
): boolean {
  return (
    tool.changed &&
    // The admin sees all of the text that the hash covers, or cannot approve.
    tool.whole === true &&
    // B1b-6 S3: no Approve with a hidden character, an over-large text or no input schema.
    whyNotApprovable(tool) === null &&
    validHash(tool.textHash) &&
    validServer(tool.server) &&
    validTool(tool.tool) &&
    Array.isArray(capabilities) &&
    capabilities.includes("integrations:manage")
  );
}

/** The words of a description that is empty. */
export const NO_DESCRIPTION = "The tool has no description.";

/**
 * A run of two or more empty lines as one counted mark: `[5 empty lines]`. An
 * empty line holds nothing or only spaces. A long run could push the rest of a
 * text out of view, so the reader sees how long it is. Nothing else changes.
 */
export function markEmptyRuns(text: string): string {
  const out: string[] = [];
  let run: string[] = [];
  const flush = () => {
    if (run.length >= 2) out.push("", `[${run.length} empty lines]`, "");
    else out.push(...run);
    run = [];
  };
  for (const line of text.split("\n")) {
    if (/^ *$/.test(line)) run.push(line);
    else {
      flush();
      out.push(line);
    }
  }
  flush();
  return out.join("\n");
}

/** The whole description as the detail of a tool draws it. */
export const shownDescription = (t: Pick<McpTool, "description">): string =>
  t.description ? markEmptyRuns(t.description) : NO_DESCRIPTION;

/**
 * The words of the confirm dialog. It is short on purpose: the member read the
 * whole text on the page, and Approve there sits below that text. A long text
 * in a small dialog scrolls out of view with Approve in focus. The names are
 * never cut: the grammar bounds them, and the page wraps them.
 */
export function confirmCopy(tool: McpTool) {
  return {
    title: "Approve this tool?",
    body: "This approves the name, the hints and the text that you read. An app or a workflow may then run the tool.",
    server: `Server: ${tool.server}`,
    tool: `Tool: ${tool.tool}`,
    confirmLabel: "Approve",
  };
}

/** The text that the member opened: the id of the tool and the hash it showed then. */
export interface Seen {
  id: string;
  hash: string;
}

/**
 * True when the text of the open tool changed after the member opened it: a
 * refresh or a read again swapped it. Approve is then withdrawn until the
 * member asks for the new text, so no press approves a text that nobody read.
 */
export const changedUnder = (seen: Seen | null, row: Pick<McpTool, "id" | "textHash"> | null): boolean =>
  seen !== null && row !== null && seen.id === row.id && seen.hash !== row.textHash;

/** `/studio/mcp-tools?tool=<id>`: the pick of one tool, as `/studio/approvals` keeps its pick. */
export const toolHref = (id: string): string => `/studio/mcp-tools?tool=${encodeURIComponent(id)}`;

export const CHANGED_UNDER =
  "The text of this tool changed after you opened it. Read the new text from the top before you approve.";
export const SHOW_NEW = "Read the new text";
export const WAIT_TO_APPROVE = "The page reads the tools. Approve is off until it is done.";

/** What the page does with a failed approve. */
export type ApproveOutcome =
  | { kind: "reread"; message: string }
  | { kind: "refresh"; message: string }
  | { kind: "show"; message: string };

/** The 409 codes decide the next step. Any other refusal shows the server's own sentence. */
export function approveOutcome(status: number, code: string | undefined, detail: string): ApproveOutcome {
  if (status === 409 && code === "mcp_tool_text_changed") return { kind: "reread", message: CHANGED_AFTER_LOOK };
  if (status === 409 && code === "mcp_list_stale") return { kind: "refresh", message: LIST_STALE_SENTENCE };
  if (status === 409 && code === "mcp_tool_hidden_text") return { kind: "show", message: WHY_HIDDEN };
  if (status === 409 && code === "mcp_tool_too_large") return { kind: "show", message: WHY_TOO_LARGE };
  return { kind: "show", message: clip(detail, 400) };
}

/** The sentence after a 409 `mcp_tool_text_changed`, from the result of the read again. */
export const afterReread = (readOk: boolean): string => (readOk ? CHANGED_AFTER_LOOK : CHANGED_READ_FAILED);
