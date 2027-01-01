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
import ThinkingContainer, { ToolStepRow, TrailStartsOpen } from "@/components/ThinkingContainer";
import { CardWaitsContext, StepsOpenContext } from "@/lib/cardWaits";
import { failedTones, undoneSteps, undoneWords, receiptCalls } from "@/lib/stepTone";

let n = 0;
function call(name: string, status: ToolEvent["status"], args: Record<string, unknown> = {}, more: Partial<ToolEvent> = {}): ToolEvent {
  n += 1;
  return { id: `c${n}`, name, args, status, startedAt: n * 1000, endedAt: n * 1000 + 500, ...more };
}
const tone = (calls: ToolEvent[], active = false) => failedTones(calls, active).get(calls[0].id);

describe("failedTones", () => {
  it("a read that worked on the next try is retried, also with more search words", () => {
    expect(tone([call("list_leads", "error", { limit: 500 }), call("list_leads", "done", { limit: 50 })])).toBe("retried");
    expect(tone([call("web_search", "error", { query: "Lutz" }), call("web_search", "done", { query: "Lutz orders" })])).toBe("retried");
  });

  it("a read of another thing is no retry", () => {
    expect(tone([call("read_file", "error", { path: "a.csv" }), call("read_file", "done", { path: "b.csv" })])).toBeUndefined();
    expect(tone([call("read_thread", "error", { thread_id: "1" }), call("read_thread", "done", { thread_id: "2" })])).toBeUndefined();
  });

  it("another search, and another page, are no retry", () => {
    expect(tone([call("web_search", "error", { query: "Lutz price" }), call("web_search", "done", { query: "Schmidt price" })])).toBeUndefined();
    expect(tone([call("list_leads", "error", { page: 2 }), call("list_leads", "done", { page: 3 })])).toBeUndefined();
  });

  it("a write of a connected tool is no search, also when the saved row lost its server", () => {
    const sql = (who: string) => ({ query: `INSERT ${who}` });
    expect(tone([call("sqlite_write_query", "error", { query: "INSERT" }), call("sqlite_write_query", "done", sql("Schmidt"))])).toBeUndefined();
    const mcp = { server: "s", label: "S" };
    expect(tone([call("search_rows", "error", { query: "a" }, { mcp }), call("search_rows", "done", { query: "a b" }, { mcp })])).toBeUndefined();
    expect(tone([call("find_and_replace", "error", { query: "a" }), call("find_and_replace", "done", { query: "a b" })])).toBeUndefined();
  });

  it("a step with a time and a step with none have no order, so they are no retry", () => {
    const none = { startedAt: undefined, endedAt: undefined };
    const args = { to: "a@example.com" };
    expect(tone([call("send_email", "error", args), call("send_email", "done", args, none)])).toBeUndefined();
  });

  it("steps with no time need the same arguments", () => {
    const none = { startedAt: undefined, endedAt: undefined };
    expect(tone([call("web_search", "error", { query: "Lutz" }, none), call("web_search", "done", { query: "Lutz orders" }, none)])).toBeUndefined();
    expect(tone([call("web_search", "error", { query: "Lutz" }, none), call("web_search", "done", { query: "Lutz" }, none)])).toBe("retried");
  });

  it("a later call that did nothing, or not all, is no retry", () => {
    const args = { rows: ["a", "b"] };
    for (const result of ["Declined: the member said no.", "Parked: the card waits.", "Cancelled — nothing was created.", "unknown: row 1 may or may not exist", "task_id: 1\nstopped: row 2"]) {
      expect(tone([call("create_tasks", "error", args), call("create_tasks", "done", args, { result })]), result).toBeUndefined();
    }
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

  it("a script is replaced by its repair, and not by another script", () => {
    const code = "rows = read('a')\nprint(rows.total)";
    const bad = call("compute_run", "error", { code, inputs: ["tr_1"] });
    const fixed = code.replace("total", "amount");
    expect(tone([bad, call("compute_run", "done", { code: fixed, inputs: ["tr_1"] })])).toBe("retried");
    expect(tone([bad, call("compute_run", "done", { code: fixed, inputs: ["tr_2"] })])).toBeUndefined();
    expect(tone([bad, call("compute_run", "done", { code: "import math", inputs: ["tr_1"] })])).toBeUndefined();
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

  const handOff = (status: "done" | "running") => call("delegate_to_agent", status, { agent: "email-assistant" }, {
    subAgentName: "email-assistant",
    subAgentTools: [call("send_email", "error", { to: "a@example.com" })],
  } as Partial<ToolEvent>);

  it("a failed step of a hand-off is calm until the turn ends, also when the hand-off ended", () => {
    expect(draw([handOff("running")], true)).not.toContain('data-failed-tone="red"');
    expect(draw([handOff("running")], true)).toContain('data-failed-tone="open"');
    const row = (live: boolean) => renderToStaticMarkup(createElement(StepsOpenContext.Provider, { value: live },
      createElement(ToolStepRow, { event: handOff("done"), open: true })));
    expect(row(true)).toContain('data-failed-tone="open"');
    expect(row(false)).toContain('data-failed-tone="red"');
  });

  it("a refusal that is red in its row counts in the header", () => {
    const html = draw([call("send_email", "done", { to: "a@example.com" }, { result: "Refused: no access." })]);
    expect(html).toContain('data-failed-tone="red"');
    expect(html).toContain("1 step didn&#x27;t work");
  });

  it("while a card waits on the member, a failure of a running turn is red", () => {
    const events = [call("send_email", "error", { to: "a@example.com" })];
    const html = renderToStaticMarkup(createElement(CardWaitsContext.Provider, { value: true },
      createElement(ThinkingContainer, { toolEvents: events, progressLines: [], isActive: true })));
    expect(html).toContain("data-trail-undone");
  });

  it("a failure of a finished turn stays red in the row and in the header", () => {
    const html = draw([call("send_email", "error", { to: "a@example.com" })]);
    expect(html).toContain('data-failed-tone="red"');
    expect(html).toContain("data-trail-undone");
  });
});
