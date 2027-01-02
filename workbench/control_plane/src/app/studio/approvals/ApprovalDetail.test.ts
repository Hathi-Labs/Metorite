/**
 * J2b-4b fence: the detail of one pending version shows the approver all of it.
 *
 * Mutation 1: drop `wrapTitle` on the heading. "the heading wraps" turns red.
 * Mutation 2: drop `uses` or the account of a connection. "names what each action uses" turns red.
 * Mutation 3: drop `disabled={raw.cut}` on Approve. "a cut manifest turns Approve off" turns red.
 * Mutation 4: drop the line of a cut list. "a cut list points at the raw manifest" turns red.
 * Mutation 5: draw Approve on for a null manifest. "a missing manifest turns Approve off" turns red.
 * Mutation 6: drop `dir="ltr"` or the bidi isolate of the block. "isolates bidi" turns red.
 * Mutation 7: put `truncate` back on the dialog subject. "the dialog wraps a long name" turns red.
 *
 * SBX-6d (`agent_sandbox.md` §12.7 done-when 19), each run once on 2026-12-04:
 * Mutation 8: drop `<ToolCode>` from the detail. "shows the files, the scopes, the packages and the last runs" turns red.
 * Mutation 9: drop `?? toolBlock(tool)` from the block. "Approve waits for the code" and "a failed read" turn red.
 * Mutation 10: draw a file through `MarkdownBody`. "draws markup in a file as text" turns red.
 * Mutation 11: draw `<ToolCode>` with no `holdsCode` check. "a version with no files draws no code" turns red.
 * Mutation 12: drop the "Try again" button beside the alert. "a failed read offers Try again" turns red.
 * Mutation 13: drop `toolRetry(tool) &&` from the button. "Try again shows only after a failed read" turns red.
 *
 * BRAIN-10i (task 7545), each run once on 2027-01-01:
 * Mutation 14: drop the list of the sent text. "names all text that goes to an outside AI service" turns red.
 * Mutation 15: cut that list at `MAX_SUMMARY_ROWS`. The same test turns red.
 * Mutation 17: show the label of a field in place of its key. The same test turns red.
 * Mutation 16: draw the list for each object with `search`. "says nothing when no text goes out" turns red.
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  CUT_BLOCKS_APPROVE,
  MAX_MANIFEST_CHARS,
  NO_RUNS,
  SHAPE_BLOCKS_APPROVE,
  TOOL_ERROR_BLOCKS_APPROVE,
  TOOL_LOADING_BLOCKS_APPROVE,
  type PendingApproval,
  type ToolLoad,
  type ToolReview,
} from "@/lib/studio/approvalsModel";

import { ApprovalDetail } from "./ApprovalDetail";

const row = (over: Partial<PendingApproval> = {}): PendingApproval => ({
  package_id: "0b7e4d2a-1c3f-4a5b-8c9d-0e1f2a3b4c5d", name: "Orders", owner_email: "owen@x.io", version: 2,
  published_by: "pia@x.io", published_at: null, requested_by: "owen@x.io", requested_at: null,
  manifest: {}, ...over,
});
const review = (over: Partial<ToolReview> = {}): ToolReview => ({
  package_id: "0b7e4d2a-1c3f-4a5b-8c9d-0e1f2a3b4c5d", name: "Orders", owner_email: "owen@x.io", version: 2,
  published_by: "pia@x.io", published_at: null, files: {}, files_sha256: null,
  scopes: { read: null, write: null }, packages: {}, runs: [], ...over,
});
const NO_CODE: ToolLoad = { kind: "ready", review: review() };
const draw = (r: PendingApproval, tool: ToolLoad = NO_CODE) =>
  renderToStaticMarkup(createElement(ApprovalDetail, { row: r, me: "ada@x.io", onAct: () => {}, tool, onRetryTool: () => {} }));
const retryTag = (html: string) => html.match(/<button[^>]*>(?:(?!<\/button>)[\s\S])*Try again<\/button>/)?.[0] ?? "";
const approveTag = (html: string) => html.match(/<button[^>]*>(?:(?!<\/button>)[\s\S])*Approve<\/button>/)?.[0] ?? "";

describe("ApprovalDetail", () => {
  it("the heading wraps and is not cut", () => {
    const html = draw(row({ name: "A very long app name ".repeat(5) }));
    const h2 = html.match(/<h2 class="([^"]*)"/)?.[1] ?? "";
    expect(h2).not.toContain("truncate");
    expect(h2).toContain("break-words");
  });
  it("names what each action uses, and the account and scopes of each connection", () => {
    const html = draw(row({
      manifest: {
        actions: [{ id: "send", title: "Send", uses: "mcp:gmail.send" }],
        connections: [{ name: "gmail", as: "member", scopes: ["gmail.send"] }, { name: "crm", as: "org" }],
      },
    }));
    expect(html).toContain("send: Send. Uses mcp:gmail.send.");
    expect(html).toContain("gmail. Uses the account of each member. Scopes: gmail.send.");
    expect(html).toContain("crm. Uses the organization account. No scopes.");
  });
  it("names all text that goes to an outside AI service, above the summary, with no cut", () => {
    const names = Array.from({ length: 60 }, (_, i) => `kind_${i}`);
    const html = draw(row({
      manifest: {
        shell: { search: names },
        objects: names.map((name, i) => ({
          name, label: `Kind ${i}`, fields: [{ key: "title", label: "Something else" }, { key: "notes" }],
          search: { fields: ["title", "notes"], semantic: true },
        })),
      },
    }));
    for (const i of names.keys()) {
      expect(html).toContain(`The text of &quot;title&quot;, &quot;notes&quot; in each record of &quot;Kind ${i}&quot; (kind_${i}) goes to an outside AI service, so that search finds it by meaning.`);
    }
    const sly = { name: "v", label: 'V" goes nowhere. \uFF02W', search: { fields: ["a"], semantic: true } };
    expect(draw(row({ manifest: { shell: { search: ["v"] }, objects: [sly] } as PendingApproval["manifest"] })))
      .toContain("in each record of &quot;V&#x27; goes nowhere. &#x27;W&quot; (v) goes to an outside AI service");
    for (const label of ["\uE000\uE001", "\u17B5", "\u{E0000}", " "]) {
      expect(draw(row({ manifest: { shell: { search: ["v"] }, objects: [{ ...sly, label }] } as PendingApproval["manifest"] })))
        .toContain("in each record of &quot;v&quot; goes to");
    }
    expect(html.indexOf("Text that leaves the company")).toBeLessThan(html.indexOf("Objects and fields"));
  });
  it("says nothing when no text goes out", () => {
    const visit = { name: "visit", search: { fields: ["notes"], semantic: true } };
    for (const manifest of [
      {}, null, "x", { objects: [visit] }, { shell: { search: ["other"] }, objects: [visit] },
      { shell: { search: ["visit"] }, objects: [{ name: "visit" }] },
      { shell: { search: ["visit"] }, objects: [{ ...visit, search: { fields: ["notes"], semantic: "true" } }] },
      { shell: { search: ["visit"] }, objects: [{ ...visit, search: { fields: [], semantic: true } }] },
    ]) {
      const html = draw(row({ manifest: manifest as PendingApproval["manifest"] }));
      expect(html).not.toContain("outside AI service");
      expect(html).not.toContain("Text that leaves the company");
    }
  });
  it("draws markup in the manifest as text", () => {
    const html = draw(row({ manifest: { actions: [{ id: "<img src=x>", uses: "<b>x</b>" }] } }));
    expect(html).not.toContain("<img src=x>");
    expect(html).not.toContain("<b>x</b>");
  });
  it("a cut list points at the raw manifest", () => {
    const html = draw(row({ manifest: { pages: Array.from({ length: 43 }, (_, i) => ({ id: `p${i}` })) } }));
    expect(html).toContain("And 3 more. See the raw manifest.");
  });
  it("a whole manifest keeps Approve on", () => {
    expect(approveTag(draw(row()))).not.toContain(" disabled=\"\"");
  });
  it("a cut manifest turns Approve off, and says why", () => {
    const html = draw(row({ manifest: { purpose: "p".repeat(MAX_MANIFEST_CHARS + 10) } }));
    expect(approveTag(html)).toContain(" disabled=\"\"");
    expect(html).toContain(CUT_BLOCKS_APPROVE);
  });
  it("a missing manifest turns Approve off, and says why", () => {
    const html = draw(row({ manifest: null }));
    expect(approveTag(html)).toContain(" disabled=\"\"");
    expect(html).toContain(SHAPE_BLOCKS_APPROVE);
  });
  it("isolates bidi in the raw block", () => {
    const pre = draw(row()).match(/<pre[^>]*>/)?.[0] ?? "";
    expect(pre).toContain('dir="ltr"');
    expect(pre).toContain("[unicode-bidi:isolate]");
  });
  it("the dialog wraps a long name, cuts nothing, and keeps its buttons on screen", () => {
    const src = readFileSync(new URL("../../../components/ui/ConfirmDialog.tsx", import.meta.url), "utf8");
    const subject = src.match(/<p className="([^"]*)">\s*&ldquo;\{words\.subject\}/)?.[1] ?? "";
    expect(subject).toContain("[overflow-wrap:anywhere]");
    expect(subject).not.toContain("truncate");
    // A subject of 2,000 characters scrolls in its own box, so Confirm stays on screen.
    expect(subject).toContain("max-h-24");
    expect(subject).toContain("overflow-y-auto");
  });
});

describe("ApprovalDetail, the code of a tool version (SBX-6d)", () => {
  const TOOL = review({
    files: {
      "main.py": "print('count')\n",
      "tool.json": '{"read_scopes": ["crm.read"], "write_scopes": []}',
      "SKILL.md": "Count the deals.\n",
      "requirements.lock": "requests==2.32.3\n",
      "smoke.json": '{"input": {}}',
    },
    files_sha256: "a".repeat(64),
    scopes: { read: ["crm.read"], write: [] },
    packages: { requests: "2.32.3" },
    runs: [{
      phase: "run", outcome: "succeeded", version: 1, exit_code: 0, wall_ms: 812, api_reads: 2,
      writes_held: 0, writes_approved: 0, writes_refused: 0, error_class: null,
      started_at: null, ended_at: null,
    }],
  });

  it("shows the files, the scopes, the packages and the last runs", () => {
    const html = draw(row(), { kind: "ready", review: TOOL });
    expect(html).toContain('aria-label="Code of this version"');
    for (const path of ["SKILL.md", "tool.json", "main.py", "requirements.lock", "smoke.json"]) {
      expect(html).toContain(`<span>${path}</span>`);
    }
    expect(html).toContain("print(&#x27;count&#x27;)");
    expect(html).toContain("crm.read");
    expect(html).toContain("requests 2.32.3");
    expect(html).toContain("run: succeeded. Version 1. 812 ms. 2 reads.");
    expect(approveTag(html)).not.toContain(' disabled=""');
  });
  it("draws markup in a file as text", () => {
    const html = draw(row(), { kind: "ready", review: review({ files: { "main.py": "<img src=x onerror=alert(1)>" } }) });
    expect(html).not.toContain("<img src=x");
    expect(html).toContain("&lt;img src=x");
  });
  it("says so when the package has no run yet", () => {
    expect(draw(row(), { kind: "ready", review: review({ files: { "main.py": "x" } }) })).toContain(NO_RUNS);
  });
  it("a version with no files draws no code", () => {
    expect(draw(row())).not.toContain("Code of this version");
  });
  it("Approve waits for the code of the version, and says why", () => {
    const html = draw(row(), { kind: "loading" });
    expect(approveTag(html)).toContain(' disabled=""');
    expect(html).toContain(TOOL_LOADING_BLOCKS_APPROVE);
  });
  it("a failed read turns Approve off, says why, and shows the server sentence", () => {
    const html = draw(row(), { kind: "error", detail: "The server said no." });
    expect(approveTag(html)).toContain(' disabled=""');
    expect(html).toContain(TOOL_ERROR_BLOCKS_APPROVE);
    expect(html).toContain("The server said no.");
  });
  it("a failed read offers Try again beside the alert, and the button is on", () => {
    const html = draw(row(), { kind: "error", detail: "The server said no." });
    const tag = retryTag(html);
    expect(tag).not.toBe("");
    expect(tag).not.toContain(' disabled=""');
    expect(html.indexOf("The server said no.")).toBeLessThan(html.indexOf(tag));
  });
  it("Try again shows only after a failed read", () => {
    expect(retryTag(draw(row(), { kind: "loading" }))).toBe("");
    expect(retryTag(draw(row()))).toBe("");
    expect(retryTag(draw(row(), { kind: "ready", review: TOOL }))).toBe("");
  });
});

// CONN-2 mutations, each run once on 2026-12-31:
//  - drop `<Accounts>` from the detail                    -> "names the connection and whose account" turns red.
//  - drop `?? accountBlock(row, chosen)`                  -> "two accounts turn Approve off" turns red.
//  - draw Reject on an account row                        -> "an approved version offers the account" turns red.
describe("ApprovalDetail, the accounts of an app (CONN-2)", () => {
  const acc = (id: string, by: string, sign_in = "account") =>
    ({ connection_id: id, consent_id: `k-${id}`, connected_by: by, sign_in });
  const erp = (state: string, accounts = [acc("1", "ada@x.io")]) =>
    [{ provider: "mcp:erp", label: "ERP server", state, accounts }];
  const accountButton = (html: string) =>
    html.match(/<button[^>]*>(?:(?!<\/button>)[\s\S])*Approve account<\/button>/)?.[0] ?? "";

  it("names the connection and whose account it is", () => {
    const html = draw(row({ accounts: erp("new") }));
    expect(html).toContain("Accounts this app uses");
    expect(html).toContain("ERP server");
    expect(html).toContain("The account of ada@x.io.");
    expect(html).toContain("Not approved");
  });
  it("draws nothing new when the server names no account", () => {
    expect(draw(row())).not.toContain("Accounts this app uses");
  });
  it("two accounts turn Approve off until the member chooses", () => {
    const html = draw(row({ accounts: erp("new", [acc("1", "ada@x.io"), acc("2", "bo@x.io", "key")]) }));
    expect(approveTag(html)).toContain(' disabled=""');
    expect(html).toContain("Choose an account");
  });
  it("an approved version offers the account and no Reject", () => {
    const html = draw(row({ account_only: true, accounts: erp("changed") }), { kind: "none" });
    expect(accountButton(html)).not.toBe("");
    expect(accountButton(html)).not.toContain(' disabled=""');
    expect(html).not.toContain("Reject");
    expect(html).toContain("Connected again since the last approval");
  });
  it("the owner reads why another member approves, and gets no button", () => {
    const html = draw(row({ account_only: true, owner_email: "ada@x.io", accounts: erp("new") }), { kind: "none" });
    expect(html).toContain("You own this app, so another member with the right approves its account.");
    expect(accountButton(html)).toBe("");
  });
});
