// The detail of one tool on /studio/mcp-tools (B1b-4). The runner has no DOM, so it renders to a string.
// R7 mutations:
//  - draw Approve above the text            -> "Approve sits below the whole text" fails.
//  - give the text a max height             -> "draws the whole text with no scroll box of its own" fails.
//  - draw the description without shownDescription -> "counts the empty lines" fails.
//  - ignore mayApprove                      -> "draws no Approve for a member who may not" fails.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { MAX_DESCRIPTION_CHARS, SCHEMA_NOTE, mcpTools } from "@/lib/studio/mcpToolsModel";

import { ToolDetail } from "./ToolDetail";

const tool = (description: string) => mcpTools([{
  source: "mcp", server: "docs", mcp_tool: "search", class: "A", changed: true, text_hash: "a".repeat(64),
  description, hints: { readOnlyHint: true },
}])[0];
const draw = (description: string, mayApprove = true) =>
  renderToStaticMarkup(createElement(ToolDetail, { tool: tool(description), mayApprove, onApprove: () => undefined }));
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
    expect(approve).toBeGreaterThan(html.indexOf(SCHEMA_NOTE.slice(0, 30)));
  });
  it("counts the empty lines, so nothing hides below blank space", () => {
    expect(draw(`safe${"\n".repeat(61)}then this`)).toContain("[60 empty lines]");
  });
  it("draws no Approve for a member who may not", () => {
    expect(draw("x", false)).not.toContain(">Approve</button>");
  });
  it("draws markup as text", () => {
    expect(draw('<img src=x onerror="a">')).toContain("&lt;img src=x");
  });
});
