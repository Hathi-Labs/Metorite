// WS-17 EM-T6h (task 6919): the Hard resync in the mailbox menu.
//
// Spec: `project-docs/specs/email_app_master_plan.md` §10.4.7. The words of the
// confirm come from the gateway, so this file checks that the dialog shows them
// as they are, and that nothing else lets the member say yes. vitest runs in
// the node environment, and a `Modal` portal draws nothing there.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

import { hardResyncFailure, hardResyncWords } from "../components/HardResyncDialog";
import { getHardResyncPlan, hardResyncAccount } from "./api";

const LINES = ["This deletes the stored mail since 27 June 2026.", "Your drafts stay."];

describe("the words of the confirm", () => {
  it("shows each line of the gateway, and only then the member can say yes", () => {
    expect(hardResyncWords({ allowed: true, reason: null, lines: LINES }, null)).toEqual({
      body: LINES.join("\n\n"), canConfirm: true });
  });
  it.each([
    ["a refused mailbox", { allowed: false, reason: "Sync is off.", lines: LINES }, "Sync is off."],
    ["an answer with no lines", { allowed: true, reason: null, lines: [] }, null],
    ["a read that failed", null, "The connection dropped."],
    ["a read that still runs", null, null],
  ])("keeps the button off for %s", (_case, plan, failure) => {
    const words = hardResyncWords(plan, failure);
    expect(words.canConfirm).toBe(false);
    expect(words.body).not.toBe("");
  });
});

// The gateway goes on after the browser lost the answer, so the act can still
// delete. The words then never say that nothing ran.
describe("an act with no clear answer", () => {
  const LATE = "It can still run. Look at the mailbox before you try again.";
  afterEach(() => vi.unstubAllGlobals());
  it.each([
    ["a 502 of the proxy", async () => new Response(JSON.stringify({ error: "TimeoutError" }), { status: 502 }), LATE, true],
    ["a 500 with words", async () => new Response(JSON.stringify({ detail: "Oops" }), { status: 500 }), LATE, true],
    ["a lost connection", async () => { throw new TypeError("Failed to fetch"); }, LATE, true],
    ["a refusal", async () => new Response(JSON.stringify({ detail: "Sync is off." }), { status: 409 }), "Sync is off.", false],
  ])("%s", async (_case, answer, message, unclear) => {
    vi.stubGlobal("fetch", answer);
    const failed = await hardResyncAccount("a1").then(() => null, (e: unknown) => hardResyncFailure(e));
    expect(failed).toEqual({ message, unclear });
  });
  it("turns the button off, so the member does not send it again", () => {
    const words = hardResyncWords({ allowed: true, reason: null, lines: LINES }, LATE, true);
    expect(words.canConfirm).toBe(false);
    expect(words.body).not.toContain(LINES[0]);
  });
  it("the page then reads the mailbox and the list again", () => {
    const read = (f: string) => readFileSync(join(__dirname, "..", "components", f), { encoding: "utf-8" });
    expect(read("HardResyncDialog.tsx")).toContain("if (failed.unclear) onUnclear();");
    expect(read("MailboxActions.tsx")).toContain("onUnclear={readAgain}");
    expect(read("MailboxActions.tsx")).toMatch(/const readAgain = \(\) => \{[^}]*refreshAccounts\(\)[^}]*fetchEmails\(\)/);
  });
});

describe("the calls", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("reads the plan, posts once, and gives the reason of a refusal", async () => {
    const calls: string[] = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      calls.push(`${init?.method ?? "GET"} ${url}`);
      return init?.method === "POST"
        ? new Response(JSON.stringify({ detail: "Nothing was deleted." }), { status: 409 })
        : new Response(JSON.stringify({ allowed: true, reason: null, lines: LINES }));
    });
    expect((await getHardResyncPlan("a1")).lines).toEqual(LINES);
    await expect(hardResyncAccount("a1")).rejects.toThrow("Nothing was deleted.");
    expect(calls).toEqual([
      "GET /api/email/accounts/a1/hard-resync",
      "POST /api/email/accounts/a1/resync?purge=true",
    ]);
  });
});

it("the menu asks through the kit's confirm, never the box of the browser", () => {
  const read = (f: string) => readFileSync(join(__dirname, "..", "components", f), { encoding: "utf-8" });
  expect(read("MailboxActions.tsx")).toContain("<HardResyncDialog");
  expect(read("MailboxActions.tsx")).not.toMatch(/\bconfirm\(/);
  expect(read("HardResyncDialog.tsx")).toContain("@/components/ui/ConfirmDialog");
});
