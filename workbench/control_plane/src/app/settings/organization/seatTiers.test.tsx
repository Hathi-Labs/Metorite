/**
 * The seat tiers of the Seat assignments tab (PLN-5a, `seat_plans.md` §5).
 *
 * The two claims that matter most:
 *
 * > With one tier, or with a Console older than this tab, nothing changes.
 *
 * > The Console decides, and the tab only says what it answered.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { updateDay } from "@/app/projects/lib/projectUpdateLine";

import SeatsTab, { SeatRowCard, SeatsView, postSeat, readSeats } from "./SeatsTab";
import { FIRST_LOAD, afterRead, controlAfterWrite, type SeatPlane } from "./lib/seatPlane";
import type { SeatRow, SeatTier, TierChange } from "./lib/seatRoster";
import {
  APPLIES_LATER,
  APPLIES_NOW,
  FULL_LATER,
  FULL_NOW,
  assignWriteWords,
  cancelWriteWords,
  changeFor,
  lockedOrg,
  notConfirmed,
  planName,
  readSeatTiers,
  releaseLabel,
  releaseWriteWords,
  seatBadge,
  tierOptions,
  tierWriteWords,
  waitingLine,
  type SeatWords,
} from "./lib/seatTiers";

/**
 * There is no DOM in vitest here, so no test can click. These mocks draw the real
 * control and keep the props that the tab gave it. A test then calls the handler
 * that a click would call. `e2e/seat-tiers.spec.ts` clicks the real tab.
 */
const drew = vi.hoisted(() => ({
  controls: new Map<string, { onClick?: () => void; onChange?: (value: string) => void }>(),
  capabilities: [] as string[],
}));
vi.mock("@/components/ui/Button", async (original) => {
  const real = await original<typeof import("@/components/ui/Button")>();
  const Real = real.default;
  return {
    ...real,
    default: (props: React.ComponentProps<typeof Real>) => {
      const label = (props as { "aria-label"?: string })["aria-label"];
      drew.controls.set(label ?? String(props.children), props as { onClick?: () => void });
      return <Real {...props} />;
    },
  };
});
vi.mock("@/components/ui/SelectButton", async (original) => {
  const real = await original<typeof import("@/components/ui/SelectButton")>();
  const Real = real.default;
  return {
    ...real,
    default: (props: React.ComponentProps<typeof Real>) => {
      drew.controls.set(props.label, props);
      return <Real {...props} />;
    },
  };
});
vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({ access: { email: "a@example.com", capabilities: drew.capabilities } }),
}));

beforeEach(() => {
  drew.controls.clear();
  drew.capabilities = [];
});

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
const said = (status: number, body: unknown, before: TierChange | null = null) =>
  tierWriteWords(status, body, "Priya", [...TWO, MAX], when, before);
const free = (core: number, pro: number) =>
  [["core", core], ["pro", pro]].map(([plan_slug, available]) => ({
    plan_slug: String(plan_slug), purchased: 9, assigned: 1, available: Number(available), oversubscribed: false,
  }));
const PLANS = free(5, 5);

/** One row, drawn as the tab draws it. */
function drawn(r: SeatRow, tiers: SeatTier[], waits: TierChange | null, canManage = true): string {
  return renderToStaticMarkup(
    <SeatRowCard
      row={r}
      canManage={canManage}
      plan="core"
      busy={false}
      locked={false}
      onAssign={() => undefined}
      onRelease={() => undefined}
      badge={seatBadge(r, tiers)}
      waiting={waits ? waitingLine(waits, tiers, when, NOW) : null}
      blocked={waits?.blocked ?? false}
      moves={tierOptions(r, tiers, waits, canManage, PLANS)}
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
    expect(tierOptions(seated, tiers, null, true, PLANS)).toEqual([]);
    const html = drawn(seated, tiers, null);
    expect(html).toContain(">Seated<");
    expect(html).not.toContain("Change tier");
    expect(html).not.toContain("flex-wrap");
    expect(html).not.toContain("<button");
  });
});

describe("with one tier, an app seat is named", () => {
  it.each([
    [["aroh"], "Aroh"],
    [["aroh", "core"], "Seated · Aroh"],
  ])("%j reads %s, and the button names the seat that it frees", (seats, badge) => {
    const member = row({ seats });
    expect(seatBadge(member, [STANDARD])).toBe(badge);
    const html = drawn(member, [STANDARD], null);
    expect(html).toContain(`>${badge}<`);
    expect(html).toContain("Release Aroh");
    // On a phone the button takes its own line, so the name stays whole.
    expect(html).toContain("flex-wrap sm:flex-nowrap");
    expect(html).toContain("w-full shrink-0 items-center justify-end gap-2 sm:w-auto");
  });

  it("another plan keeps the plain words", () => {
    expect(seatBadge(row({ seats: ["center-ops"] }), [STANDARD])).toBe("Seated");
    expect(releaseLabel("center-ops")).toBe("Release");
    expect(releaseLabel(undefined)).toBe("Release");
  });

  it("the answer names the app, and promises no new seat", () => {
    const say = (released: boolean, offered: string) =>
      releaseWriteWords(200, { released }, "Cy", "aroh", offered, [STANDARD], null).text;
    expect(say(true, "core")).toBe("Cy holds no Aroh seat now. They stay on the roster.");
    expect(say(true, "center-ops")).toBe("Cy holds no Aroh seat now. They stay on the roster.");
    expect(say(false, "core")).toBe("Cy held no Aroh seat any more, so nothing changed.");
  });
});

describe("with two tiers", () => {
  it("names the tier and never the slug", () => {
    expect(seatBadge(row({ seats: ["core"] }), TWO)).toBe("Standard");
    expect(seatBadge(row(), TWO)).toBe("Pro");
    expect(planName("core", TWO)).toBe("Standard");
    expect(planName("center-ops", TWO)).toBe("center-ops");
  });

  it("reads a plan that is no tier beside the tier, and never as the seat", () => {
    expect(seatBadge(row({ seats: ["aroh"] }), TWO)).toBe("Unassigned · Aroh");
    expect(seatBadge(row({ seats: ["aroh", "pro"] }), TWO)).toBe("Pro · Aroh");
    expect(seatBadge(row({ seats: ["center-ops"] }), TWO)).toBe("Unassigned · center-ops");
    expect(tierOptions(row({ seats: ["center-ops"] }), TWO, null, true, PLANS)).toEqual([]);
  });

  it("says when each move applies, before the click", () => {
    expect(tierOptions(row({ seats: ["core"] }), TWO, null, true, PLANS)).toEqual([
      { value: "pro", label: "Pro", description: APPLIES_NOW },
    ]);
    expect(tierOptions(row(), TWO, null, true, PLANS)).toEqual([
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
    expect(tierOptions(row({ status }), TWO, null, true, PLANS)).toEqual([]);
  });

  it("offers no move without the capability, also when nothing waits", () => {
    expect(tierOptions(row(), TWO, null, false, PLANS)).toEqual([]);
    expect(drawn(row(), TWO, null, false)).not.toContain("<button");
  });

  it("offers a move to an invited member who holds a seat", () => {
    expect(tierOptions(row({ status: "invited" }), TWO, null, true, PLANS)).toHaveLength(1);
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
      tierOptions(row({ seats: ["max"] }), [...TWO, MAX], change(), true, PLANS).map((o) => o.value),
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
      text: "No new seat for Priya. Pro is at capacity — 2 of 2 seats assigned. Buy 1 more seat to assign another.",
    });
  });

  it("shows the message of a refusal, such as an inactive member", () => {
    expect(
      said(409, { detail: { reason: "member_inactive", message: "This person is not an active member." } }).text,
    ).toBe("This person is not an active member.");
  });

  it("says that a locked organization cannot change its seats", () => {
    expect(said(403, { detail: "organization is suspended; seats are locked" }).text).toBe(lockedOrg("Priya"));
    // The other 403 is about the actor, so it keeps its own sentence.
    expect(said(403, { detail: "the acting member is not an active admin of this organization" }).text)
      .toBe("the acting member is not an active admin of this organization");
  });

  it("claims nothing when no answer came", () => {
    expect(said(502, { detail: "Gateway unreachable." }).text).toBe(notConfirmed("Priya"));
    expect(said(422, { detail: [{ loc: ["body"] }] }).text).toBe("The seat of Priya did not change. Try again.");
  });

  it("says a cancel, and a cancel with nothing to cancel", () => {
    expect(cancelWriteWords(200, { cancelled: true }, "Priya").text).toContain("is cancelled");
    expect(cancelWriteWords(200, { cancelled: false }, "Priya").text).toBe(
      "No change was waiting for Priya.",
    );
    expect(cancelWriteWords(503, null, "Priya")).toEqual({ kind: "problem", text: notConfirmed("Priya") });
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

describe("the menu does not promise a seat that the page does not have", () => {
  const words = (r: SeatRow, core: number, pro: number) =>
    tierOptions(r, TWO, null, true, free(core, pro))[0];

  it("keeps the pick, and says that no seat is free", () => {
    const up = words(row({ seats: ["core"] }), 5, 0);
    expect(up).toEqual({ value: "pro", label: "Pro", description: FULL_NOW });
    expect(up.disabled).toBeUndefined();
    expect(FULL_NOW).toMatch(/^No free seat now/);
  });

  it("names a full lower tier as a need at the end, not as a refusal", () => {
    const down = words(row(), 0, 5);
    expect(down.description).toBe(FULL_LATER);
    expect(FULL_LATER).toMatch(/^Applies at the end/);
  });
});

describe("a waiting change that the pick replaces", () => {
  const max = { changed: false, from_tier: "max", seat_tier: "pro", effective_at: "2031-03-01T00:00:00Z", blocked: false };

  it("is named when the move applies now, and when it waits", () => {
    expect(said(200, { ...max, changed: true, from_tier: "pro", seat_tier: "max", effective_at: null }, change()).text)
      .toBe("Priya is now on Max. The move to Standard no longer waits.");
    expect(said(200, max, change()).text).toBe(
      "Priya keeps Max until <2031-03-01>, and then moves to Pro. The move to Standard no longer waits.",
    );
  });

  it("is not named when none waited, when the same one still waits, and on a refusal", () => {
    expect(said(200, max).text).not.toContain("no longer");
    expect(said(200, { ...max, seat_tier: "core" }, change()).text).not.toContain("no longer");
    expect(said(409, { detail: "no" }, change()).text).not.toContain("no longer");
  });
});

describe("the words after Assign and Release", () => {
  const release = (slug: string, offered: string, tiers = TWO, before: TierChange | null = null) =>
    releaseWriteWords(200, { released: true }, "Priya", slug, offered, tiers, before).text;

  it("promises a new assign only when the tab offers one", () => {
    expect(release("pro", "core")).toBe(
      "Priya holds no Pro seat now. If a seat is free, the next sign-in can take one.",
    );
    expect(release("center-ops", "center-ops", [])).toContain("can be reassigned");
    expect(release("center-ops", "core")).toBe("Priya holds no seat now. They stay on the roster.");
  });

  it("says that a released seat drops the change that waited", () => {
    expect(release("pro", "core", TWO, change())).toContain("The move to Standard no longer waits.");
  });

  it("names the person when no answer came", () => {
    expect(assignWriteWords(503, null, "Priya")).toEqual({ kind: "problem", text: notConfirmed("Priya") });
    expect(releaseWriteWords(502, null, "Priya", "pro", "core", TWO, null).text).toBe(notConfirmed("Priya"));
  });
});

describe("a write and the read after it (the result shows in every state)", () => {
  const overview = {
    plans: PLANS,
    members: [{ email: "priya@example.com", role: "member", status: "active", seats: ["core"] }],
    tiers: TWO,
    tier_changes: [],
  };
  const reply = (status: number, body: unknown) =>
    (async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch;
  const drops = (async () => {
    throw new TypeError("Failed to fetch");
  }) as unknown as typeof fetch;
  const goodRows = async () => afterRead(FIRST_LOAD, await readSeats(reply(200, overview)));
  const move = (via: typeof fetch) =>
    postSeat("tier", {}, (s, p) => tierWriteWords(s, p, "Priya", TWO, when, null), via);
  const page = (plane: SeatPlane, words: SeatWords | null, busy = "") =>
    renderToStaticMarkup(
      <SeatsView
        plane={plane}
        said={words}
        members={[
          { email: "priya@example.com", display_name: "Priya", status: "active", roles: [] },
          { email: "sam@example.com", display_name: "Sam", status: "active", roles: [] },
        ]}
        loading={false}
        busy={busy}
        zone="Asia/Kolkata"
        canManage
        onRetry={() => undefined}
        onDismiss={() => undefined}
        onWrite={() => undefined}
      />,
    );
  const region = (html: string, role: string) => html.slice(html.indexOf(`<div role="${role}">`));
  const WORKED = { changed: true, from_tier: "core", seat_tier: "pro", effective_at: null, blocked: false };

  it("write works, read throws: the result, the rows and Try again", async () => {
    const words = await move(reply(200, WORKED));
    const plane = afterRead(await goodRows(), await readSeats(drops));
    const html = page(plane, words);
    expect(region(html, "status")).toContain("Priya is now on Pro.");
    expect(html).toContain("Could not refresh");
    expect(html).toContain("Try again");
    expect(html).toContain("Change tier of Priya");
    expect(html).not.toMatch(/nothing (has|was) changed/i);
  });

  it("write 503, read 503: the problem and the rows, not the unconfigured notice", async () => {
    const words = await move(reply(503, { detail: "down" }));
    const html = page(afterRead(await goodRows(), await readSeats(reply(503, {}))), words);
    expect(region(html, "alert")).toContain("did not confirm the change for Priya");
    expect(html).toContain("Could not refresh");
    expect(html).toContain("Change tier of Priya");
    expect(html).not.toContain("not configured");
  });

  it.each([
    ["unconfigured", 503],
    ["restricted", 403],
    ["ambiguous", 409],
    ["error", 500],
  ])("shows the result beside the %s notice", async (state, status) => {
    const plane = afterRead(FIRST_LOAD, await readSeats(reply(status, {})));
    expect(plane.view).toBe(state);
    const html = page(plane, { kind: "done", text: "Priya is now on Pro." });
    expect(html).toContain("Priya is now on Pro.");
    expect(html).not.toMatch(/nothing (has|was) changed/i);
  });

  it("drops the rows when the Console says that this account may not see them", async () => {
    const plane = afterRead(await goodRows(), await readSeats(reply(403, {})));
    expect(plane).toEqual({ view: "restricted", data: null, stale: false });
  });

  it("a good read clears the stale mark", async () => {
    const stale = afterRead(await goodRows(), await readSeats(drops));
    expect(stale.stale).toBe(true);
    expect(afterRead(stale, await readSeats(reply(200, overview))).stale).toBe(false);
  });

  it("disables every write control while one write runs", async () => {
    const plane = await goodRows();
    const buttons = (html: string) => html.match(/<button[^>]*aria-label="Change tier[^>]*>/g) ?? [];
    expect(buttons(page(plane, null))[0]).not.toContain('disabled=""');
    expect(buttons(page(plane, null, "sam@example.com"))[0]).toContain('disabled=""');
  });
});

describe("the tab is wired to what it read", () => {
  const ben = { email: "ben@example.com", display_name: "Ben", status: "active" as const, roles: [] };
  const asha = { email: "asha@example.com", display_name: "Asha", status: "active" as const, roles: [] };
  const billed = (email: string, slug: string) => ({ email, role: "member", status: "active", seats: [slug] });
  // The numbers do not add up, on purpose: the tab repeats them and computes none.
  const payload = {
    plans: [
      { plan_slug: "core", purchased: 20, assigned: 3, available: 11, oversubscribed: false },
      { plan_slug: "pro", purchased: 30, assigned: 4, available: 12, oversubscribed: false },
    ],
    members: [billed(asha.email, "core"), billed(ben.email, "pro")],
    tiers: TWO,
    tier_changes: [change({ member_email: ben.email, blocked: true })],
  };
  const draw = async (body: unknown, members: (typeof ben)[], onWrite = vi.fn()) => {
    const read = (async () => new Response(JSON.stringify(body))) as unknown as typeof fetch;
    const html = renderToStaticMarkup(
      <SeatsView
        plane={afterRead(FIRST_LOAD, await readSeats(read))}
        said={null}
        members={members}
        loading={false}
        busy=""
        zone="Asia/Kolkata"
        canManage
        onRetry={() => undefined}
        onDismiss={() => undefined}
        onWrite={onWrite}
      />,
    );
    return { html, onWrite };
  };

  it("repeats the three counts of each tier under its name", async () => {
    const { html } = await draw(payload, []);
    const words = html.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ");
    expect(words).toContain("Standard 20 Purchased 3 Assigned 11 Available");
    expect(words).toContain("Pro 30 Purchased 4 Assigned 12 Available");
  });

  it("draws the tier and the blocked change that the read carried", async () => {
    const { html } = await draw(payload, [ben]);
    expect(html).toContain(">Pro</span>");
    expect(html).toContain("Waits for a free seat.");
    expect(html).toContain("text-warning");
  });

  it("a pick posts the tier to the tier door, and a cancel goes to the cancel door", async () => {
    const { onWrite } = await draw(payload, [asha, ben]);
    drew.controls.get("Change tier of Asha")?.onChange?.("pro");
    drew.controls.get("Cancel change for Ben")?.onClick?.();
    expect(onWrite.mock.calls.map((c) => [c[1], c[2], c[3]])).toEqual([
      ["move", "tier", { member_email: asha.email, seat_tier: "pro" }],
      ["cancel", "tier/cancel", { member_email: ben.email }],
    ]);
  });

  it("an app seat is no seat here: Assign for its holder, and Release names the tier", async () => {
    const cy = { email: "cy@example.com", display_name: "Cy", status: "active" as const, roles: [] };
    const seats = (email: string, slugs: string[]) => ({ ...billed(email, ""), seats: slugs });
    const body = {
      ...payload,
      // A plan that a person can be given, so the tab draws Assign.
      plans: [{ ...payload.plans[1] }],
      members: [seats(cy.email, ["aroh"]), seats(ben.email, ["aroh", "pro"])],
    };
    const { html, onWrite } = await draw(body, [cy, ben]);
    expect(html).toContain("Unassigned · Aroh");
    expect(html).toContain("1 of 2");
    drew.controls.get("Assign seat")?.onClick?.();
    drew.controls.get("Release")?.onClick?.();
    expect(onWrite.mock.calls.map((c) => [c[1], c[3]])).toEqual([
      ["assign", { member_email: cy.email, plan_slug: "pro", source: "alacarte" }],
      ["release", { member_email: ben.email, plan_slug: "pro" }],
    ]);
  });

  it("with one tier, the button that names Aroh frees that seat and no other", async () => {
    const cy = { email: "cy@example.com", display_name: "Cy", status: "active" as const, roles: [] };
    const body = {
      ...payload,
      tiers: [STANDARD],
      tier_changes: [],
      plans: [payload.plans[0]],
      members: [{ ...billed(cy.email, ""), seats: ["aroh", "core"] }],
    };
    const { onWrite } = await draw(body, [cy]);
    expect(drew.controls.has("Release")).toBe(false);
    drew.controls.get("Release Aroh")?.onClick?.();
    expect(onWrite.mock.calls.map((c) => [c[1], c[3]])).toEqual([
      ["release", { member_email: cy.email, plan_slug: "aroh" }],
    ]);
  });

  it("does not say that a seat went away when none was released", () => {
    const said = releaseWriteWords(200, { released: false }, "Ben", "pro", "pro", TWO, null);
    expect(said).toEqual({ kind: "done", text: "Ben held no Pro seat any more, so nothing changed." });
  });

  it("a write goes to the door that it names", async () => {
    const urls: string[] = [];
    const via = (async (url: string) => {
      urls.push(url);
      return new Response("{}");
    }) as unknown as typeof fetch;
    const words = (): SeatWords => ({ kind: "done", text: "" });
    await postSeat("tier", {}, words, via);
    await postSeat("tier/cancel", {}, words, via);
    expect(urls).toEqual(["/api/billing/seats/tier", "/api/billing/seats/tier/cancel"]);
  });

  it.each([
    [[] as string[], true],
    [["billing:purchase"], false],
  ])("the tab itself asks for the capability: %j", (capabilities, refused) => {
    drew.capabilities = capabilities;
    const html = renderToStaticMarkup(<SeatsTab members={[]} loading={false} onChanged={() => undefined} />);
    expect(html.includes("Assign / Release are not")).toBe(refused);
  });
});

describe("the control that takes the focus back", () => {
  const c = (act: string | undefined, disabled = false) => ({ act, disabled });
  it("is the same act, else the first control that works, else the row", () => {
    expect(controlAfterWrite([c("cancel"), c("move")], "move")).toBe(1);
    expect(controlAfterWrite([c("cancel"), c("release")], "move")).toBe(0);
    expect(controlAfterWrite([c("move", true), c("release")], "move")).toBe(1);
    expect(controlAfterWrite([], "release")).toBe(-1);
  });
});
