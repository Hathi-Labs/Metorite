/**
 * "Seat a person by email" (task 6348). The Plan list holds the plans that
 * the org holds, the Core plan reads as the product, and every answer of the
 * route is one sentence.
 */
import { describe, expect, it } from "vitest";
import type { CatalogPlan, SeatRow } from "./format";
import { firstPlan, planLabel, seatAddsMember, seatAnswer, seatPlans } from "./seatAssign";

const CORE: CatalogPlan = { slug: "core", name: "Metorite", kind: "core", price_paise: 50000, sort_order: 10 };
const SALES: CatalogPlan = { slug: "sales", name: "Sales Center", kind: "center", price_paise: 60000, sort_order: 30 };
const seat = (plan_slug: string, purchased: number, assigned = 0): SeatRow => ({
  plan_slug,
  purchased,
  assigned,
  available: Math.max(0, purchased - assigned),
  oversubscribed: assigned > purchased,
});

describe("seatPlans — the plans the org really holds", () => {
  it("offers only the Core plan to an org that holds only Core seats (the Shaurrya case)", () => {
    const offered = seatPlans([CORE, SALES], [seat("core", 25, 2)]);
    expect(offered.map((p) => p.slug)).toEqual(["core"]);
  });

  it("keeps catalog order when the org holds two plans", () => {
    const offered = seatPlans([CORE, SALES], [seat("sales", 3), seat("core", 5)]);
    expect(offered.map((p) => p.slug)).toEqual(["core", "sales"]);
  });

  it("drops a plan whose seat count went to zero", () => {
    expect(seatPlans([CORE, SALES], [seat("core", 5), seat("sales", 0)]).map((p) => p.slug)).toEqual([
      "core",
    ]);
  });

  it("never offers a held plan the catalog does not sell (an app plan)", () => {
    expect(seatPlans([CORE], [seat("aroh", 25), seat("core", 4)]).map((p) => p.slug)).toEqual(["core"]);
  });

  it("falls back to the whole catalog when the org holds nothing", () => {
    expect(seatPlans([CORE, SALES], [])).toEqual([CORE, SALES]);
  });

  it("sends the first offered plan, and core when none loaded", () => {
    expect(firstPlan([SALES])).toBe("sales");
    expect(firstPlan([])).toBe("core");
  });
});

describe("planLabel — the Core plan is the product", () => {
  it("names the Core plan after the brand, never 'Metorite' on Aroh", () => {
    expect(planLabel(CORE, "Aroh")).toBe("Aroh");
    expect(planLabel(CORE, "Metorite")).toBe("Metorite");
  });

  it("keeps the catalog name of every other plan", () => {
    expect(planLabel(SALES, "Aroh")).toBe("Sales Center");
  });
});

describe("seatAddsMember — Aroh, Core seat", () => {
  it("adds the membership on Aroh for the Core plan only", () => {
    expect(seatAddsMember("aroh", "core")).toBe(true);
    expect(seatAddsMember("aroh", "sales")).toBe(false);
    expect(seatAddsMember("metorite", "core")).toBe(false);
  });
});

describe("seatAnswer — one sentence for every answer", () => {
  const A = "akram@shaurryatele.com";

  it("says the person is a member and can sign in", () => {
    const a = seatAnswer(
      A,
      200,
      JSON.stringify({ seat: "allocated", member: { created: true, status: "active" }, registry: { created: true } }),
    );
    expect(a.ok).toBe(true);
    expect(a.text).toContain("now holds a seat and is now a member");
    expect(a.text).toContain("check again");
  });

  it("says a repeat changed nothing", () => {
    const a = seatAnswer(
      A,
      200,
      JSON.stringify({ seat: "already_held", member: { already_member: true, status: "active" } }),
    );
    expect(a.text).toBe(`${A} already held a seat and was already a member. They can sign in.`);
  });

  it("names a roster failure beside the success", () => {
    const a = seatAnswer(
      A,
      200,
      JSON.stringify({ seat: "allocated", member: { status: "active" }, registry: { error: "the Console roster answered 500" } }),
    );
    expect(a.ok).toBe(true);
    expect(a.text).toContain("The Console roster was not updated");
  });

  it("reads the seat-cap refusal as a sentence", () => {
    const a = seatAnswer(
      A,
      409,
      JSON.stringify({
        detail: { reason: "seat_cap_exceeded", buy_more: { plan_slug: "core", purchased: 25, assigned: 25 } },
      }),
    );
    expect(a.ok).toBe(false);
    expect(a.text).toBe("Not done (409): every seat is in use (25 of 25). Raise the seat count first.");
  });

  it("names the tier that is full", () => {
    const a = seatAnswer(
      A,
      409,
      JSON.stringify({
        detail: { reason: "seat_cap_exceeded", buy_more: { plan_slug: "pro", plan_name: "Pro", purchased: 2, assigned: 2 } },
      }),
    );
    expect(a.text).toBe("Not done (409): every Pro seat is in use (2 of 2). Raise the seat count first.");
  });

  it("reads the route's own refusal", () => {
    const a = seatAnswer(A, 503, JSON.stringify({ error: "the gateway operator door is not configured. Nothing was changed." }));
    expect(a.text).toBe("Not done (503): the gateway operator door is not configured. Nothing was changed.");
  });

  it("reads a Console string detail, and a body that is not JSON", () => {
    expect(seatAnswer(A, 403, JSON.stringify({ detail: "organization is suspended; seats are locked" })).text).toBe(
      "Not done (403): organization is suspended; seats are locked",
    );
    expect(seatAnswer(A, 502, "Bad Gateway").text).toBe("Not done (502): Bad Gateway");
    expect(seatAnswer(A, 500, "").text).toBe("Not done (500): no reason was given");
  });
});
