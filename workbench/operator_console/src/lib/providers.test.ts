// WS-31 CP-10 slice 4 — our provider accounts.
//
// Spec: `specs/customer_console.md` §6A · §6B.2 · D57.7.
//
// ⚠️ **The subject is what an operator CONCLUDES, not what renders.** Two
// wrong conclusions cost real money, and both are the same mistake — counting
// rows instead of counting LIVE PLATFORM rows:
//
//   1. "We're covered" when the only live credential is scoped to one org.
//   2. "We're covered" when the row being read is revoked.
//
// ⚠️ **The secret must not appear in any read path.** Fenced structurally
// below rather than by example: the component must contain no GET, and the
// Console's own list query does not select the column.

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { NAV } from "./nav";
import redirects from "./redirects.json";

import {
  type ProviderAccount,
  reportsCost,
  armedProviders,

  groupByProvider,
  
  groupStatus,
  
  isLive,
  isPlatform,
  wouldRotate,
} from "./providers";

const SRC = join(__dirname, "..");
const KEY = readFileSync(join(SRC, "app", "ai", "models", "VendorKey.tsx"), "utf8");
const TABLE = readFileSync(join(SRC, "app", "ai", "models", "ModelTable.tsx"), "utf8");
const PAGE = readFileSync(join(SRC, "app", "ai", "models", "page.tsx"), "utf8");
const READ = readFileSync(join(SRC, "lib", "read.ts"), "utf8");

const CRED = (over: Partial<ProviderAccount> = {}): ProviderAccount => ({
  id: "c1",
  provider: "anthropic",
  apiBase: null,
  label: null,
  orgSlug: null,
  createdAt: "2026-08-28T00:00:00Z",
  revokedAt: null,
  health: "unknown",
  lastCheckedAt: null,
  healthNote: null,
  ...over,
});

describe("coverage — the number that decides whether AI works", () => {
  it("counts a live platform credential", () => {
    expect(armedProviders([CRED()])).toEqual(["anthropic"]);
  });

  it("does NOT count a revoked one", () => {
    // 🔴 A revoked row still renders in the table. Counting it would tell an
    // operator they are covered while every call fails.
    expect(armedProviders([CRED({ revokedAt: "2026-08-28T01:00:00Z" })])).toEqual([]);
  });

  it("does NOT count a BYOK one", () => {
    // 🔴 The sharper of the two. A key scoped to one org looks exactly like
    // coverage in a list, and leaves every OTHER tenant with no AI at all.
    expect(armedProviders([CRED({ orgSlug: "acme" })])).toEqual([]);
  });

  it("de-duplicates and sorts, so the line reads the same every time", () => {
    expect(
      armedProviders([CRED(), CRED({ id: "c2" }), CRED({ id: "c3", provider: "openai" })]),
    ).toEqual(["anthropic", "openai"]);
  });

});

describe("rotation is the same POST, and must be said BEFORE the click", () => {
  it("warns when a live credential for that provider already exists", () => {
    expect(wouldRotate([CRED()], "anthropic", null)).toBe(true);
  });

  it("is case-insensitive, because the Console lower-cases the provider", () => {
    // `normalise_provider` means `Anthropic` and `anthropic` are ONE row, so a
    // case-sensitive check here would promise an insert and deliver a replace.
    expect(wouldRotate([CRED()], "Anthropic", null)).toBe(true);
  });

  it("does not warn across the platform/BYOK boundary", () => {
    // They are different rows under the partial unique index, so installing
    // one genuinely does not touch the other.
    expect(wouldRotate([CRED()], "anthropic", "acme")).toBe(false);
    expect(wouldRotate([CRED({ orgSlug: "acme" })], "anthropic", null)).toBe(false);
  });

  it("ignores a revoked row — replacing nothing is not a rotation", () => {
    expect(wouldRotate([CRED({ revokedAt: "2026-08-28T01:00:00Z" })], "anthropic", null))
      .toBe(false);
  });

  it("says nothing on an empty provider field", () => {
    expect(wouldRotate([CRED()], "", null)).toBe(false);
  });
});

describe("row labels", () => {

  it("reads org_slug, not the scope string", () => {
    // `scope` is the Console's derived word. `org_slug` is the column the
    // Router keys on, so a disagreement between them must resolve to the row.
    expect(isPlatform(CRED({ orgSlug: "acme" }))).toBe(false);
    expect(isLive(CRED({ revokedAt: null }))).toBe(true);
  });
});

describe("the secret never crosses a read path", () => {
  it("no component reads a key", () => {
    // The list is read by the server component with the caller's own token. A
    // client read would put it on a path the browser can replay.
    for (const src of [KEY, TABLE]) expect(src).not.toMatch(/\bfetch\(|"GET"|operator\/providers\?/);
  });

  it("🔴 the key box is always masked, no browser fills it, and a save clears it", () => {
    expect(KEY).toMatch(/type="password"\s+autoComplete="new-password"/);
    // The old box could show the key. A key on a screen outlives its reason.
    expect(KEY).not.toMatch(/type=\{/);
    // The last one is the save. The other one clears the box of another vendor.
    expect(KEY.lastIndexOf('setSecret("")')).toBeGreaterThan(KEY.indexOf("if (!r.ok) return r.error;"));
    expect(KEY).toContain('useState("");');
  });

  it("the page reads server-side and surfaces a failure", () => {
    // ⚠️ **Two files now, and the split is the point.** The page is a SERVER
    // component that reads through `read.ts`, and `read.ts` is the only place
    // that turns a non-200 into something a reader sees. Asserting the call
    // site alone would pass on a page that swallowed the status.
    expect(PAGE).not.toContain("use client");
    expect(PAGE).toContain("readAccounts");
    expect(READ).toContain("listProviderCreds");
    expect(READ).toContain("The Console answered");
  });

  it("🔴 the free-text card's sentinel can never be a real vendor", () => {
    // ⚠️ `openFor` holds a slug, and one value of it means "the card that is
    // not a vendor". If a vendor could ever be spelled that way, opening its
    // card would blank the vendor field and the operator would install a key
    // under whatever they typed next. The Console's own regex rules it out:
    // a slug must start with [a-z0-9], and this starts with an underscore.
    const sentinel = KEY.match(/const OTHER = "([^"]*)";/)?.[1];
    expect(sentinel).toBeDefined();
    expect(sentinel).not.toMatch(/^[a-z0-9][a-z0-9_.-]{1,39}$/);
    // And it must be plain ASCII. A sentinel written as a leading space once
    // reached disk as a NUL byte, which git then classified as binary while
    // every test and the typechecker passed on it.
    expect(sentinel).toMatch(/^[\x21-\x7e]+$/);
  });

  it("🔴 declares NO component inside the component", () => {
    // It is a new type on every render, so React REMOUNTS it: one typed
    // character, and the caret of the key box is gone.
    for (const src of [KEY, TABLE]) expect(src).not.toMatch(/\n {2}(function|const) [A-Z]\w+ ?(=|\()/);
  });
});

describe("the surface", () => {
  it("🔴 a vendor key is on the Models tab, and the menu has no entry for it", () => {
    // A key belongs to a vendor, and a vendor sells the models. So the Models
    // tab holds both, and the old address still arrives there.
    expect(TABLE).toContain("<VendorKey");
    expect(PAGE).toContain('current="/ai/models"');
    expect(redirects).toContainEqual({ from: "/providers", to: "/ai/models" });
    expect(NAV.flatMap((e) => [e.label, ...e.tabs.map((t) => t.label)])).not.toContain("Providers");
  });

  it("🔴 confirms before a key goes, and says what stops", () => {
    // The shared key serves each customer that has none of its own.
    const drop = TABLE.slice(TABLE.indexOf("function RemoveKey("));
    expect(drop).toContain("<Dialog");
    expect(drop).toContain("AI through this vendor stops for customers.");
    expect(drop).toContain("This customer then uses our key.");
    expect(drop).toContain("danger: true");
  });
});

describe("one card per vendor", () => {
  // ⚠️ ONE live platform row per vendor, because the DATABASE says so:
  // `provider_credential_live_uniq` (004) is unique over (provider, org)
  // where the row is live, and the two-platform-key insert was tried against
  // the real schema on 2026-08-30 and refused. An earlier version of this
  // suite pinned "several platform keys stay several" — a state that cannot
  // exist, copied from sample data that modelled it anyway.
  const ROWS = [
    CRED({ id: "a1", provider: "anthropic", createdAt: "2026-07-14T09:12:00Z" }),
    CRED({ id: "a3", provider: "anthropic", orgSlug: "acme" }),
    CRED({ id: "a4", provider: "anthropic", revokedAt: "2026-08-01T00:00:00Z" }),
    CRED({ id: "o1", provider: "openai" }),
    CRED({ id: "z1", provider: "groq", revokedAt: "2026-08-01T00:00:00Z" }),
  ];

  it("🔴 holds the platform key SINGULAR, beside BYOK and the record", () => {
    const g = groupByProvider(ROWS).find((x) => x.provider === "anthropic");
    expect(g?.platform?.id).toBe("a1");
    expect(g?.byok).toHaveLength(1);
    expect(g?.revoked).toHaveLength(1);
  });

  it("puts vendors we can actually call first", () => {
    // ⚠️ A dead vendor needs attention, but it is not what somebody came to
    // find. The banner above carries the alarm; this list stays useful.
    expect(groupByProvider(ROWS).map((g) => g.provider))
      .toEqual(["anthropic", "openai", "groq"]);
  });

  // ── The catalogue, not the receipt ──────────────────────────────────────
  //
  // 🔴 The page's whole job is getting the FIRST key installed, and with no
  // keys it drew nothing at all. These four pin the fix.

  it("🔴 draws a card for a vendor we hold NO key for", () => {
    const g = groupByProvider([], ["anthropic", "groq"]);
    expect(g.map((x) => x.provider)).toEqual(["anthropic", "groq"]);
    expect(g[0].platform).toBeNull();
  });

  it("🔴 still draws a vendor we hold a key for that is not on the list", () => {
    // Hiding a live credential because somebody forgot to add its guide is
    // how a key gets forgotten — and it is our vendor bill.
    const held = [CRED({ provider: "acme-llm" })];
    expect(groupByProvider(held, ["anthropic"]).map((x) => x.provider))
      .toContain("acme-llm");
  });

  it("lists each vendor ONCE when it is both held and known", () => {
    const held = [CRED({ provider: "anthropic" })];
    const names = groupByProvider(held, ["anthropic", "groq"])
      .map((x) => x.provider);
    expect(names.filter((n) => n === "anthropic")).toHaveLength(1);
  });

  it("keeps armed vendors above the ones still to do", () => {
    const held = [CRED({ provider: "openai" })];
    expect(groupByProvider(held, ["anthropic", "openai"])[0].provider)
      .toBe("openai");
  });
});

describe("where a vendor stands, in one word", () => {

  it("does not call a BYOK-only vendor connected", () => {
    const g = groupByProvider([CRED({ provider: "groq", orgSlug: "acme" })])[0];
    expect(groupStatus(g)).toBe("byok-only");
  });

  it("calls a vendor with a live platform key connected", () => {
    expect(groupStatus(groupByProvider([CRED({ provider: "groq" })])[0]))
      .toBe("connected");
  });
});

describe("the words of a key", () => {
  it("🔴 offers Replace and Remove, never 'add another key'", () => {
    // The database holds one live shared key for each vendor. "Add another"
    // promised a second one, and the POST replaced the first.
    expect(KEY).toContain('replaces ? "Replace" : "Add"');
    expect(KEY).toContain("The old key stops when this one saves.");
    expect(TABLE).toContain("Remove key");
    expect(`${KEY}${TABLE}`).not.toMatch(/another key/i);
  });
});

describe("a vendor that states the cost of each call", () => {
  it("needs no price from us, so no page asks for one", () => {
    expect(reportsCost(" OpenRouter ", ["chat"])).toBe(true);
    expect(reportsCost("deepseek", ["chat"])).toBe(false);
  });

  it("🔴 the AI/ML API states a cost for a decision model only", () => {
    // Its native handler reads `usd_spent`. A chat model there goes the common
    // way, so its cost is unknown until a person enters a price.
    expect(reportsCost("aimlapi", ["decide"])).toBe(true);
    for (const jobs of [["chat"], ["embed"], ["decide", "chat"], []]) expect(reportsCost("aimlapi", jobs), jobs.join()).toBe(false);
  });
});
