/**
 * The invite outcome fence (R7 · `launch_surface.md` §6.3 / LS-8).
 *
 * The claim: **the admin can always tell whether the member exists.**
 */

import { describe, expect, it } from "vitest";

import {
  afterInvite,
  describe as describeOutcome,
  fromInviteFailure,
  memberExists,
  shouldStayOpen,
} from "./inviteSeat";

describe("a good invite", () => {
  it("reports the member, sends nobody to assign a seat, and closes", () => {
    const out = afterInvite();
    expect(out.kind).toBe("invited");
    expect(memberExists(out)).toBe(true);
    // Task 4255: membership holds the Core seat, so there is no seat step.
    expect(describeOutcome(out, "Priya")).toBe("Priya is now a member.");
    expect(shouldStayOpen(out)).toBe(false);
  });
});

describe("the invite itself failed", () => {
  it("reports the gateway's reason and claims no member", () => {
    const out = fromInviteFailure("this address is already an active member");
    expect(out.kind).toBe("invite-failed");
    expect(memberExists(out)).toBe(false);
    // The gateway's own detail, verbatim — not wrapped in a sentence that
    // implies a member now exists.
    expect(describeOutcome(out, "Priya")).toBe(
      "this address is already an active member",
    );
    expect(shouldStayOpen(out)).toBe(true);
  });
});

describe("the message survives a missing display name", () => {
  it("falls back to a generic subject rather than an empty one", () => {
    // Display name is optional on the invite form, so this is the common case,
    // not an edge case. " is now a member" reads as a bug.
    expect(describeOutcome(afterInvite(), "")).toMatch(/^The member is now a member/);
    expect(describeOutcome(afterInvite(), "   ")).toMatch(/^The member/);
  });
});

describe("the notification email channel (SC-2c, D50 — review r1 finding F2)", () => {
  it("says NOTHING when the deployment does not send invite mail", () => {
    // The shipped default. "No email went out" on a box that never sends would
    // read as a failure on every single invite — the F2 defect, verbatim.
    const out = afterInvite();
    expect(out.kind === "invite-failed" ? "" : out.email).toBe("disabled");
    expect(describeOutcome(out, "Priya")).not.toMatch(/email/i);
    expect(shouldStayOpen(out)).toBe(false);
  });

  it("mentions the mail is on its way when it went out, and still closes", () => {
    const out = afterInvite("sent");
    expect(describeOutcome(out, "Priya")).toMatch(/notification email is on its way/);
    // A clean invite with a clean send needs no decision from the admin.
    expect(shouldStayOpen(out)).toBe(false);
  });

  it("keeps the dialog OPEN on an armed-but-failed send, with the next action", () => {
    // The one email state the admin must act on: the deployment DOES send
    // invite mail and this one did not go out, so nobody will tell the
    // colleague unless the admin does.
    const out = afterInvite("failed");
    const said = describeOutcome(out, "Priya");
    expect(said).toMatch(/^Priya is now a member/); // member-first, always
    expect(said).toMatch(/did NOT go out/);
    expect(said).toMatch(/tell them to sign in/);
    expect(shouldStayOpen(out)).toBe(true);
  });
});
