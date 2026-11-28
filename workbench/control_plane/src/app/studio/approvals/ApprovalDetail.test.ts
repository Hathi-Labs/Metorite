/**
 * J2b-4b fence: the detail of one pending version shows the approver all of it.
 *
 * Mutation 1: drop `wrapTitle` on the heading. "the heading wraps" turns red.
 * Mutation 2: drop `uses` or the account of a connection. "names what each action uses" turns red.
 * Mutation 3: drop `disabled={raw.cut}` on Approve. "a cut manifest turns Approve off" turns red.
 * Mutation 4: drop the line of a cut list. "a cut list points at the raw manifest" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { CUT_BLOCKS_APPROVE, MAX_MANIFEST_CHARS, type PendingApproval } from "@/lib/studio/approvalsModel";

import { ApprovalDetail } from "./ApprovalDetail";

const row = (over: Partial<PendingApproval> = {}): PendingApproval => ({
  package_id: "0b7e4d2a-1c3f-4a5b-8c9d-0e1f2a3b4c5d", name: "Orders", owner_email: "owen@x.io", version: 2,
  published_by: "pia@x.io", published_at: null, requested_by: "owen@x.io", requested_at: null,
  manifest: {}, ...over,
});
const draw = (r: PendingApproval) => renderToStaticMarkup(createElement(ApprovalDetail, { row: r, me: "ada@x.io", onAct: () => {} }));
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
});
