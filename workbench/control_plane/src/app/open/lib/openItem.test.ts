// The rules of `/open` (WN-4, `proactive_reach.md` §9.4).
//
// Mutation, run by hand (2026-12-29): drop the `org` test in `readLink`, and
// the first test fails.
import { describe, expect, it, vi } from "vitest";

import { withoutOrg } from "@/lib/orgLink";

import { openItem, readLink } from "./openItem";

const DIGEST = "0123456789abcdef0123456789abcdef";
const ORG = "11111111-1111-4111-8111-111111111111";
const read = (query: string) => readLink(new URLSearchParams(query));

describe("readLink", () => {
  it("asks for nothing while the account is not settled", () => {
    expect(read(`item=${DIGEST}&org=${ORG}`)).toEqual({ kind: "wait" });
  });

  it("keeps the item when the gate removes the organization", () => {
    const after = withoutOrg(`/open?item=${DIGEST}&org=${ORG}`);
    expect(after).toBe(`/open?item=${DIGEST}`);
    expect(read(after.split("?")[1])).toEqual({ kind: "item", item: DIGEST });
  });

  it.each(["", "item=", "item=//evil.example", `item=${DIGEST}0`, `item=${DIGEST.toUpperCase()}`])(
    "refuses a damaged link: %s",
    (query) => expect(read(query)).toEqual({ kind: "bad" }),
  );
});

describe("openItem", () => {
  const answer = (status: number, body: unknown = {}) =>
    vi.fn(async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch;

  it("posts the key only, and goes to the place that the server names", async () => {
    const ask = answer(200, { href: "/approvals?action=1" });
    expect(await openItem(DIGEST, ask)).toEqual({ kind: "go", href: "/approvals?action=1" });
    const [url, init] = vi.mocked(ask).mock.calls[0];
    expect(url).toBe("/api/shell/feed/open-item");
    expect(init).toMatchObject({ method: "POST", body: JSON.stringify({ item: DIGEST }) });
  });

  it.each(["https://evil.example", "//evil.example", null])("never leaves the site: %s", async (href) => {
    expect(await openItem(DIGEST, answer(200, { href }))).toEqual({ kind: "retry" });
  });

  it("tells a closed item from a source that did not answer", async () => {
    expect(await openItem(DIGEST, answer(404))).toEqual({ kind: "gone" });
    expect(await openItem(DIGEST, answer(503))).toEqual({ kind: "retry" });
    const down = vi.fn(async () => {
      throw new TypeError("fetch failed");
    }) as unknown as typeof fetch;
    expect(await openItem(DIGEST, down)).toEqual({ kind: "retry" });
  });
});
