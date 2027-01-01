// The client of the approval routes (J2b-4b). Mutation: change a path or a verb
// in approvalsApi.ts and the matching test fails.
import { afterEach, describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";

import { approveAccount, approveRow, approveVersion, listApprovals, readToolVersion, refusalOf, rejectVersion } from "./approvalsApi";

afterEach(() => vi.unstubAllGlobals());

function answer(status: number, body: unknown) {
  const f = vi.fn(async (...args: [string, RequestInit?]) => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", f);
  return f;
}

describe("the approval client", () => {
  it("lists the pending versions", async () => {
    const f = answer(200, { state: "pending", approvals: [], truncated: false });
    const r = await listApprovals();
    expect(f.mock.calls[0][0]).toBe("/api/studio/approvals?state=pending");
    expect(r.ok && r.data.approvals).toEqual([]);
  });
  it("approves by POST, with no body", async () => {
    const f = answer(200, { package_id: "p", version: 2, review_status: "approved" });
    const r = await approveVersion("p", 2);
    expect(f.mock.calls[0][0]).toBe("/api/studio/packages/p/versions/2/approval/approve");
    expect(f.mock.calls[0][1]?.method).toBe("POST");
    expect(f.mock.calls[0][1]?.body).toBeUndefined();
    expect(r.ok).toBe(true);
  });
  it("reads the code of one version by GET (SBX-6d)", async () => {
    const f = answer(200, { files: {}, runs: [] });
    await readToolVersion("p q", 3);
    expect(f.mock.calls[0][0]).toBe("/api/studio/approvals/p%20q/versions/3");
    expect(f.mock.calls[0][1]?.method).toBeUndefined();
  });
  it("approves a code version with the hash of the files on screen (CE-4a)", async () => {
    const f = answer(200, { package_id: "p", version: 2, review_status: "approved" });
    await approveVersion("p", 2, "a".repeat(64));
    expect(f.mock.calls[0][1]?.method).toBe("POST");
    expect(JSON.parse(String(f.mock.calls[0][1]?.body))).toEqual({ files_sha256: "a".repeat(64) });
  });
  it("approves the account of one version by POST, with the consent on screen (CONN-2)", async () => {
    const f = answer(200, { package_id: "p", version: 2, review_status: "approved" });
    const pick = { provider: "mcp:erp", connection_id: "c1", consent_id: "k1" };
    await approveAccount("p", 2, pick);
    expect(f.mock.calls[0][0]).toBe("/api/studio/packages/p/versions/2/approval/account");
    expect(f.mock.calls[0][1]?.method).toBe("POST");
    expect(JSON.parse(String(f.mock.calls[0][1]?.body))).toEqual(pick);
    await approveAccount("p", 2, pick, "a".repeat(64));
    expect(JSON.parse(String(f.mock.calls[1][1]?.body))).toEqual({ ...pick, files_sha256: "a".repeat(64) });
  });
  describe("the approve of one row (CONN-2)", () => {
    const pick = (n: number) => ({ provider: `mcp:s${n}`, connection_id: `c${n}`, consent_id: `k${n}` });
    const row = (account_only?: boolean) => ({ package_id: "p", version: 2, ...(account_only ? { account_only } : {}) });
    const HASH = "a".repeat(64);
    /** Each call takes the next status. The log holds the last part of the path and the body. */
    function script(...statuses: number[]) {
      const log: [string, unknown][] = [];
      vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
        log.push([url.split("/").at(-1)!, init?.body ? JSON.parse(String(init.body)) : null]);
        const status = statuses[log.length - 1] ?? 500;
        return new Response(JSON.stringify(status === 200 ? { package_id: "p", version: 2, review_status: "approved" }
          : { detail: { code: "account_changed", message: "No." } }), { status });
      });
      return log;
    }
    // Mutation: call only `approveAccount`. Red: the server answers 409 for a version with files, each time.
    it("sends the code first, with the hash, and then each account", async () => {
      const log = script(200, 200, 200);
      const got = await approveRow(row(), [pick(1), pick(2)], HASH);
      expect(log).toEqual([["approve", { files_sha256: HASH }], ["account", { ...pick(1), files_sha256: HASH }], ["account", { ...pick(2), files_sha256: HASH }]]);
      expect([got.reply.ok, got.versionDone]).toEqual([true, true]);
    });
    it("sends no account when the code was refused", async () => {
      const log = script(409);
      const got = await approveRow(row(), [pick(1)], HASH);
      expect(log.map((l) => l[0])).toEqual(["approve"]);
      expect([got.reply.ok, got.versionDone]).toEqual([false, false]);
    });
    // Mutation: give `versionDone: false` after a failed account. Red.
    it("says that the version is approved when its account failed", async () => {
      script(200, 409);
      const got = await approveRow(row(), [pick(1)], HASH);
      expect(got).toEqual({ reply: { ok: false, status: 409, detail: "No.", code: "account_changed" }, versionDone: true });
    });
    it("a version with no files takes one call, and that call approves the version", async () => {
      const log = script(200, 409);
      const got = await approveRow(row(), [pick(1), pick(2)]);
      expect(log).toEqual([["account", pick(1)], ["account", pick(2)]]);
      expect([got.reply.ok, got.versionDone]).toEqual([false, true]);
      script(409);
      expect((await approveRow(row(), [pick(1)])).versionDone).toBe(false);
    });
    it("an approved version sends only its account, and keeps the hash of a version that its owner approved", async () => {
      const log = script(409);
      const got = await approveRow(row(true), [pick(1)], HASH);
      expect(log).toEqual([["account", { ...pick(1), files_sha256: HASH }]]);
      expect([got.reply.ok, got.versionDone]).toEqual([false, false]);
    });
    it("a row with no open account sends the version alone", async () => {
      const log = script(200);
      expect((await approveRow(row(), [], HASH)).reply.ok).toBe(true);
      expect(log).toEqual([["approve", { files_sha256: HASH }]]);
    });
  });
  it("rejects by POST, with no reason", async () => {
    const f = answer(200, { package_id: "p", version: 2, review_status: "rejected" });
    await rejectVersion("p", 2);
    expect(f.mock.calls[0][0]).toBe("/api/studio/packages/p/versions/2/approval/reject");
    expect(f.mock.calls[0][1]?.method).toBe("POST");
  });
  it("shows the server sentence of a 403 as it is", async () => {
    answer(403, { detail: "Only a holder of studio:publish reads the apps." });
    const r = await listApprovals();
    expect(r).toEqual({ ok: false, status: 403, detail: "Only a holder of studio:publish reads the apps." });
  });
  it("reads the sentence and the code of a 409", async () => {
    answer(409, { detail: { code: "review_conflict", message: "This version is approved already." } });
    const r = await approveVersion("p", 1);
    expect(r).toEqual({ ok: false, status: 409, detail: "This version is approved already.", code: "review_conflict" });
  });
  it("answers a value on a network miss", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("x"); }));
    expect(await listApprovals()).toEqual({ ok: false, status: 0, detail: "The server did not answer. Try again." });
  });
  it("falls back to a plain sentence", () => {
    expect(refusalOf(null, 500).detail).toBe("The request failed (500).");
  });
});

describe("the page source", () => {
  // The page and its detail, read as one source.
  const src = ["page.tsx", "ApprovalDetail.tsx"]
    .map((f) => readFileSync(new URL(`../../app/studio/approvals/${f}`, import.meta.url), "utf8"))
    .join("\n");
  it("draws the manifest as text, never as HTML", () => {
    expect(src).not.toMatch(/dangerouslySetInnerHTML|MarkdownMessage|SandboxedHtml/);
  });
  it("asks through ConfirmDialog, and the buttons come from standing()", () => {
    expect(src).toContain("ConfirmDialog");
    expect(src).toMatch(/who\.act \? \(/);
  });
  it("sends the account approve for each open account (CONN-2)", () => {
    expect(src).toMatch(/approveRow\(row, accountPicks\(row, chosen\), approveHash\(toolLoad\)\)/);
    expect(src).toMatch(/accountOnly && r\.status === 404/);
  });
  it("draws the cut note from the model", () => {
    expect(src).toContain("raw.note");
  });
});
