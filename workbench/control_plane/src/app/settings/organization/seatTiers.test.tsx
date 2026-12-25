/**
 * The seat tiers of the Seat assignments tab (PLN-5a, `seat_plans.md` §5).
 *
 * The two claims that matter most:
 *
 * > With one tier, or with a Console older than this tab, nothing changes.
 *
 * > The Console decides, and the tab only says what it answered.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { updateDay } from "@/app/projects/lib/projectUpdateLine";

import { SeatRowCard } from "./SeatsTab";
import type { SeatRow, SeatTier, TierChange } from "./lib/seatRoster";
import {
  APPLIES_LATER,
  APPLIES_NOW,
  LOCKED_ORG,
  NOT_CONFIRMED,
  cancelWriteWords,
  changeFor,
  planName,
  readSeatTiers,
  seatBadge,
  tierOptions,
  tierWriteWords,
  waitingLine,
} from "./lib/seatTiers";

const STANDARD: SeatTier = { plan_slug: "core", display_name: "Standard", rank: 1 };
const PRO: SeatTier = { plan_slug: "pro", display_name: "Pro", rank: 2 };
const MAX: SeatTier = { plan_slug: "max", display_name: "Max", rank: 3 };
const TWO = [STANDARD, PRO];

const row = (over: Partial<SeatRow> = {}): SeatRow => ({
  email: "priya@example.com",
  displayName: "Priya",
  status: "active",
  roles: ["member"],
  seats: ["pro"],
  unknownToBilling: false,
  ...over,
});

const change = (over: Partial<TierChange> = {}): TierChange => ({
  member_email: "Priya@example.com",
  to_tier: "core",
  to_name: "Standard",
  effective_at: "2031-03-01T00:00:00Z",
  blocked: false,
  ...over,
});

const NOW = Date.parse("2031-02-01T00:00:00Z");
const when = (iso: string) => `<${iso.slice(0, 10)}>`;
const said = (status: number, body: unknown) => tierWriteWords(status, body, "Priya", TWO, when);

/** One row, drawn as the tab draws it. */
function drawn(r: SeatRow, tiers: SeatTier[], waits: TierChange | null, canManage = true): string {
  return renderToStaticMarkup(
    <SeatRowCard
      row={r}
      canManage={canManage}
      plan="core"
      busy={false}
      onAssign={() => undefined}
      onRelease={() => undefined}
      badge={seatBadge(r, tiers)}
      waiting={waits ? waitingLine(waits, tiers, when, NOW) : null}
      blocked={waits?.blocked ?? false}
      moves={tierOptions(r, tiers, waits, canManage)}
      onMove={() => undefined}
      onCancelMove={() => undefined}
    />,
  );
}

describe("the read", () => {
  it("gives two empty lists for a Console older than the tab, and for a bad shape", () => {
    const none = { tiers: [], changes: [] };
    expect(readSeatTiers(null)).toEqual(none);
    expect(readSeatTiers({ plans: [], members: [] })).toEqual(none);
    expect(
      readSeatTiers({ tiers: "x" as unknown as SeatTier[], tier_changes: {} as unknown as TierChange[] }),
    ).toEqual(none);
  });

  it("finds the change of a member with no regard to the case of the email", () => {
    expect(changeFor(row(), [change()])).toEqual(change());
    expect(changeFor(row({ email: "other@example.com" }), [change()])).toBeNull();
  });
});

describe("with one tier, or with no tier list, the row is the row of today", () => {
  it.each([
    ["one tier", [STANDARD]],
    ["no tier list", [] as SeatTier[]],
  ])("%s", (_name, tiers) => {
    const seated = row({ seats: ["core"] });
    expect(seatBadge(seated, tiers)).toBe("Seated");
    expect(tierOptions(seated, tiers, null, true)).toEqual([]);
    const html = drawn(seated, tiers, null);
    expect(html).toContain(">Seated<");
    expect(html).not.toContain("Change tier");
    expect(html).not.toContain("flex-wrap");
    expect(html).not.toContain("<button");
  });
});

describe("with two tiers", () => {
  it("names the tier and never the slug", () => {
    expect(seatBadge(row({ seats: ["core"] }), TWO)).toBe("Standard");
    expect(seatBadge(row(), TWO)).toBe("Pro");
    expect(planName("core", TWO)).toBe("Standard");
    expect(planName("center-ops", TWO)).toBe("center-ops");
  });

  it("keeps Seated for a member who holds a plan that is no tier", () => {
    expect(seatBadge(row({ seats: ["center-ops"] }), TWO)).toBe("Seated");
    expect(tierOptions(row({ seats: ["center-ops"] }), TWO, null, true)).toEqual([]);
  });

  it("says when each move applies, before the click", () => {
    expect(tierOptions(row({ seats: ["core"] }), TWO, null, true)).toEqual([
      { value: "pro", label: "Pro", description: APPLIES_NOW },
    ]);
    expect(tierOptions(row(), TWO, null, true)).toEqual([
      { value: "core", label: "Standard", description: APPLIES_LATER },
    ]);
  });

  it("keeps an unassigned member on the list with no tier control", () => {
    const free = row({ seats: [] });
    expect(seatBadge(free, TWO)).toBe("Unassigned");
    const html = drawn(free, TWO, null);
    expect(html).toContain(">Unassigned<");
    expect(html).not.toContain("Change tier");
  });

  it.each(["suspended", "removed"] as const)("offers no move to a %s member", (status) => {
    expect(tierOptions(row({ status }), TWO, null, true)).toEqual([]);
  });

  it("offers a move to an invited member who holds a seat", () => {
    expect(tierOptions(row({ status: "invited" }), TWO, null, true)).toHaveLength(1);
  });

  it("draws no control without the capability, and still shows the tier and the change", () => {
    const html = drawn(row(), TWO, change(), false);
    expect(html).toContain(">Pro<");
    expect(html).toContain("Moves to Standard on");
    expect(html).not.toContain("<button");
  });
});

describe("a change that waits", () => {
  it("shows the tier, the date and a cancel control", () => {
    expect(waitingLine(change(), TWO, when, NOW)).toBe("Moves to Standard on <2031-03-01>.");
    const html = drawn(row(), TWO, change());
    expect(html).toContain("Cancel change for Priya");
    // The only other tier already waits, so there is nothing else to pick.
    expect(html).not.toContain("Change tier of");
  });

  it("offers the tiers that do not wait", () => {
    expect(
      tierOptions(row({ seats: ["max"] }), [...TWO, MAX], change(), true).map((o) => o.value),
    ).toEqual(["pro"]);
  });

  it("says that a blocked change waits for a free seat", () => {
    const late = change({ blocked: true, effective_at: "2031-01-01T00:00:00Z" });
    expect(waitingLine(late, TWO, when, NOW)).toBe(
      "Moves to Standard, due since <2031-01-01>. Waits for a free seat.",
    );
    expect(drawn(row(), TWO, late)).toContain("text-warning");
  });

  it("does not name a past date as a date to come", () => {
    expect(
      waitingLine(change({ effective_at: "2031-01-01T00:00:00Z" }), TWO, when, NOW),
    ).toBe("Due to move to Standard since <2031-01-01>.");
  });

  it("names a tier that the org holds no seat of, and shows no bad date", () => {
    const noSeatOf = [STANDARD, MAX];
    expect(waitingLine(change({ to_tier: "pro", to_name: "Pro" }), noSeatOf, when, NOW)).toBe(
      "Moves to Pro on <2031-03-01>.",
    );
    // The last fallback, for a read with no name at all.
    expect(waitingLine(change({ to_tier: "pro", to_name: "" }), noSeatOf, when, NOW)).toContain("Moves to pro");
    expect(waitingLine(change({ effective_at: "soon" }), TWO, when, NOW)).toBe(
      "Moves to Standard at the end of the paid period.",
    );
  });
});

describe("the words after a write are the answer of the Console", () => {
  const answer = {
    changed: false, from_tier: "pro", seat_tier: "core", effective_at: null, blocked: false,
  };

  it("says a move that applied", () => {
    expect(said(200, { ...answer, changed: true, from_tier: "core", seat_tier: "pro" })).toEqual({
      kind: "done", text: "Priya is now on Pro.",
    });
  });

  it("says a move that waits, a blocked one, and one that changed nothing", () => {
    expect(said(200, { ...answer, effective_at: "2031-03-01T00:00:00+00:00" }).text).toBe(
      "Priya keeps Pro until <2031-03-01>, and then moves to Standard.",
    );
    expect(said(200, { ...answer, effective_at: "2031-01-01T00:00:00+00:00", blocked: true }).text)
      .toBe("Priya keeps Pro until a Standard seat is free.");
    expect(said(200, { ...answer, seat_tier: "pro" }).text).toBe("Priya stays on Pro.");
  });

  it("shows the sentence of the Console for a full tier", () => {
    const buy_more = {
      plan_slug: "pro", plan_name: "Pro", purchased: 2, assigned: 2,
      additional_seats_required: 1, price_inr: null,
    };
    expect(said(409, { detail: { reason: "seat_cap_exceeded", buy_more } })).toEqual({
      kind: "problem",
      text: "Pro is at capacity — 2 of 2 seats assigned. Buy 1 more seat to assign another.",
    });
  });

  it("shows the message of a refusal, such as an inactive member", () => {
    expect(
      said(409, { detail: { reason: "member_inactive", message: "This person is not an active member." } }).text,
    ).toBe("This person is not an active member.");
  });

  it("says that a locked organization cannot change its seats", () => {
    expect(said(403, { detail: "organization is suspended; seats are locked" }).text).toBe(LOCKED_ORG);
    // The other 403 is about the actor, so it keeps its own sentence.
    expect(said(403, { detail: "the acting member is not an active admin of this organization" }).text)
      .toBe("the acting member is not an active admin of this organization");
  });

  it("claims nothing when no answer came", () => {
    expect(said(502, { detail: "Gateway unreachable." }).text).toBe(NOT_CONFIRMED);
    expect(said(422, { detail: [{ loc: ["body"] }] }).text).toBe("The seat did not change. Try again.");
  });

  it("says a cancel, and a cancel with nothing to cancel", () => {
    expect(cancelWriteWords(200, { cancelled: true }, "Priya").text).toContain("is cancelled");
    expect(cancelWriteWords(200, { cancelled: false }, "Priya").text).toBe(
      "No change was waiting for Priya.",
    );
    expect(cancelWriteWords(503, null, "Priya")).toEqual({ kind: "problem", text: NOT_CONFIRMED });
  });
});

describe("the date", () => {
  it("is the day with the year in the zone of the member, with no clock time", () => {
    const line = (zone: string) =>
      waitingLine(change(), TWO, (iso) => updateDay(iso, zone), NOW);
    expect(line("Asia/Kolkata")).toBe("Moves to Standard on 1 Mar 2031.");
    expect(line("America/New_York")).toBe("Moves to Standard on 28 Feb 2031.");
  });

  it("warns, before the click, that the way back down can wait", () => {
    expect(APPLIES_NOW).toMatch(/^Applies now\. A move back down waits .*if paid time is left\.$/);
  });
});

describe("the tab", () => {
  const tab = readFileSync(fileURLToPath(new URL("./SeatsTab.tsx", import.meta.url)), "utf-8");

  it("reads everything again after a tier write, in success and in failure", () => {
    const write = tab.slice(tab.indexOf("const writeTier"), tab.indexOf('if (plane === "unconfigured")'));
    expect(write).toMatch(/finally \{[\s\S]*await load\(\);[\s\S]*await onChanged\(\);/);
    expect(write).not.toMatch(/setPlans|setTiers|setChanges/);
  });
});
