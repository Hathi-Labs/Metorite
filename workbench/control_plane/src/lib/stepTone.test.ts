/**
 * Task 6982: a failed step is red only when its work did not get done.
 *
 * Mutation 1: let `sameWork` skip the arguments of an act. "another person" turns red.
 * Mutation 2: drop the `startedAt` check. "side by side" turns red.
 * Mutation 3: give `open` also after the run. "the turn ended" turns red.
 * Mutation 4: drop the check for an act with no arguments. "no arguments" turns red.
 * Mutation 5: count every failed step in the header. "the header" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { ToolEvent } from "@/components/MarkdownMessage";
import ThinkingContainer, { TrailStartsOpen } from "@/components/ThinkingContainer";
import { failedTones, undoneSteps, undoneWords, receiptCalls } from "@/lib/stepTone";

let n = 0;
function call(name: string, status: ToolEvent["status"], args: Record<string, unknown> = {}, more: Partial<ToolEvent> = {}): ToolEvent {
  n += 1;
  return { id: `c${n}`, name, args, status, startedAt: n * 1000, endedAt: n * 1000 + 500, ...more };
}
const tone = (calls: ToolEvent[], active = false) => failedTones(calls, active).get(calls[0].id);

describe("failedTones", () => {
  it("a read that worked on the next try is retried, also with new search words", () => {
    expect(tone([call("list_leads", "error", { page: 1 }), call("list_leads", "done", { page: 2 })])).toBe("retried");
    expect(tone([call("web_search", "error", { query: "a" }), call("web_search", "done", { query: "b" })])).toBe("retried");
  });

  it("a read of another thing is no retry", () => {
    expect(tone([call("read_file", "error", { path: "a.csv" }), call("read_file", "done", { path: "b.csv" })])).toBeUndefined();
    expect(tone([call("read_thread", "error", { thread_id: "1" }), call("read_thread", "done", { thread_id: "2" })])).toBeUndefined();
  });

  it("an act is retried only with the same arguments, so another person keeps it red", () => {
    const to = (who: string) => ({ to: who, body: "Hello" });
    expect(tone([call("send_email", "error", to("a@example.com")), call("send_email", "done", to("b@example.com"))])).toBeUndefined();
    expect(tone([call("send_email", "error", to("a@example.com")), call("send_email", "done", { body: "Hello", to: "a@example.com" })])).toBe("retried");
  });

  it("an act with no arguments in the stream stays red", () => {
    expect(tone([call("send_email", "error"), call("send_email", "done")])).toBeUndefined();
  });

  it("two calls that ran side by side are two pieces of work", () => {
    const first = call("list_leads", "error", {}, { startedAt: 10, endedAt: 50 });
    expect(tone([first, call("list_leads", "done", {}, { startedAt: 20, endedAt: 60 })])).toBeUndefined();
  });

  it("a tool of another server is another tool", () => {
    const books = { server: "books", label: "Books" };
    const crm = { server: "crm", label: "CRM" };
    expect(tone([call("lookup", "error", { id: 1 }, { mcp: books }), call("lookup", "done", { id: 1 }, { mcp: crm })])).toBeUndefined();
    expect(tone([call("lookup", "error", { id: 1 }, { mcp: books }), call("lookup", "done", { id: 1 }, { mcp: books })])).toBe("retried");
  });

  it("a second failure is no retry, and a call before the failure does not count", () => {
    expect(tone([call("list_leads", "error"), call("list_leads", "error")])).toBeUndefined();
    const ok = call("list_leads", "done");
    const bad = call("list_leads", "error");
    expect(failedTones([ok, bad], false).size).toBe(0);
  });

  it("while the turn runs a failure is open, and red when the turn ended", () => {
    const calls = [call("list_leads", "error")];
    expect(tone(calls, true)).toBe("open");
    expect(tone(calls, false)).toBeUndefined();
  });

  it("a script that failed is replaced by a later script that worked", () => {
    const bad = call("compute_run", "error", { code: "1/0" });
    expect(tone([bad, call("compute_run", "done", { code: "print(1)" })])).toBe("retried");
  });
});

describe("receiptCalls", () => {
  it("drops the receipt of a try that a later call replaced, and keeps each other one", () => {
    const args = { title: "Call Lutz" };
    const first = call("create_task", "error", args);
    const again = call("create_task", "done", args);
    const other = call("create_task", "error", { title: "Send the offer" });
    expect(receiptCalls([first, again, other], false)).toEqual([again, other]);
    const same = [again, other];
    expect(receiptCalls(same, false)).toBe(same);
    // While the turn is live, no failure draws a receipt yet.
    expect(receiptCalls([first, other], true)).toEqual([]);
  });
});

describe("the trail", () => {
  const draw = (toolEvents: ToolEvent[], isActive = false) => renderToStaticMarkup(
    createElement(TrailStartsOpen.Provider, { value: true },
      createElement(ThinkingContainer, { toolEvents, progressLines: [], isActive })),
  );

  it("the header counts only the work that did not get done", () => {
    const calls = [call("list_leads", "error"), call("list_leads", "done"), call("send_email", "error", { to: "a@example.com" })];
    expect(undoneSteps(calls, failedTones(calls, false))).toBe(1);
    expect(undoneWords(1)).toBe("1 step didn't work");
    expect(undoneWords(2)).toBe("2 steps didn't work");
    expect(draw(calls)).toContain("1 step didn&#x27;t work");
  });

  it("a retried step has no red at all, and says what happened", () => {
    const html = draw([call("list_leads", "error"), call("list_leads", "done")]);
    expect(html).not.toContain("text-destructive");
    expect(html).not.toContain("data-trail-undone");
    expect(html).toContain("tried again");
  });

  it("a failure of a running turn is calm, and it still says that it did not work", () => {
    const html = draw([call("list_leads", "error")], true);
    expect(html).not.toContain("text-destructive");
    expect(html).toContain("didn&#x27;t work");
  });

  it("a failure of a finished turn stays red in the row and in the header", () => {
    const html = draw([call("send_email", "error", { to: "a@example.com" })]);
    expect(html).toContain('data-failed-tone="red"');
    expect(html).toContain("data-trail-undone");
  });
});
