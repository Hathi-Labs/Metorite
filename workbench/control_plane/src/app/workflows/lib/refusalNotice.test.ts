/**
 * WS-STU I1b (task 3204). A refused rollback or enable shows plain sentences.
 *
 * The gateway refuses with 422 `graph_invalid` and issues such as
 * `needs_connection`. `ApiError.message` is the JSON of that detail, so a
 * handler that shows `e.message` shows raw JSON. Fence: `onRollback` and
 * `onEnable` show `refusalNotice(e)`, and neither puts the issues on the draft
 * canvas, because the issues belong to the version that the route makes live.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { ApiError } from "./api";
import { refusalNotice } from "./refusalNotice";

const PAGE = readFileSync(join(__dirname, "../../studio/workflows/[id]/page.tsx"), "utf-8");

const ROLLBACK_TEXT =
  "This workflow names a connection that you do not have: `mcp:tally`. It cannot go back " +
  "to this version until that connection exists.";
const ENABLE_TEXT =
  "The member who published this version cannot use the connection `mcp:tally`. Publish " +
  "this workflow again from an account that can use it.";

function refused(message: string): ApiError {
  return new ApiError(
    { error: "graph_invalid", issues: [{ code: "needs_connection", message, node_id: "start" }] },
    422,
  );
}

/** The catch block of one handler of the page. */
function catchOf(handler: string): string {
  const at = PAGE.indexOf(`const ${handler} = useCallback(`);
  expect(at).toBeGreaterThan(0);
  const block = PAGE.slice(at, PAGE.indexOf("useCallback(", at + 20));
  return block.slice(block.indexOf("} catch (e) {"), block.indexOf("} finally {"));
}

describe("a refused rollback or enable shows plain sentences", () => {
  it("rollback: the notice is the sentence, never JSON", () => {
    const notice = refusalNotice(refused(ROLLBACK_TEXT));
    expect(notice).toBe(ROLLBACK_TEXT);
    expect(notice).not.toMatch(/[{}]|graph_invalid|needs_connection/);
  });

  it("enable: the notice is the sentence, never JSON", () => {
    const notice = refusalNotice(refused(ENABLE_TEXT));
    expect(notice).toBe(ENABLE_TEXT);
    expect(notice).not.toMatch(/[{}]|graph_invalid|needs_connection/);
  });

  it("joins two issues, and keeps the message of each other error", () => {
    const two = new ApiError({ issues: [{ code: "a", message: "One." }, { code: "b", message: "Two." }] }, 422);
    expect(refusalNotice(two)).toBe("One. Two.");
    expect(refusalNotice(new ApiError("v3 is already the live version", 409))).toBe(
      "v3 is already the live version",
    );
    expect(refusalNotice(new Error("offline"))).toBe("offline");
  });

  it("skips an issue that is null or has no message, and never throws", () => {
    const odd = new ApiError(
      { issues: [null, { code: "a" }, { code: "b", message: 7 }, { code: "c", message: "Kept." }] },
      422,
    );
    expect(refusalNotice(odd)).toBe("Kept.");
    const none = new ApiError({ issues: [null, {}] }, 422);
    expect(() => refusalNotice(none)).not.toThrow();
  });

  it.each(["onRollback", "onEnable"])("%s puts the full sentence on the refusal line, not the canvas", (h) => {
    const block = catchOf(h);
    expect(block).toContain("setRefusal(refusalNotice(e))");
    expect(block).not.toContain("setNotice(");
    expect(block).not.toContain("applyIssues");
    expect(block).not.toContain("e.message");
  });

  it("shows the refusal in full, never in the truncated top-bar span", () => {
    // The top bar span truncates, so it may only ever show `notice`.
    const span = PAGE.slice(PAGE.indexOf("max-w-64 truncate"), PAGE.indexOf("</span>", PAGE.indexOf("max-w-64 truncate")));
    expect(span).toContain("{notice}");
    expect(span).not.toContain("refusal");
    // The notice line wraps (break-words), shows at each width when a refusal is set, and shows it.
    const at = PAGE.indexOf("{(refusal || (phone && notice)) && (");
    expect(at).toBeGreaterThan(0);
    const line = PAGE.slice(at);
    const p = line.slice(0, line.indexOf("</p>"));
    expect(p).toContain("break-words");
    expect(p).not.toContain("truncate");
    expect(p).toContain("{refusal ?? notice}");
  });

  it("the refusal line is hidden at no breakpoint, and uses the error colour of a refused save", () => {
    const at = PAGE.indexOf("{(refusal || (phone && notice)) && (");
    const p = PAGE.slice(at, PAGE.indexOf("</p>", at));
    const cls = p.slice(p.indexOf("className="), p.indexOf(">", p.indexOf("className=")));
    expect(cls.length).toBeGreaterThan(10);
    // No `hidden` class of any breakpoint (`hidden`, `md:hidden`, `sm:hidden`, ...).
    expect(cls).not.toMatch(/(^|[\s"`{:])hidden\b/);
    // The colour of a refused save (TriggerPanel `error`), and no new colour.
    expect(cls).toContain('refusal ? "text-destructive" : "text-muted-foreground"');
  });

  it("each action that clears the notice clears the refusal too", () => {
    const clears = PAGE.split("setNotice(null);").length - 1;
    expect(clears).toBeGreaterThanOrEqual(7);
    const parts = PAGE.split("setNotice(null);").slice(1);
    for (const after of parts) {
      expect(after.slice(0, 120)).toContain("setRefusal(null);");
    }
  });

  it.each([
    ["save", "const save = useCallback("],
    ["onValidate", "const onValidate = useCallback("],
    ["onTest", "const onTest = useCallback("],
  ])("%s clears a stale refusal before it sets a notice", (_name, head) => {
    const at = PAGE.indexOf(head);
    expect(at).toBeGreaterThan(0);
    const start = PAGE.slice(at, at + 400);
    expect(start).toContain("setRefusal(null);");
  });

  it("a new workflow id mounts a new editor, so no refusal carries over", () => {
    expect(PAGE).toContain("<EditorInner key={id} id={id} />");
  });
});
