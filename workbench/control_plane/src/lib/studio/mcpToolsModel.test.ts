// The model of /studio/mcp-tools (B1b-4). R7 mutations, each run once:
//  - `canApprove` ignores the capability           -> "a member without integrations:manage sees no Approve" fails.
//  - `clip` keeps bidi and zero-width marks        -> "bidi and zero-width marks become spaces" fails.
//  - `readDescription` cuts at 1,000 UTF-16 units   -> "an astral text of 1,000 code points is whole" fails.
//  - `canApprove` skips `whole`                     -> "a text that shows cut gets no Approve" fails.
//  - `visibleText` drops or spaces a hidden mark    -> "each code point that is hidden shows as its mark" fails.
//  - `isMarked` leaves out one property             -> "the walk of all code points" fails.
//  - `descriptionNotes` drops the schema note       -> "the schema note is always there" fails.
//  - `afterReread` ignores the read                 -> "a failed read again says so" fails.
//  - `approvePath` skips the grammar               -> "a name that breaks the grammar builds no URL" fails.
//  - `mcpTools` treats a missing `changed` as false -> "a missing changed reads as waiting" fails.
import { describe, expect, it } from "vitest";

import {
  AT_LIMIT_NOTE,
  CHANGED_AFTER_LOOK,
  CHANGED_READ_FAILED,
  LIST_STALE_SENTENCE,
  MARK_NOTE,
  MAX_DESCRIPTION_CHARS,
  OVER_LIMIT_NOTE,
  COVERS_NOTE,
  WHY_HIDDEN,
  WHY_TOO_LARGE,
  WHY_NO_INPUT_SCHEMA,
  whyNotApprovable,
  SCROLL_SENTENCE,
  schemaNote,
  schemaMayScroll,
  afterReread,
  approveOutcome,
  approvePath,
  canApprove,
  clip,
  changedUnder,
  confirmCopy,
  descriptionNotes,
  toolHref,
  markEmptyRuns,
  shownDescription,
  NO_DESCRIPTION,
  groupByServer,
  hintWords,
  isMarked,
  markOf,
  mcpTools,
  readDescription,
  refreshPath,
  stateWords,
  visibleText,
  unlistedServers,
} from "./mcpToolsModel";

const H = "a".repeat(64);
const row = (over: Record<string, unknown> = {}) => ({
  id: "mcp:docs.search", source: "mcp", server: "docs", mcp_tool: "search", class: "A",
  changed: true, text_hash: H, description: "Finds a page.",
  tool_title: "Search", input_schema: { type: "object", properties: { q: { type: "string" } } }, output_schema: null,
  hints: { readOnlyHint: true, destructiveHint: false }, ...over,
});

describe("the rows", () => {
  it("keeps the MCP rows and nothing else", () => {
    const t = mcpTools([row(), { id: "x", source: "door", server: "docs", mcp_tool: "y" }]);
    expect(t).toHaveLength(1);
    expect(t[0]).toMatchObject({ server: "docs", tool: "search", textHash: H, klass: "A", changed: true });
  });
  it("a missing changed reads as waiting", () => {
    expect(mcpTools([row({ changed: undefined })])[0].changed).toBe(true);
    expect(mcpTools([row({ changed: false })])[0].changed).toBe(false);
  });
  it("a hint that is not a boolean is not said", () => {
    const t = mcpTools([row({ hints: { readOnlyHint: "true" } })])[0];
    expect(t.hints.readOnlyHint).toBeNull();
    expect(hintWords(t.hints)).toEqual([
      "Read only: not said", "Destructive: not said", "Idempotent: not said", "Open world: not said",
    ]);
  });
  it("drops a row whose name breaks the grammar and a hash that is not 64 hex", () => {
    expect(mcpTools([row({ server: "Docs" }), row({ mcp_tool: "a.b" }), row({ mcp_tool: "a/b" })])).toEqual([]);
    expect(mcpTools([row({ text_hash: "ABC" })])[0].textHash).toBe("");
    expect(mcpTools(null)).toEqual([]);
  });
  it("groups by server, sorted", () => {
    const t = mcpTools([row({ server: "zeta" }), row({ server: "alpha" }), row({ server: "zeta", mcp_tool: "b" })]);
    expect(groupByServer(t).map((g) => [g.server, g.tools.length])).toEqual([["alpha", 1], ["zeta", 2]]);
  });
  it("says the state in plain words", () => {
    expect(stateWords({ changed: true })).toBe("Waits for approval");
    expect(stateWords({ changed: false })).toBe("Approved");
  });
});

describe("hostile text", () => {
  it("keeps an <img onerror> as plain text", () => {
    expect(readDescription('<img src=x onerror="alert(1)">').description).toBe('<img src=x onerror="alert(1)">');
  });
  it("bidi and zero-width marks become spaces in a name or a sentence", () => {
    expect(clip("a\u202eb\u200bc\u2066d\ufeffe")).toBe("a b c d e");
  });
  it("clip cuts by code points and leaves no lone surrogate", () => {
    const c = clip("\u{1F600}".repeat(10), 5);
    expect(Array.from(c)).toEqual(["\u{1F600}", "\u{1F600}", ".", ".", "."]);
    expect(/\p{Cs}/u.test(c)).toBe(false);
  });
  it("each code point that is hidden shows as its mark, and nothing becomes a space", () => {
    const v = visibleText("a\u202eb\u200bc\u2066d\ufeffe\tf\u00a0g\u3000h\u2800i\ufffcj\u2028k\ud800l");
    expect(v.text).toBe(
      "a[U+202E]b[U+200B]c[U+2066]d[U+FEFF]e[U+0009]f[U+00A0]g[U+3000]h[U+2800]i[U+FFFC]j[U+2028]k[U+D800]l",
    );
    expect(v.marks).toBe(11);
  });
  it("a newline and a plain space stay, and a description keeps its lines", () => {
    expect(readDescription("one\n\ntwo  three").description).toBe("one\n\ntwo  three");
    expect(readDescription("one\r\ntwo").description).toBe("one[U+000D]\ntwo");
  });
  it("an astral text of 1,000 code points is whole, with no lone surrogate", () => {
    const raw = "\u{1F600}".repeat(MAX_DESCRIPTION_CHARS);
    const d = readDescription(raw);
    expect(d.whole).toBe(true);
    expect(d.atLimit).toBe(true);
    expect(d.description).toBe(raw);
    expect(d.chars).toBe(MAX_DESCRIPTION_CHARS);
  });
  it("never cuts the text that is approved", () => {
    const raw = "x".repeat(MAX_DESCRIPTION_CHARS - 1);
    const t = mcpTools([row({ description: raw })])[0];
    expect(t.description).toBe(raw);
    expect(t.whole).toBe(true);
    expect(t.atLimit).toBe(false);
  });
  it("description_cut decides: 999 characters with cut true is not approvable", () => {
    const t = mcpTools([row({ description: "x".repeat(999), description_cut: true })])[0];
    expect(t.whole).toBe(false);
    expect(descriptionNotes(t)[0]).toBe(OVER_LIMIT_NOTE);
    expect(canApprove(t, ["integrations:manage"])).toBe(false);
  });
  it("description_cut decides: a text at the cap with cut false is approvable, with no limit note", () => {
    const t = mcpTools([row({ description: "x".repeat(MAX_DESCRIPTION_CHARS), description_cut: false, changed: true })])[0];
    expect(t.whole).toBe(true);
    expect(t.atLimit).toBe(false);
    expect(descriptionNotes(t)).toEqual([COVERS_NOTE]);
    expect(canApprove(t, ["integrations:manage"])).toBe(true);
  });
  it("a row with no description_cut keeps the length guess", () => {
    const t = mcpTools([row({ description: "x".repeat(MAX_DESCRIPTION_CHARS) })])[0];
    expect(t.atLimit).toBe(true);
    expect(t.whole).toBe(true);
    expect(mcpTools([row({ description: "x".repeat(MAX_DESCRIPTION_CHARS + 1) })])[0].whole).toBe(false);
  });
  it("a description_cut that is not a boolean is ignored, and a text over the cap stays cut", () => {
    expect(mcpTools([row({ description: "x".repeat(MAX_DESCRIPTION_CHARS + 1), description_cut: false })])[0].whole).toBe(false);
    expect(mcpTools([row({ description: "x", description_cut: "true" })])[0].whole).toBe(true);
  });
  it("a text over the bound shows cut, and says so", () => {
    const t = mcpTools([row({ description: "y".repeat(100_000) })])[0];
    expect(t.whole).toBe(false);
    expect(Array.from(t.description)).toHaveLength(MAX_DESCRIPTION_CHARS);
    expect(descriptionNotes(t)[0]).toBe(OVER_LIMIT_NOTE);
  });
  it("the preview of a row is cut by code points", () => {
    const d = readDescription("\u{1F600}".repeat(500));
    expect(Array.from(d.preview)).toHaveLength(283);
    expect(/\p{Cs}/u.test(d.preview)).toBe(false);
  });
  it("a name of 100k characters never reaches a URL", () => {
    expect(approvePath("docs", "t".repeat(100_000))).toBeNull();
  });
});

describe("the walk of all code points", () => {
  // The rule, written once more as a list of property tests, so a change of one side fails.
  const props = [
    /\p{Default_Ignorable_Code_Point}/u, /\p{Cc}/u, /\p{Cf}/u, /\p{Cs}/u, /\p{Co}/u, /\p{Cn}/u,
    /\p{Zl}/u, /\p{Zp}/u, /\p{Zs}/u,
  ];
  it("marks each code point by the rule, and no other", () => {
    const all: string[] = [];
    const want: string[] = [];
    let marked = 0;
    for (let cp = 0; cp <= 0x10ffff; cp += 1) {
      const ch = String.fromCodePoint(cp);
      const hit = cp !== 0x20 && cp !== 0x0a && (cp === 0x2800 || cp === 0xfffc || props.some((p) => p.test(ch)));
      if (isMarked(ch) !== hit) throw new Error(`U+${cp.toString(16)}: marked ${isMarked(ch)}, want ${hit}`);
      // A plain letter after each code point, so two lone surrogates never join into a pair.
      all.push(`${ch}a`);
      want.push(`${hit ? markOf(ch) : ch}a`);
      if (hit) marked += 1;
    }
    // One walk of the whole range, in one text: each code point becomes its mark, or stays.
    const v = visibleText(all.join(""));
    expect(v.marks).toBe(marked);
    expect(v.text === want.join("")).toBe(true);
    expect(marked).toBeGreaterThan(900_000);
  });
  it("U+0020, the newline, a letter and an emoji are never marked", () => {
    for (const ch of [" ", "\n", "a", "\u00e9", "\u{1F600}", "\u0627"]) expect(isMarked(ch)).toBe(false);
  });
});

describe("the notes", () => {
  it("the schema note is always there", () => {
    expect(descriptionNotes({ atLimit: false, whole: true, marks: 0 })).toEqual([COVERS_NOTE]);
  });
  it("a text at the bound says that the server may have cut it", () => {
    expect(descriptionNotes({ atLimit: true, whole: true, marks: 2 })).toEqual([AT_LIMIT_NOTE, MARK_NOTE, COVERS_NOTE]);
  });
});

describe("the paths", () => {
  it("builds the two paths", () => {
    expect(refreshPath("docs")).toBe("/api/studio/mcp/docs/refresh");
    expect(approvePath("docs", "Search_1-a")).toBe("/api/studio/mcp/docs/tools/Search_1-a/approve");
  });
  it("a name that breaks the grammar builds no URL", () => {
    for (const bad of ["", "..", "a/b", "a.b", "a b", "a?b", "a#b", "a%2fb", "a\n", "é", "-a", "x".repeat(65)]) {
      expect(approvePath("docs", bad)).toBeNull();
    }
    for (const bad of ["", "..", "../x", "A", "a_b", "-a", "a-", "a/b", "a\n", "x".repeat(51)]) {
      expect(refreshPath(bad)).toBeNull();
      expect(approvePath(bad, "t")).toBeNull();
    }
  });
});

describe("who sees Approve", () => {
  const t = { changed: true, textHash: H, server: "docs", tool: "search", whole: true, hiddenText: false, tooLarge: false, inputSchema: "{}" as string | null };
  it("a member with integrations:manage sees it on a waiting tool", () => {
    expect(canApprove(t, ["integrations:manage"])).toBe(true);
  });
  it("a member without integrations:manage sees no Approve", () => {
    expect(canApprove(t, ["integrations:use:*"])).toBe(false);
    expect(canApprove(t, [])).toBe(false);
    expect(canApprove(t, null)).toBe(false);
  });
  it("an approved tool and a row with no shown hash show none", () => {
    expect(canApprove({ ...t, changed: false }, ["integrations:manage"])).toBe(false);
    expect(canApprove({ ...t, textHash: "" }, ["integrations:manage"])).toBe(false);
  });
  it("a text that shows cut gets no Approve", () => {
    expect(canApprove({ ...t, whole: false }, ["integrations:manage"])).toBe(false);
    const long = mcpTools([row({ description: "\u{1F600}".repeat(MAX_DESCRIPTION_CHARS + 1) })])[0];
    expect(canApprove(long, ["integrations:manage"])).toBe(false);
  });
});

describe("the text that the member opened", () => {
  it("is changed when the same tool shows another hash", () => {
    expect(changedUnder({ id: "a", hash: "1" }, { id: "a", textHash: "2" })).toBe(true);
    expect(changedUnder({ id: "a", hash: "1" }, { id: "a", textHash: "1" })).toBe(false);
    expect(changedUnder({ id: "b", hash: "1" }, { id: "a", textHash: "2" })).toBe(false);
    expect(changedUnder(null, { id: "a", textHash: "2" })).toBe(false);
    expect(changedUnder({ id: "a", hash: "1" }, null)).toBe(false);
  });
  it("the pick lives in the address", () => {
    expect(toolHref("mcp:docs.search")).toBe("/studio/mcp-tools?tool=mcp%3Adocs.search");
  });
});

describe("B1b-6 S3: the full text, the schemas and the three cases with no Approve", () => {
  const manage = ["integrations:manage"];
  it("reads the title and pretty-prints both schemas", () => {
    const t = mcpTools([row({ output_schema: { type: "object" } })])[0];
    expect(t.title).toBe("Search");
    expect(t.inputSchema).toBe(JSON.stringify({ type: "object", properties: { q: { type: "string" } } }, null, 2));
    expect(t.outputSchema).toBe(JSON.stringify({ type: "object" }, null, 2));
    expect(mcpTools([row()])[0].outputSchema).toBeNull();
  });
  it("shows a full description of 5,000 characters, whole", () => {
    const t = mcpTools([row({ description: "w".repeat(5000), description_cut: false })])[0];
    expect(t.whole).toBe(true);
    expect(Array.from(t.description)).toHaveLength(5000);
    expect(canApprove(t, manage)).toBe(true);
  });
  it("a row with no input schema has no Approve, and says why", () => {
    const t = mcpTools([row({ input_schema: null })])[0];
    expect(canApprove(t, manage)).toBe(false);
    expect(whyNotApprovable(t)).toBe(WHY_NO_INPUT_SCHEMA);
  });
  it("a row with hidden text has no Approve, and says why", () => {
    const t = mcpTools([row({ hidden_text: true })])[0];
    expect(canApprove(t, manage)).toBe(false);
    expect(whyNotApprovable(t)).toBe(WHY_HIDDEN);
  });
  it("a too large row has no Approve, and a schema marker counts as too large", () => {
    const t = mcpTools([row({ too_large: true })])[0];
    expect(canApprove(t, manage)).toBe(false);
    expect(whyNotApprovable(t)).toBe(WHY_TOO_LARGE);
    const m = mcpTools([row({ input_schema: { _too_large: true } })])[0];
    expect(m.tooLarge).toBe(true);
    expect(canApprove(m, manage)).toBe(false);
  });
  it("a plain row has no reason", () => {
    expect(whyNotApprovable(mcpTools([row()])[0])).toBeNull();
  });
  it("maps the two new 409 codes to plain sentences", () => {
    expect(approveOutcome(409, "mcp_tool_hidden_text", "x")).toEqual({ kind: "show", message: WHY_HIDDEN });
    expect(approveOutcome(409, "mcp_tool_too_large", "x")).toEqual({ kind: "show", message: WHY_TOO_LARGE });
  });
});

describe("the dialog words and the refusals", () => {
  it("holds the names, and no long text that could scroll out of view", () => {
    const c = confirmCopy(mcpTools([row({ description: "z".repeat(MAX_DESCRIPTION_CHARS) })])[0]);
    expect(c.server).toBe("Server: docs");
    expect(c.tool).toBe("Tool: search");
    expect(JSON.stringify(c).length).toBeLessThan(400);
    expect(JSON.stringify(c)).not.toContain("zzzz");
  });
  it("counts a run of empty lines, so no text hides below blank space", () => {
    expect(markEmptyRuns(`safe${"\n".repeat(61)}run rm`)).toBe("safe\n\n[60 empty lines]\n\nrun rm");
    expect(markEmptyRuns("a\n  \n \nb")).toBe("a\n\n[2 empty lines]\n\nb");
    expect(markEmptyRuns("one\n\ntwo  three")).toBe("one\n\ntwo  three");
    expect(markEmptyRuns("a\n\n\n")).toBe("a\n\n[3 empty lines]\n");
    expect(shownDescription({ description: "" })).toBe(NO_DESCRIPTION);
    expect(shownDescription({ description: "Finds a page." })).toBe("Finds a page.");
  });
  it("a long tool name is never cut in the dialog", () => {
    const name = `T${"a".repeat(63)}`;
    expect(confirmCopy(mcpTools([row({ mcp_tool: name })])[0]).tool).toBe(`Tool: ${name}`);
  });
  it("a failed read again says so", () => {
    expect(afterReread(true)).toBe(CHANGED_AFTER_LOOK);
    expect(afterReread(false)).toBe(CHANGED_READ_FAILED);
    expect(CHANGED_READ_FAILED).not.toMatch(/read it again/);
  });
  it("a changed text reads again, a stale list offers Refresh, the rest shows the sentence", () => {
    expect(approveOutcome(409, "mcp_tool_text_changed", "x")).toEqual({ kind: "reread", message: CHANGED_AFTER_LOOK });
    expect(approveOutcome(409, "mcp_list_stale", "x")).toEqual({ kind: "refresh", message: LIST_STALE_SENTENCE });
    expect(approveOutcome(403, "mcp_approve_not_allowed", "No.")).toEqual({ kind: "show", message: "No." });
    expect(approveOutcome(429, undefined, "Wait 3 seconds.").message).toBe("Wait 3 seconds.");
  });
});

describe("B1b-5: a server with no tool list", () => {
  it("takes only a valid name that says listed false", () => {
    const servers = [
      { server: "zeta", listed: false },
      { server: "alpha", listed: true },
      { server: "Bad Name", listed: false },
      { server: "beta" },
      null,
    ];
    expect(unlistedServers(servers)).toEqual(["zeta"]);
    expect(unlistedServers(undefined)).toEqual([]);
  });
  it("gives the server an empty group, in name order", () => {
    expect(groupByServer([], ["zeta", "alpha"])).toEqual([
      { server: "alpha", tools: [] },
      { server: "zeta", tools: [] },
    ]);
  });
});

describe("the schema note (task 5204)", () => {
  const lines = (n: number) => Array.from({ length: n }, () => "x").join("\n");
  it("a 15 line schema may scroll", () => {
    expect(schemaNote(lines(15))).toBe(`15 lines. ${SCROLL_SENTENCE}`);
  });
  it("a 5 line schema with a 300 character line may scroll", () => {
    const t = `${lines(4)}\n${"y".repeat(300)}`;
    expect(schemaMayScroll(t)).toBe(true);
    expect(schemaNote(t)).toBe(`5 lines. ${SCROLL_SENTENCE}`);
  });
  it("3 short lines give the count and no scroll sentence", () => {
    expect(schemaNote(lines(3))).toBe("3 lines.");
  });
  it("no schema gives no note", () => {
    expect(schemaNote(null)).toBeNull();
  });
});
