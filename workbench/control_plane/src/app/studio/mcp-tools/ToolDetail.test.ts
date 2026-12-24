// The detail of one tool on /studio/mcp-tools (B1b-4). The runner has no DOM, so it renders to a string.
// R7 mutations:
//  - draw Approve above the text            -> "Approve sits below the whole text" fails.
//  - give the text a max height             -> "draws the whole text with no scroll box of its own" fails.
//  - draw the description without shownDescription -> "counts the empty lines" fails.
//  - ignore mayApprove                      -> "draws no Approve for a member who may not" fails.
//  - draw Approve while `changed`           -> "withdraws Approve when the text changed" fails.
//  - drop whyNotApprovable from canApprove       -> the three "draws no Approve" tests fail.
//  - give the schema box no max height           -> "a schema scrolls inside a bounded box" fails.
//  - drop the long-line rule of schemaMayScroll    -> "a short schema with a very long line" fails.
//  - drop the row-count rule of schemaMayScroll  -> "a 15 line schema" fails.
//  - drop the always-on count                    -> "a short schema shows its count" fails.
//  - ignore `waiting`                       -> "turns Approve off while the page reads" fails.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { CHANGED_UNDER, COVERS_NOTE, MAX_DESCRIPTION_CHARS, WHY_HIDDEN, WHY_NO_INPUT_SCHEMA, WHY_TOO_LARGE, SCROLL_SENTENCE, scrollNote, SHOW_NEW, WAIT_TO_APPROVE, mcpTools } from "@/lib/studio/mcpToolsModel";

import { ToolDetail } from "./ToolDetail";

const tool = (description: string, more: Record<string, unknown> = {}) => mcpTools([{
  source: "mcp", server: "docs", mcp_tool: "search", class: "A", changed: true, text_hash: "a".repeat(64),
  description, hints: { readOnlyHint: true }, tool_title: "Search pages",
  input_schema: { type: "object", properties: { q: { type: "string" } } }, output_schema: { type: "object" }, ...more,
}])[0];
const draw = (description: string, mayApprove = true, more: { changed?: boolean; waiting?: boolean } = {}, row: Record<string, unknown> = {}) =>
  renderToStaticMarkup(createElement(ToolDetail, {
    tool: tool(description, row), mayApprove, changed: false, waiting: false,
    onApprove: () => undefined, onShowNew: () => undefined, ...more,
  }));
const END = "THE LAST WORDS";
const long = `${"word ".repeat(150)}${END}`.slice(-MAX_DESCRIPTION_CHARS);

describe("ToolDetail", () => {
  it("draws the whole text with no scroll box of its own", () => {
    const html = draw(long);
    expect(html).toContain(END);
    const pre = /<pre[^>]*class="([^"]*)"/.exec(html)?.[1] ?? "";
    expect(pre).toContain("whitespace-pre-wrap");
    expect(pre).not.toMatch(/max-h-|overflow-y|overflow-auto|line-clamp|truncate/);
  });
  it("Approve sits below the whole text, the hints and the notes", () => {
    const html = draw(long);
    const approve = html.indexOf(">Approve</button>");
    expect(approve).toBeGreaterThan(html.indexOf(END));
    expect(approve).toBeGreaterThan(html.indexOf("Read only: yes"));
    expect(approve).toBeGreaterThan(html.indexOf(COVERS_NOTE.slice(0, 30)));
  });
  it("counts the empty lines, so nothing hides below blank space", () => {
    expect(draw(`safe${"\n".repeat(61)}then this`)).toContain("[60 empty lines]");
  });
  it("draws no Approve for a member who may not", () => {
    expect(draw("x", false)).not.toContain(">Approve</button>");
  });
  it("withdraws Approve when the text changed under the member, and says so at the top", () => {
    const html = draw(long, true, { changed: true });
    expect(html).not.toContain(">Approve</button>");
    expect(html.indexOf(CHANGED_UNDER.slice(0, 30))).toBeLessThan(html.indexOf(END));
    expect(html).toContain(SHOW_NEW);
  });
  it("turns Approve off while the page reads", () => {
    const html = draw("x", true, { waiting: true });
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>(?:<svg.*?<\/svg>)?Approve<\/button>/);
    expect(html).toContain(WAIT_TO_APPROVE.slice(0, 20));
  });
  it("shows the title and both schemas, and drops the note that the schema is not covered", () => {
    const html = draw("x");
    expect(html).toContain("Search pages");
    expect(html).toContain("The input schema");
    expect(html).toContain("&quot;properties&quot;");
    expect(html).toContain("The output schema");
    expect(html).not.toContain("does not cover");
    expect(html).toContain(COVERS_NOTE);
  });
  it("a schema scrolls inside a bounded box, and the description never does", () => {
    const html = draw("x");
    const box = /<pre[^>]*aria-label="The input schema"[^>]*class="([^"]*)"|<pre[^>]*class="([^"]*)"[^>]*aria-label="The input schema"/.exec(html);
    expect(box?.[1] ?? box?.[2]).toMatch(/max-h-64.*overflow-auto|overflow-auto.*max-h-64/);
  });
  it("draws no Approve with no input schema, and says why", () => {
    const html = draw("x", true, {}, { input_schema: null });
    expect(html).not.toContain(">Approve</button>");
    expect(html).toContain(WHY_NO_INPUT_SCHEMA);
  });
  it("draws no Approve for hidden text, and says why", () => {
    const html = draw("x", true, {}, { hidden_text: true });
    expect(html).not.toContain(">Approve</button>");
    expect(html).toContain(WHY_HIDDEN);
  });
  it("draws no Approve for a too large tool, and says why", () => {
    const html = draw("x", true, {}, { too_large: true });
    expect(html).not.toContain(">Approve</button>");
    expect(html).toContain(WHY_TOO_LARGE);
  });
  it("a long schema shows the line count note", () => {
    const props: Record<string, unknown> = {};
    for (let i = 0; i < 30; i++) props[`p${i}`] = { type: "string" };
    const schema = { type: "object", properties: props };
    const n = JSON.stringify(schema, null, 2).split("\n").length;
    expect(draw("x", true, {}, { input_schema: schema })).toContain(scrollNote(n));
  });
  it("a 15 line schema shows the scroll sentence", () => {
    const schema = { a: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11] };
    expect(JSON.stringify(schema, null, 2).split("\n").length).toBe(15);
    expect(draw("x", true, {}, { input_schema: schema })).toContain(`15 lines. ${SCROLL_SENTENCE}`);
  });
  it("a short schema with a very long line shows the scroll sentence", () => {
    const schema = { type: "object", description: "w".repeat(300), properties: { q: { type: "string" } } };
    const n = JSON.stringify(schema, null, 2).split("\n").length;
    expect(n).toBeLessThan(10);
    expect(draw("x", true, {}, { input_schema: schema })).toContain(scrollNote(n, true));
  });
  it("a short schema shows its count and no scroll sentence", () => {
    const html = draw("x", true, {}, { input_schema: { a: 1, b: 2 } });
    expect(html).toContain("4 lines.");
    expect(html).not.toContain(SCROLL_SENTENCE);
  });
  it("the title keeps its white space, and an empty title reads as no title", () => {
    expect(draw("x", true, {}, { tool_title: "a  b" })).toMatch(/whitespace-pre-wrap[^>]*>a  b</);
    expect(draw("x", true, {}, { tool_title: "" })).toContain("The tool has no title.");
    expect(draw("x", true, {}, { tool_title: null })).toContain("The tool has no title.");
  });
  it("draws markup as text", () => {
    expect(draw('<img src=x onerror="a">')).toContain("&lt;img src=x");
  });
});
