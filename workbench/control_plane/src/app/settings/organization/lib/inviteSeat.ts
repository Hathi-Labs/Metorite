/**
 * The invite outcome, and what to tell the admin.
 *
 * Owning spec: `project-docs/specs/launch_surface.md` §6.3 · LS-8. D49.
 *
 * The invite assigns no seat (task 4255). Membership holds the Core seat, and
 * the Customer Console refuses an assign of it with 400. The Console gives the
 * Core seat at the member's first sign-in.
 */

import { signInPlace } from "@/lib/brand";

/**
 * What the invite hop reported about the NOTIFICATION email (WS-30 SC-2c, D50).
 *
 * "disabled" is the shipped default (`MEMBER_INVITE_EMAIL_ENABLED` unset) and is
 * NOT a failure — the admin is told nothing, because there was nothing to
 * attempt. "failed" is the one state the admin must act on: the deployment DOES
 * send invite mail and this one did not go out, so the colleague will not hear
 * about the invite unless somebody tells them. A bare boolean cannot separate
 * those two, which is exactly the defect (review round 1, F2) this type closes.
 */
export type EmailChannel = "disabled" | "sent" | "failed";

/** What happened to the invite. */
export type InviteOutcome =
  /** The invite itself failed. Nothing exists. */
  | { kind: "invite-failed"; message: string }
  /** The member exists. */
  | { kind: "invited"; email: EmailChannel };

/** Whether the flow left a usable member behind. */
export function memberExists(outcome: InviteOutcome): boolean {
  return outcome.kind !== "invite-failed";
}

/** A successful invite. */
export function afterInvite(email: EmailChannel = "disabled"): InviteOutcome {
  return { kind: "invited", email };
}

/** The invite itself failed. */
export function fromInviteFailure(message: string): InviteOutcome {
  return { kind: "invite-failed", message };
}

/**
 * The sentence shown to the admin. A non-fatal outcome names the member as
 * existing first, so that nobody sends the invite again.
 */
export function describe(outcome: InviteOutcome, name: string): string {
  if (outcome.kind === "invite-failed") return outcome.message;
  const who = name.trim() || "The member";
  return `${who} is now a member.` + emailSentence(outcome.email);
}

/**
 * The email channel's clause — appended, never leading, because the MEMBER
 * existing is the fact the admin must not misread (the paragraph above), and
 * the mail is secondary. "disabled" says NOTHING: on a deployment that never
 * sends invite mail there is no news, and "no email went out" would read as a
 * failure on every single invite (the F2 defect, verbatim).
 */
function emailSentence(email: EmailChannel): string {
  switch (email) {
    case "sent":
      return " A notification email is on its way to them.";
    case "failed":
      return ` The notification email did NOT go out — tell them to sign in with this address at ${signInPlace()}.`;
    case "disabled":
      return "";
  }
}

/**
 * Whether the dialog should stay open so the admin reads the message.
 *
 * A clean invite closes — the roster behind it is the confirmation. Anything
 * that needs a decision stays, because a message that appears as the dialog
 * closes is a message nobody reads.
 */
export function shouldStayOpen(outcome: InviteOutcome): boolean {
  if (outcome.kind === "invite-failed") {
    return true;
  }
  // An armed deployment whose notification did not go out needs the admin to
  // read that and act (tell the colleague themselves) — a message that appears
  // as the dialog closes is a message nobody reads, same rule as above.
  return outcome.email === "failed";
}
