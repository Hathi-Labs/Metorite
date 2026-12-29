/** The rules and the words of the seat tiers on the customer page (PLN-5b). */
import { describe, expect, it } from "vitest";

import type { MemberRow, SeatRow } from "./format";
import {
  afterRead,
  APPLIES_LATER,
  APPLIES_NOW,
  brandTiers,
  changeFor,
  emailReleaseWords,
  FULL_LATER,
  FULL_NOW,
  isTiered,
  lostSeats,
  lostWords,
  planText,
  readSeatPicture,
  releasePlans,
  seatRequest,
  seatLines,
  seatText,
  seatWords,
  tierMember,
  tierOptions,
  waitingLine,
  type SeatTier,
  type TierChange,
} from "./seatTiers";

const STD: SeatTier = { plan_slug: "core", display_name: "Standard", rank: 1 };
const PRO: SeatTier = { plan_slug: "pro", display_name: "Pro", rank: 2 };
const MAX: SeatTier = { plan_slug: "max", display_name: "Max", rank: 3 };
const ALL = [STD, PRO, MAX];
const ANA = "ana@kite.example";

const member = (seats: string[], status = "active"): MemberRow => ({
  email: ANA, role: "member", status, seats,
});
const seat = (plan_slug: string, available: number): SeatRow => ({
  plan_slug, purchased: 5, assigned: 5 - available, available, oversubscribed: false,
});
const change = (over: Partial<TierChange> = {}): TierChange => ({
  member_email: ANA, to_tier: "core", to_name: "Standard",
  effective_at: "2027-01-31T00:00:00Z", blocked: false, ...over,
});

describe("the read", () => {
  const body = {
    seats: [seat("core", 1), seat("pro", 0)],
    members: [member(["pro"])],
    tiers: [STD, PRO],
    tier_changes: [change({ blocked: true })],
    tier_offers: [{ ...PRO, on_sale: false }],
  };
  it("keeps the counts, the tiers and the blocked mark of the Console", () => {
    const picture = readSeatPicture(body, 7);
    expect(picture).toEqual({
      seats: body.seats, members: body.members, tiers: body.tiers,
      changes: body.tier_changes, offers: body.tier_offers, readAt: 7,
    });
  });
  it("gives no tiers for an older Console that sends neither list", () => {
    const picture = readSeatPicture({ seats: body.seats, members: body.members }, 0);
    expect(picture?.tiers).toEqual([]);
    expect(picture?.offers).toEqual([]);
    expect(isTiered(picture!.tiers)).toBe(false);
  });
  it("is no picture without a roster, and a bad row is dropped", () => {
    for (const bad of [null, "x", {}, { seats: [] }, { members: [] }]) {
      expect(readSeatPicture(bad, 0)).toBeNull();
    }
    const odd = readSeatPicture({ ...body, tiers: [null, 3, PRO], tier_changes: "no" }, 0);
    expect(odd?.tiers).toEqual([PRO]);
    expect(odd?.changes).toEqual([]);
  });
  it("keeps the rows when a later read fails, and says that they are old", () => {
    const picture = readSeatPicture(body, 7)!;
    expect(afterRead({ picture, stale: false }, null)).toEqual({ picture, stale: true });
    const next = { ...picture, readAt: 9 };
    expect(afterRead({ picture, stale: true }, next)).toEqual({ picture: next, stale: false });
  });
});

describe("the names", () => {
  const core = { slug: "core", name: "Metorite", kind: "core", price_paise: 0, sort_order: 1 };
  it("calls the Core plan Standard on Metorite, and the product on another brand", () => {
    expect(brandTiers(ALL, "metorite", "Metorite")).toEqual(ALL);
    expect(brandTiers(ALL, "aroh", "Aroh").map((t) => t.display_name)).toEqual(["Aroh", "Pro", "Max"]);
  });
  it("names a plan in a picker by its tier only when there is more than one", () => {
    expect(planText(core, [STD, PRO], "Metorite")).toBe("Standard");
    expect(planText(core, [STD], "Metorite")).toBe("Metorite");
    expect(planText({ ...core, slug: "x", name: "Extra" }, ALL, "Metorite")).toBe("Extra");
  });
});

describe("one row", () => {
  it("reads Unassigned, the tier, and the seats beside it", () => {
    expect(seatText(member([]), ALL)).toEqual({ main: "Unassigned", more: "" });
    expect(seatText(member(["pro"]), ALL)).toEqual({ main: "Pro", more: "" });
    expect(seatText(member(["aroh", "pro"]), ALL)).toEqual({ main: "Pro", more: "Aroh" });
  });
  it("reads an app seat alone as Unassigned, and never as a seat to release", () => {
    expect(seatText(member(["aroh"]), ALL)).toEqual({ main: "Unassigned", more: "Aroh" });
    expect(tierMember(member(["aroh"]), ALL).seats).toEqual([]);
    expect(tierMember(member(["aroh", "pro"]), ALL).seats).toEqual(["pro"]);
    // No tiers: the page of one tier, which stays as it is.
    expect(tierMember(member(["aroh"]), []).seats).toEqual(["aroh"]);
  });
  it("reads as before with no tiers, which is what the page passes for one tier", () => {
    expect(seatText(member(["core"]), [])).toEqual({ main: "Seated", more: "" });
    expect(seatText(member(["core", "aroh"]), [])).toEqual({ main: "Seated", more: "core, aroh" });
  });
  it("finds the change of a member with no regard to case", () => {
    expect(changeFor(member(["pro"]), [change({ member_email: ANA.toUpperCase() })])).not.toBeNull();
    expect(changeFor({ ...member(["pro"]), email: "bo@kite.example" }, [change()])).toBeNull();
  });
});

describe("the tiers to move to", () => {
  const free = [seat("core", 1), seat("pro", 1), seat("max", 1)];
  const full = [seat("core", 0), seat("pro", 0), seat("max", 0)];
  const of = (m: MemberRow, c: TierChange | null = null, s = free, tiers = ALL) =>
    tierOptions(m, tiers, c, s).map((o) => [o.value, o.description]);

  it("says that up applies now and that down waits", () => {
    expect(of(member(["pro"]))).toEqual([["core", APPLIES_LATER], ["max", APPLIES_NOW]]);
  });
  it("says that a tier is full, and keeps the choice", () => {
    expect(of(member(["pro"]), null, full)).toEqual([["core", FULL_LATER], ["max", FULL_NOW]]);
  });
  it("leaves out the tier that already waits", () => {
    expect(of(member(["pro"]), change()).map(([v]) => v)).toEqual(["max"]);
  });
  it("is empty with one tier, with no seat, and for a person who left", () => {
    expect(of(member(["core"]), null, free, [STD])).toEqual([]);
    expect(of(member([]))).toEqual([]);
    expect(of(member(["aroh"]))).toEqual([]);
    expect(of(member(["pro"], "removed"))).toEqual([]);
    expect(of(member(["pro"], "suspended"))).toEqual([]);
    expect(of(member(["pro"], "invited"))).toHaveLength(2);
  });
});

describe("the line of a change that waits", () => {
  const before = Date.parse("2027-01-01T00:00:00Z");
  const after = Date.parse("2027-02-01T00:00:00Z");
  it("names the day with its year", () => {
    expect(waitingLine(change(), ALL, before)).toBe("Moves to Standard on 31 Jan 2027.");
  });
  it("says that a blocked change waits for a free seat", () => {
    expect(waitingLine(change({ blocked: true }), ALL, after)).toBe(
      "Moves to Standard, due since 31 Jan 2027. Waits for a free seat.",
    );
  });
  it("says that a change is due when nothing is full", () => {
    expect(waitingLine(change(), ALL, after)).toBe("Due to move to Standard since 31 Jan 2027.");
  });
  it("names a tier that the org holds no seat of, and survives a bad date", () => {
    expect(waitingLine(change({ to_tier: "pro", to_name: "Pro", effective_at: "?" }), [STD, MAX], 0))
      .toBe("Moves to Pro at the end of the paid period.");
  });
});

describe("the four requests", () => {
  const req = (act: Parameters<typeof seatRequest>[0], m = member(["pro"])) =>
    seatRequest(act, "kite", m, ALL, "core");
  it("send each act to its own route, with the org of the page", () => {
    expect(req({ kind: "move", tier: "max" })).toEqual({
      path: "/api/operator/seats/tier",
      body: { org_slug: "kite", member_email: ANA, seat_tier: "max" },
    });
    expect(req({ kind: "cancel" })).toEqual({
      path: "/api/operator/seats/tier/cancel",
      body: { org_slug: "kite", member_email: ANA },
    });
    expect(req({ kind: "assign" }, member([]))).toEqual({
      path: "/api/operator/seats",
      body: { org_slug: "kite", plan_slug: "core", email: ANA },
    });
  });
  it("release the tier that the member HOLDS, not the first plan", () => {
    expect(req({ kind: "release" }).body.plan_slug).toBe("pro");
    expect(req({ kind: "release" }, member(["aroh", "max"])).body.plan_slug).toBe("max");
    // The Aroh tab frees an app seat. This button never names one.
    expect(req({ kind: "release" }, member(["aroh"])).body.plan_slug).toBe("core");
  });
});

describe("the words after a write", () => {
  type Act = Parameters<typeof seatWords>[0];
  const say = (act: Act, status: number | undefined, body: unknown, before: TierChange | null = null) =>
    seatWords(act, member(["pro"]), { status, text: JSON.stringify(body) }, ALL, before);
  const move: Act = { kind: "move", tier: "core" };
  const moved = (over: object) => ({
    changed: false, from_tier: "pro", seat_tier: "core", effective_at: null, blocked: false, ...over,
  });

  it("says what a move did: now, later, blocked, or nothing", () => {
    expect(say(move, 200, moved({ changed: true })).text).toBe(`${ANA} is now on Standard.`);
    expect(say(move, 200, moved({ effective_at: "2027-01-31T00:00:00+00:00" })).text).toBe(
      `${ANA} keeps Pro until 31 Jan 2027, and then moves to Standard.`,
    );
    expect(say(move, 200, moved({ effective_at: "2026-01-31T00:00:00Z", blocked: true })).text).toBe(
      `${ANA} keeps Pro until a Standard seat is free.`,
    );
    expect(say(move, 200, moved({ seat_tier: "pro" })).text).toBe(`${ANA} stays on Pro.`);
  });
  it("says that a change it replaced no longer waits", () => {
    const up = moved({ changed: true, seat_tier: "max" });
    expect(say({ kind: "move", tier: "max" }, 200, up, change()).text).toBe(
      `${ANA} is now on Max. The move to Standard no longer waits.`,
    );
    const same = moved({ effective_at: "2027-01-31T00:00:00Z" });
    expect(say(move, 200, same, change()).text).not.toContain("no longer");
  });
  it("says what a cancel and a release did", () => {
    expect(say({ kind: "cancel" }, 200, { cancelled: true }).text).toBe(
      `The change is cancelled. ${ANA} keeps the present tier.`,
    );
    expect(say({ kind: "cancel" }, 200, { cancelled: false }).text).toBe(`No change was waiting for ${ANA}.`);
    expect(say({ kind: "release" }, 200, { released: true }, change()).text).toBe(
      `${ANA} holds no Pro seat now. They stay on the list. The move to Standard no longer waits.`,
    );
    expect(say({ kind: "release" }, 200, { released: false }).text).toContain("held no Pro seat");
  });
  it("says that a tier is full, with the numbers of the Console", () => {
    const full = { detail: { reason: "seat_cap_exceeded", buy_more: {
      plan_slug: "max", plan_name: "Max", purchased: 2, assigned: 2 } } };
    for (const kind of ["move", "assign"] as const) {
      const said = say(kind === "move" ? { kind, tier: "max" } : { kind }, 409, full);
      expect(said).toEqual({ ok: false, text:
        "Not done (409): every Max seat is in use (2 of 2). Raise the seat count first. " +
        `This request changed nothing for ${ANA}.` });
    }
  });
  it("does not contradict the Console when the seat changed at the same moment", () => {
    const text = "The seat of this person changed at the same moment. Try again.";
    const said = say(move, 409, { detail: { reason: "seat_changed", message: text } }).text;
    expect(said).toContain("changed at the same moment");
    expect(said).toContain("This request changed nothing");
    expect(said).not.toContain("did not change");
  });
  it("says a release with one tier, and names no tier", () => {
    const say1 = (body: unknown) =>
      seatWords({ kind: "release" }, member(["core"]), { status: 200, text: JSON.stringify(body) }, [], null).text;
    expect(say1({ released: true })).toBe(`${ANA} holds no seat now. They stay on the list.`);
    expect(say1({ released: false })).toBe(`${ANA} held no seat any more.`);
  });
  it("🔴 never says that a Pro member holds no seat, on a Console with no tiers", () => {
    const answer = { status: 200, text: '{"released":false}' };
    expect(seatWords({ kind: "release" }, member(["pro"]), answer, [], null)).toEqual({
      ok: false,
      text: `Nothing changed. ${ANA} still holds: pro.`,
    });
  });
  it("says after a release by email what the Console released", () => {
    const pro = { slug: "pro", name: "Pro" };
    const by = (status: number | undefined, body: unknown, m: MemberRow | null) =>
      emailReleaseWords(ANA, pro, { status, text: JSON.stringify(body) }, m, ALL);
    expect(by(200, { released: true }, null)).toEqual({ ok: true, text: `${ANA}'s Pro seat is free again.` });
    const none = `${ANA} held no Pro seat, so nothing changed.`;
    expect(by(200, { released: false }, null)).toEqual({ ok: false, text: none });
    expect(by(200, { released: false }, member([])).text).toBe(`${none} They hold no seat.`);
    expect(by(200, { released: false }, member(["aroh", "core"])).text).toBe(`${none} They hold: Aroh, Standard.`);
    // An old roster can still name the plan. The answer is newer.
    expect(by(200, { released: false }, member(["pro"])).text).toBe(none);
    for (const [status, body] of [[200, {}], [502, {}], [undefined, "x"]] as const) {
      expect(by(status, body, null).text).toContain("did not confirm");
    }
    expect(by(404, { detail: "no such member" }, null)).toMatchObject({ ok: false });
  });
  it("relays each other refusal word for word", () => {
    const said = [
      [403, { detail: "organization is suspended; seats are locked" }, "organization is suspended; seats are locked"],
      [403, { detail: "Forbidden" }, "Forbidden"],
      [409, { detail: { reason: "no_seat", message: "This person holds no seat yet.", buy_more: null } }, "This person holds no seat yet"],
      [401, { error: "operator session required" }, "operator session required"],
    ] as const;
    for (const [status, body, words] of said) {
      expect(say(move, status, body)).toEqual({
        ok: false, text: `Not done (${status}): ${words}. This request changed nothing for ${ANA}.`,
      });
    }
  });
  it("never says that nothing changed when that is not known", () => {
    const acts: Act[] = [move, { kind: "cancel" }, { kind: "release" }, { kind: "assign" }];
    for (const act of acts) {
      const unknown = [
        say(act, undefined, "no answer"),
        say(act, 502, { detail: "bad gateway" }),
        say(act, 200, {}),
        seatWords(act, member(["pro"]), { status: 200, text: "<html>" }, ALL, null),
        seatWords(act, member(["pro"]), null, ALL, null),
      ];
      for (const said of unknown) {
        expect(said.ok, JSON.stringify([act, said])).toBe(false);
        expect(said.text).toContain(`did not confirm the change for ${ANA}`);
        expect(said.text).not.toMatch(/changed nothing|Not done|Nothing/);
      }
    }
  });
  it("keeps the sentence of the seat route for the Aroh membership", () => {
    const text = `the app did not confirm that ${ANA} is a member: no answer. The seat stays.`;
    expect(say({ kind: "assign" }, 502, { error: text }).text).toContain("The seat stays");
    expect(say({ kind: "assign" }, 200, { assigned: true, seat: "allocated" }).text).toBe(`${ANA} now holds a seat.`);
  });
});

describe("seatLines", () => {
  const seat = (plan_slug: string, assigned: number, purchased: number, oversubscribed = false) =>
    ({ plan_slug, assigned, purchased, available: Math.max(0, purchased - assigned), oversubscribed });
  it("gives the Console's own counts, by name with more than one plan", () => {
    expect(seatLines([seat("core", 21, 25)], [])).toEqual([{ text: "21 / 25 seats", over: false }]);
    expect(seatLines([seat("core", 8, 9), seat("pro", 7, 6, true)], ALL)).toEqual([
      { text: "Standard 8 / 9", over: false },
      { text: "Pro 7 / 6", over: true },
    ]);
    expect(seatLines([], ALL)).toEqual([]);
  });
});

describe("a seat with no person", () => {
  const seat = (plan_slug: string, assigned: number) =>
    ({ plan_slug, assigned, purchased: 9, available: 9 - assigned, oversubscribed: false });
  it("🔴 is the count of the Console over the rows that hold the plan", () => {
    const rows = [member(["core"]), member(["core", "aroh"]), member([])];
    expect(lostSeats([seat("core", 3), seat("pro", 2), seat("aroh", 1)], rows)).toEqual([
      { plan_slug: "core", count: 1 },
      { plan_slug: "pro", count: 2 },
    ]);
    // A removed person who still holds a seat is on the list, so it is not lost.
    expect(lostSeats([seat("core", 1)], [member(["core"], "removed")])).toEqual([]);
    // More rows than the count is no lost seat, and never a negative number.
    expect(lostSeats([seat("core", 0)], rows)).toEqual([]);
  });
  it("says it in a few words, or not at all", () => {
    expect(lostWords([])).toBeNull();
    expect(lostWords([{ plan_slug: "core", count: 1 }])).toBe("1 seat has no person");
    expect(lostWords([{ plan_slug: "core", count: 1 }, { plan_slug: "pro", count: 2 }])).toBe("3 seats have no person");
  });
  it("offers the plan of the lost seat first, also when nobody sells it", () => {
    const core = { slug: "core", name: "Core", kind: "core", price_paise: 1, sort_order: 1 };
    expect(releasePlans([core], [{ plan_slug: "pro", count: 1 }], ALL, "Metorite")).toEqual([
      { slug: "pro", name: "Pro" }, { slug: "core", name: "Standard" }]);
    expect(releasePlans([core], [], [], "Metorite")).toEqual([{ slug: "core", name: "Metorite" }]);
  });
});
