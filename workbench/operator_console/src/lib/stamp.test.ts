// "Changed by Priya, 3 days ago" (`operator_signin_and_record.md` §6, OPC-ID-5).

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Stamp, Stamps } from "@/app/ui/Stamp";

import { KIND_WORDS, NO_RECORD, PER_CALL, agoWords, stampQueries, stampTip, targetFrom, targetHref, whoWords, type Last, type StampData } from "./stamp";
import { readStamps } from "./stamps";
import { SRC, code, reachable, rel } from "./walk.testkit";

const NOW = new Date("2026-12-28T06:00:00Z");
const PRIYA: Last = { target_kind: "tier", target_id: "tier-fast", actor: "priya.nair@example.com", actor_kind: "staff", created_at: "2026-12-25T06:00:00Z" };
const service = (f: string) => readFileSync(join(SRC, "../../../apps/services/customer_console/customer_console", f), "utf8");

describe("the words", () => {
  it("name the person by the first name, and the tip by the address", () => {
    expect(whoWords(PRIYA)).toBe("Priya");
    expect(stampTip(PRIYA, NOW)).toBe("priya.nair@example.com, 25 Dec, 11:30");
    expect(whoWords({ actor: "42@example.com", actor_kind: "staff" })).toBe("42@example.com");
  });
  it("🔴 a person of the customer never reads as our staff", () => {
    expect(whoWords({ ...PRIYA, actor_kind: "member" })).toBe("Priya (customer)");
  });
  it("🔴 the shared key is never a person", () => {
    const shared = { ...PRIYA, actor: "breakglass", actor_kind: "breakglass" };
    expect(whoWords(shared)).toBe("Shared token");
    expect(stampTip(shared, NOW)).toContain("One token for all");
    expect(whoWords({ actor: "job", actor_kind: "system" })).toBe("System");
  });
  it.each([
    ["2026-12-28T06:00:20Z", "just now"],
    ["2026-12-28T05:59:00Z", "1 minute ago"],
    ["2026-12-28T03:00:00Z", "3 hours ago"],
    ["2026-12-27T06:01:00Z", "23 hours ago"],
    ["2026-12-27T05:00:00Z", "1 day ago"],
    // Two days by the clock, and three nights in India.
    ["2026-12-25T18:00:00Z", "3 days ago"],
    ["2026-10-02T06:00:00Z", "2 Oct"],
    ["soon", "time not known"],
  ])("%s is %s", (iso, words) => expect(agoWords(iso, NOW)).toBe(words));
});

describe("the target", () => {
  it("divides at the first colon only, and refuses a word that is no kind", () => {
    expect(targetFrom("model:v/x:free")).toEqual({ kind: "model", id: "v/x:free" });
    expect(targetFrom("tier")).toEqual({ kind: "tier", id: null });
    for (const bad of ["", "nope:1", "constructor:1", ":x"]) expect(targetFrom(bad), bad).toBeNull();
    expect(targetHref({ kind: "tier_rate", id: "tier-fast/chat" })).toBe("/team?target=tier_rate%3Atier-fast%2Fchat");
  });
  it("🔴 has a word for each kind of the Console", () => {
    const list = /^TARGET_KINDS[^{]*\{([^}]*)\}/m.exec(service("audit.py"))?.[1] ?? "";
    expect(Object.keys(KIND_WORDS).sort()).toEqual([...list.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]).sort());
  });
  it("asks once for each, in calls that the Console takes", () => {
    const max = Number(/^MAX_TARGETS = (\d+)$/m.exec(service("operator_activity.py"))?.[1]);
    expect(PER_CALL).toBeLessThanOrEqual(max);
    const many = Array.from({ length: PER_CALL + 1 }, (_, i) => ({ kind: "tier", id: `t${i}` }));
    expect(stampQueries([...many, many[0], { kind: "org", id: "" }]).map((q) => q.split("&").length)).toEqual([PER_CALL, 1]);
    expect(stampQueries([])).toEqual([]);
  });
});

describe("the read", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });
  const answer = (status: number, body: string) => {
    vi.stubEnv("CUSTOMER_CONSOLE_URL", "http://console");
    vi.stubEnv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "t");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(body, { status })));
  };
  it("keeps each answer under its target", async () => {
    answer(200, JSON.stringify({ last: [PRIYA] }));
    expect(await readStamps([{ kind: "tier", id: "tier-fast" }], {})).toMatchObject({ failed: false, last: { "tier:tier-fast": PRIYA } });
  });
  it("🔴 a read that failed never says no record", async () => {
    for (const [status, body] of [[404, "{}"], [200, "<html>"]] as const) {
      answer(status, body);
      expect(await readStamps([{ kind: "tier", id: "x" }], {})).toMatchObject({ failed: true, last: {} });
    }
  });
});

describe("the stamp", () => {
  const draw = (data: Partial<StampData>, props = {}) =>
    renderToStaticMarkup(
      createElement(Stamps, { data: { last: {}, failed: false, now: NOW.toISOString(), ...data }, children: createElement(Stamp, { kind: "tier", id: "tier-fast", ...props }) }),
    );
  const last = { "tier:tier-fast": PRIYA };

  it("links to the log of its own thing", () => {
    expect(draw({ last })).toContain(">Changed by Priya, 3 days ago</a>");
    expect(draw({ last })).toContain('href="/team?target=tier%3Atier-fast"');
    // Under the heading the words are short, and a screen reader has them all.
    expect(draw({ last }, { short: true })).toContain('aria-label="Changed by Priya, 3 days ago">Priya, 3 days ago</a>');
  });
  it("tells no record from a read that failed", () => {
    expect(draw({})).toContain(NO_RECORD);
    expect(draw({}, { quiet: true })).toBe("");
    expect(draw({ failed: true })).toContain("Last change not known");
    expect(draw({ failed: true }, { short: true, quiet: true })).toContain("Not known");
  });
});

describe("the places of §6", () => {
  const live = new Map([...reachable()].map(([f, text]) => [rel(f), text]));
  // [the kind, the screen that draws it, the page that reads it]
  it.each([
    ["tier_rate", "app/ai/TierDrawer.tsx", "app/ai/page.tsx"],
    ["tier", "app/ai/TierTable.tsx", "app/ai/page.tsx"],
    ["credit_price", "app/ai/CreditPrice.tsx", "app/ai/page.tsx"],
    ["credit_price", "app/ai/CreditPrice.tsx", "app/ai/models/page.tsx"],
    ["provider_key", "app/ai/models/ModelTable.tsx", "app/ai/models/page.tsx"],
    ["model", "app/ai/models/ModelTable.tsx", "app/ai/models/page.tsx"],
    ["org_key", "app/customers/[slug]/Keys.tsx", "app/customers/[slug]/page.tsx"],
    ["org", "app/customers/[slug]/page.tsx", "app/customers/[slug]/page.tsx"],
    ["operator", "app/team/Staff.tsx", "app/team/staff/page.tsx"],
  ])("%s: %s draws it, and %s reads it", (kind, screen, page) => {
    expect(live.get(screen)).toContain(`<Stamp kind="${kind}" id=`);
    expect(live.get(page)).toContain(`kind: "${kind}"`);
    expect(live.get(page)).toContain("<Stamps data={stamps}>");
  });
  it("asks for a tier price by the id that the Console writes", () => {
    expect(service("main.py")).toContain('target_id=f"{req.tier}/{req.task}"');
    expect(live.get("app/ai/page.tsx")).toContain('kind: "tier_rate", id: `${r.tier.slug}/${r.job.task}`');
    expect(live.get("app/ai/TierDrawer.tsx")).toContain('kind="tier_rate" id={`${row.tier.slug}/${row.task}`}');
  });
  it("adds no menu entry", () => {
    expect(code(join(SRC, "lib/nav.ts"))).not.toMatch(/target=/);
  });
});
