// The page of /studio/mcp-tools (B1b-4) is read as source, as the other studio page fences do.
// R7 mutations, each run once:
//  - draw the description with dangerouslySetInnerHTML -> "draws text only" fails.
//  - pass a recomputed hash to approveTool             -> "sends the hash the row showed" fails.
//  - drop the `canApprove` check on the button         -> "the Approve button is behind canApprove" fails.
//  - put the description back into the dialog           -> "the confirm dialog holds the names and no long text" fails.
//  - put an Approve button on a row of the list         -> "only the detail holds Approve" fails.
//  - set the reread sentence with no read result       -> "the reread sentence follows the read" fails.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const src = readFileSync(join(__dirname, "page.tsx"), "utf-8");

describe("/studio/mcp-tools page", () => {
  it("draws text only", () => {
    expect(src).not.toMatch(/dangerouslySetInnerHTML|innerHTML|react-markdown|from "marked"/i);
  });
  it("sends the hash the row showed", () => {
    expect(src).toMatch(/approveTool\(tool\.server, tool\.tool, tool\.textHash\)/);
    expect(src).not.toMatch(/crypto|subtle|sha256|createHash/i);
  });
  it("the Approve button is behind canApprove with the member's capabilities", () => {
    expect(src).toMatch(/mayApprove=\{canApprove\(row, access\.capabilities\)\}/);
  });
  it("only the detail holds Approve, and no row of the list does", () => {
    const list = src.slice(src.indexOf("{g.tools.map("), src.indexOf("<div ref={detailRef}"));
    expect(list).not.toMatch(/setAsking|Approve</);
    expect(src.match(/setAsking\(row\)/g)).toHaveLength(1);
  });
  it("a row is a link that wraps, never a Button that cannot", () => {
    const list = src.slice(src.indexOf("{g.tools.map("), src.indexOf("<div ref={detailRef}"));
    expect(list).toMatch(/<Link[\s\S]*href=\{toolHref\(t\.id\)\}/);
    expect(list).not.toMatch(/<Button|whitespace-nowrap/);
  });
  it("binds Approve to the text that the member opened", () => {
    expect(src).toMatch(/if \(row && seen\?\.id !== row\.id\) setSeen\(\{ id: row\.id, hash: row\.textHash \}\);/);
    expect(src).toMatch(/changed=\{changed\}/);
    expect(src).toMatch(/waiting=\{reading \|\| busy \|\| refreshing !== null\}/);
    // A read again never moves the text that was opened: only a new pick and the member do.
    expect(src.match(/setSeen\(/g)).toHaveLength(2);
    expect(src).toMatch(/key=\{`\$\{row\.id\}:\$\{row\.textHash\}`\}/);
  });
  it("keeps Approve off until the read after a refresh ends", () => {
    const fn = src.slice(src.indexOf("async function refresh("), src.indexOf("async function confirm("));
    expect(fn.indexOf("await read();")).toBeLessThan(fn.indexOf("setRefreshing(null);"));
  });
  it("the confirm dialog holds the names and no long text", () => {
    const dialog = src.slice(src.indexOf("<ConfirmDialog"), src.indexOf("</ConfirmDialog>"));
    expect(dialog).toMatch(/copy\.server/);
    expect(dialog).toMatch(/copy\.tool/);
    expect(dialog).not.toMatch(/description|Description|overflow-y-auto|max-h-/);
    expect(dialog).not.toMatch(/subject=/);
  });
  it("the reread sentence follows the read", () => {
    expect(src).toMatch(/setRefusal\(afterReread\(await read\(\)\)\)/);
  });
  it("builds no control, colour or px value", () => {
    expect(src).not.toMatch(/<button|<select|<input|#[0-9a-fA-F]{3,6}\b|\d+px/);
  });
});
