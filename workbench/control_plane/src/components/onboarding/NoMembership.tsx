"use client";

/**
 * The one screen of a signed-in person who is a member of no company here
 * (D51, WS-35, task 6025). `AccessGate` draws it, and `AppShell` draws no app
 * around it: no sidebar, no command bar, no assistant and no polls.
 *
 * The person reads one fact and gets three acts: sign in with another
 * address, ask an admin, or sign out. "Check again" and the self-serve signup
 * (D51) stay below, as quiet links.
 *
 * ⚠️ It never says which company or which address would work, because that
 * tells a stranger about a member. The one address on it is the one that the
 * person signed in with. The accounts that this browser already holds show
 * only after a press, because each of them signed in here. The hint for a
 * member who used a second address of their own (task 4546) shows to every
 * person here, so it says nothing about who is a member.
 *
 * The design refresh (AROH-8, `NEXT_PUBLIC_DESIGN_REFRESH=1`) puts the same
 * screen in its onboarding frame. An Aroh build does it with no flag
 * (AROH-10f, task 6050), and its three acts are the pills of the look: one
 * main act, and each other act a second one. With the default brand an
 * `OnboardingAct` is the shared `Button` at size `lg`. In an Aroh build the
 * place of the heading holds the title of the page, and the fact is a notice
 * in the card, above the acts (owner, 2026-12-11).
 *
 * An Aroh build draws the chooser of task 6341 in its place
 * (`NoMembershipChooser`, below): a greeting, "Start my company" and "Join my
 * company". The default brand keeps this screen and its rules unchanged
 * (Ishaan, 2026-12-16: the new onboarding is Aroh only).
 *
 * Fence: `noMembership.test.tsx`, and `noMembershipChooser.aroh.test.tsx` for
 * the chooser.
 */
import { useState } from "react";

import Icon from "@/components/Icon";
import { OrglessAccounts } from "@/components/AccountSwitcher";
import { OnboardingAct } from "@/components/onboarding/OnboardingAct";
import { GlassPanel, OnboardingFrame } from "@/components/onboarding/OnboardingFrame";
import Button from "@/components/ui/Button";
import { addAccount, fetchAccounts, readAccounts, signOutAll, signOutThis, type Accounts } from "@/lib/accountSwitch";
import { arohLook, productName } from "@/lib/brand";
import { onboardingFrameOn } from "@/lib/designRefresh";
import {
  offersSignup,
  signupOffer,
  useSignupAnswer,
  useSignupOpen,
  type SignupOffer,
} from "@/lib/signupStatus";

import styles from "./onboarding.module.css";

export const NO_MEMBERSHIP_TITLE = "This address is not a member of any company here";

/** The message that "Ask an admin" copies. It names only the person's own address. */
export function adminMessage(email: string): string {
  return (
    `Hello. I signed in to ${productName()} with ${email}, but that address is not a member of our company there. ` +
    "Please invite it: open Organisation, then Members & roles, then Invite. " +
    "Then tell me, and I will sign in again. Thank you."
  );
}

/** The other accounts of a read: those that are not this person's address. */
function othersOf(email: string, { enabled, others }: Accounts): Accounts["others"] {
  const mine = email.trim().toLowerCase();
  return enabled ? others.filter((o) => o.email.trim().toLowerCase() !== mine) : [];
}

/**
 * ⚠️ An invitation does not open the app by itself. `invited` becomes
 * `active` at the next sign-in (`routes/signin.py`), and never from a read.
 * So a check that finds no access says what does work.
 */
export const STILL_NO_ACCESS = "Still no access. If an admin invited you, sign out and sign in again.";

/**
 * Task 4546: a member tried 25 times to sign in with a second address of their
 * own, because they wanted that inbox. Both screens show this to everyone.
 */
export function otherAddressHint(): string {
  return (
    `Already use ${productName()} with another address? Sign in with that one. ` +
    "Then open Email and add this inbox."
  );
}

type Busy = "switch" | "signout" | "check" | null;

export function NoMembershipActs({
  email,
  onCheckAgain,
  offerSignup = true,
}: {
  email: string;
  onCheckAgain: () => Promise<void>;
  /** Tasks 6206 and 6232: false hides "Create a new organization". */
  offerSignup?: boolean;
}) {
  const [busy, setBusy] = useState<Busy>(null);
  const [copied, setCopied] = useState<"no" | "yes" | "failed">("no");
  const [showHeld, setShowHeld] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);

  /** Run one act. A good one leaves the page, so `busy` stays on. */
  const run = async (which: Exclude<Busy, null>, act: () => Promise<boolean>, failed: string) => {
    setBusy(which);
    setError(null);
    let leaves = false;
    try {
      leaves = await act();
    } catch {
      setError(failed);
    }
    if (!leaves) setBusy(null);
  };

  const anotherAddress = () =>
    run(
      "switch",
      async () => {
        // ⚠️ The read that throws. A read that failed must not look like "no
        // switcher", because that arm signs out of every account.
        const held = await readAccounts();
        if (othersOf(email, held).length > 0) {
          setShowHeld(true);
          return false;
        }
        // With no switcher there is no slot to keep this account in.
        if (!held.enabled) await signOutAll();
        else if (!(await addAccount())) throw new Error("the accounts route refused");
        return true;
      },
      "Could not open the sign-in page. Check your connection, then try again.",
    );

  const signOut = () =>
    run(
      "signout",
      async () => {
        // A read that failed signs out of every account: a sign-out that
        // leaves too little is the safe fault (`signOutThis`).
        const others = othersOf(email, await fetchAccounts(false));
        if (others.length === 0) await signOutAll();
        else await signOutThis(email, others[0]);
        return true;
      },
      "Could not sign out. Check your connection, then try again.",
    );

  const copyMessage = async () => {
    try {
      await navigator.clipboard.writeText(adminMessage(email));
      setCopied("yes");
    } catch {
      setCopied("failed");
    }
  };

  const checkAgain = () => {
    setChecked(false);
    return run(
      "check",
      async () => {
        await onCheckAgain();
        setChecked(true);
        return false;
      },
      "Could not check. Check your connection, then try again.",
    );
  };

  return (
    <div>
      <div className="space-y-2">
        <OnboardingAct
          icon="UserPlus"
          loading={busy === "switch"}
          disabled={busy !== null}
          onClick={() => void anotherAddress()}
        >
          Sign in with another address
        </OnboardingAct>
        <p className="text-center text-xs text-muted-foreground">{otherAddressHint()}</p>
        {/* The accounts this browser holds, each with its own sign-out. */}
        {showHeld && <OrglessAccounts />}
        <OnboardingAct
          rank="second"
          variant="secondary"
          icon={copied === "yes" ? "Check" : "Copy"}
          onClick={() => void copyMessage()}
        >
          Ask an admin
        </OnboardingAct>
        <p role="status" className="text-center text-xs text-muted-foreground">
          {copied === "yes"
            ? "Message copied. Send it to an admin of your company."
            : copied === "failed"
              ? "Could not copy. Select the message below, and copy it by hand."
              : "This copies a short message that you can send."}
        </p>
        {copied === "failed" && (
          <p data-admin-message="" className="select-all break-words rounded-lg border border-border bg-secondary p-3 text-left text-xs text-foreground">
            {adminMessage(email)}
          </p>
        )}
        {!showHeld && (
          <OnboardingAct
            rank="second"
            variant="secondary"
            icon="LogOut"
            loading={busy === "signout"}
            disabled={busy !== null}
            onClick={() => void signOut()}
          >
            Sign out
          </OnboardingAct>
        )}
      </div>
      {error && (
        <p role="alert" className="mt-3 text-center text-xs text-destructive">
          {error}
        </p>
      )}
      <div className="mt-6 flex flex-col items-center gap-3 border-t border-border pt-4">
        <Button variant="text" loading={busy === "check"} disabled={busy !== null} onClick={() => void checkAgain()}>
          I was invited. Check again
        </Button>
        {checked && busy !== "check" && (
          <div className="flex flex-col items-center gap-2">
            <p role="status" className="text-center text-xs text-muted-foreground">
              {STILL_NO_ACCESS}
            </p>
            <Button variant="secondary" size="sm" icon="LogOut" loading={busy === "signout"} disabled={busy !== null} onClick={() => void signOut()}>
              Sign out and sign in again
            </Button>
          </div>
        )}
        {offerSignup && (
          <Button variant="text" href="/signup">
            Create a new organization
          </Button>
        )}
      </div>
    </div>
  );
}

/**
 * The screen of a person with no company. An Aroh build draws the chooser of
 * task 6341. The default brand draws the screen of task 6232, unchanged.
 * The brand is fixed for a build, so each build always takes one arm.
 */
export function NoMembership({
  email,
  name,
  onCheckAgain,
}: {
  email: string;
  /** The display name of the session, for the greeting of the Aroh chooser. */
  name?: string | null;
  onCheckAgain: () => Promise<void>;
}) {
  return arohLook() ? (
    <NoMembershipChooser email={email} name={name} onCheckAgain={onCheckAgain} />
  ) : (
    <ClassicNoMembership email={email} onCheckAgain={onCheckAgain} />
  );
}

function ClassicNoMembership({ email, onCheckAgain }: { email: string; onCheckAgain: () => Promise<void> }) {
  const lead = (
    <>
      You signed in as <span className="break-words font-medium text-foreground">{email}</span>.
    </>
  );
  // Task 6232 (AROH-11f): the screen offers "Create a new organization" only
  // when signup is open here, in both brands. With signup off the act led to
  // the signup-off page, which has no way back. Until the answer comes, and on
  // any error, the act stays hidden (`lib/signupStatus.ts`).
  const signupOpen = useSignupOpen();
  const acts = <NoMembershipActs email={email} onCheckAgain={onCheckAgain} offerSignup={offersSignup(signupOpen)} />;
  if (onboardingFrameOn()) {
    return (
      <OnboardingFrame full scene="welcome" heading={NO_MEMBERSHIP_TITLE} lead={lead}>
        {acts}
      </OnboardingFrame>
    );
  }
  return (
    <div data-no-membership="" className="flex min-h-full items-center justify-center p-4 sm:p-8">
      <div className="w-full max-w-md rounded-xl border border-border bg-card p-6 sm:p-8">
        <div className="mx-auto mb-4 flex h-11 w-11 items-center justify-center rounded-full bg-muted">
          <Icon name="Building2" size={20} className="text-muted-foreground" />
        </div>
        <h1 className="text-center text-base font-semibold text-foreground">{NO_MEMBERSHIP_TITLE}</h1>
        <p className="mt-2 text-center text-sm text-muted-foreground">{lead}</p>
        <div className="mt-6">{acts}</div>
      </div>
    </div>
  );
}

// ══ The Aroh chooser (task 6341) ═════════════════════════════════════════════
//
// A welcoming chooser (task 6341, 2026-12-15). A real Aroh prospect got stuck
// on the screen above, whose heading said what the person is NOT, and whose
// way to start a company was a quiet link at the foot. In an Aroh build:
//
// - The heading greets the person ("Welcome, Dana"). It never says what the
//   person is not.
// - Two cards, side by side (stacked on a phone, Start first): "Start my
//   company" (the main act, to `/signup`) and "Join my company" (copy a
//   message for an admin).
// - "Not you?" beside the address signs in with another address.
// - Quiet links at the foot: check again, and sign out.
//
// Start shows unless the server said that signup is OFF (`signupOffer`). On
// an error it shows: the `/signup` page itself says so when signup is off.
// While the answer waits, the Start card keeps its place as an invisible
// placeholder of the same size, with no link. With signup off, "Copy invite
// request" becomes the main act, so the view still has one.
//
// The design refresh (`NEXT_PUBLIC_DESIGN_REFRESH=1`) puts the chooser in the
// glass onboarding frame. With the flag off, the same chooser stands on the
// plain page. The default brand never draws it.

/** The heading of the screen: a greeting, never what the person is not. */
export function welcomeHeading(name?: string | null): string {
  const first = firstName(name);
  // Ishaan, 2026-12-15: a bare "Welcome" is weak. With no first name the
  // heading names the product.
  return first ? `Welcome, ${first}` : `Welcome to ${productName()}`;
}

/** The first word of a display name, or "" when there is none, or it is an address. */
export function firstName(name?: string | null): string {
  const first = (name ?? "").trim().split(/\s+/)[0] ?? "";
  return first.includes("@") ? "" : first.slice(0, 40);
}

/** The act of the Join card: it copies a message that asks an admin for an invite. */
export const COPY_INVITE_REQUEST = "Copy invite request";

export function NoMembershipChooserActs({
  email,
  onCheckAgain,
  offerSignup = "show",
}: {
  email: string;
  onCheckAgain: () => Promise<void>;
  /**
   * `hide` only when the server said signup is off: no "Start my company"
   * (task 6341). `pending` while the answer waits: a placeholder that keeps
   * the place of the card, with no link (`signupOffer` of `lib/signupStatus.ts`).
   */
  offerSignup?: SignupOffer;
}) {
  const [busy, setBusy] = useState<Busy>(null);
  const [copied, setCopied] = useState<"no" | "yes" | "failed">("no");
  const [showHeld, setShowHeld] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);

  /** Run one act. A good one leaves the page, so `busy` stays on. */
  const run = async (which: Exclude<Busy, null>, act: () => Promise<boolean>, failed: string) => {
    setBusy(which);
    setError(null);
    let leaves = false;
    try {
      leaves = await act();
    } catch {
      setError(failed);
    }
    if (!leaves) setBusy(null);
  };

  const anotherAddress = () =>
    run(
      "switch",
      async () => {
        // ⚠️ The read that throws. A read that failed must not look like "no
        // switcher", because that arm signs out of every account.
        const held = await readAccounts();
        if (othersOf(email, held).length > 0) {
          setShowHeld(true);
          return false;
        }
        // With no switcher there is no slot to keep this account in.
        if (!held.enabled) await signOutAll();
        else if (!(await addAccount())) throw new Error("the accounts route refused");
        return true;
      },
      "Could not open the sign-in page. Check your connection, then try again.",
    );

  const signOut = () =>
    run(
      "signout",
      async () => {
        // A read that failed signs out of every account: a sign-out that
        // leaves too little is the safe fault (`signOutThis`).
        const others = othersOf(email, await fetchAccounts(false));
        if (others.length === 0) await signOutAll();
        else await signOutThis(email, others[0]);
        return true;
      },
      "Could not sign out. Check your connection, then try again.",
    );

  const copyMessage = async () => {
    try {
      await navigator.clipboard.writeText(adminMessage(email));
      setCopied("yes");
    } catch {
      setCopied("failed");
    }
  };

  const checkAgain = () => {
    setChecked(false);
    return run(
      "check",
      async () => {
        await onCheckAgain();
        setChecked(true);
        return false;
      },
      "Could not check. Check your connection, then try again.",
    );
  };

  const product = productName();
  const pending = offerSignup === "pending";
  // The Join card is the main act only when the server said that signup is off.
  const joinIsMain = offerSignup === "hide";
  // While the answer waits, the Start card is drawn invisible: it keeps its
  // size, so the grid does not move when the answer comes. It has no link and
  // its act is disabled, so it takes no press and no focus (review, task 6341).
  const start = (
    <div data-signup-start={pending ? "pending" : "ready"} aria-hidden={pending || undefined} className={pending ? "invisible h-full" : "contents"}>
      <GlassPanel className="h-full onboarding-enter-late" bodyClassName={styles.option}>
        <h2 className={styles.optionTitle}>Start my company on {product}</h2>
        <p className={styles.optionText}>You&apos;ll be the owner. Takes about a minute.</p>
        <div className={styles.optionAct}>
          <OnboardingAct href={pending ? undefined : "/signup"} disabled={pending || busy !== null}>
            Create my company
          </OnboardingAct>
        </div>
      </GlassPanel>
    </div>
  );
  const join = (
    <GlassPanel className={`h-full ${joinIsMain ? "onboarding-enter-late" : "onboarding-enter-later"}`} bodyClassName={styles.option}>
      <h2 className={styles.optionTitle}>Join my company</h2>
      <p className={styles.optionText}>
        Your company already uses {product}? Ask your admin to invite{" "}
        <span className="break-words font-medium text-foreground">{email}</span>.
      </p>
      <div className={styles.optionAct}>
        {/* Task 6341: one act system. No icon on either act, and a label that
            sits on one line at 390 px. The status line below says it copied. */}
        <OnboardingAct
          rank={joinIsMain ? "main" : "second"}
          variant={joinIsMain ? "primary" : "secondary"}
          onClick={() => void copyMessage()}
        >
          {COPY_INVITE_REQUEST}
        </OnboardingAct>
        {copied !== "no" && (
          <p role="status" className="mt-2 text-center text-xs text-muted-foreground">
            {copied === "yes"
              ? "Message copied. Send it to an admin of your company."
              : "Could not copy. Select the message below, and copy it by hand."}
          </p>
        )}
        {copied === "failed" && (
          <p data-admin-message="" className="mt-2 select-all break-words rounded-lg border border-border bg-secondary p-3 text-left text-xs text-foreground">
            {adminMessage(email)}
          </p>
        )}
      </div>
    </GlassPanel>
  );

  return (
    <div data-no-membership-acts="">
      <p className="mt-2 text-center text-sm leading-relaxed text-muted-foreground">
        You signed in as{" "}
        {/* The address and "Not you?" wrap as one unit, so on a phone they
            share the second line and nothing is left alone on a line. */}
        <span className="inline-block max-w-full">
          <span className="break-words font-medium text-foreground">{email}</span>
          <span aria-hidden="true"> · </span>
          <Button
            variant="text"
            size="none"
            loading={busy === "switch"}
            disabled={busy !== null}
            onClick={() => void anotherAddress()}
            aria-label="Not you? Sign in with another address"
          >
            Not you?
          </Button>
        </span>
      </p>
      <p className="mx-auto mt-2 max-w-md text-center text-xs leading-relaxed text-muted-foreground">
        {otherAddressHint()}
      </p>
      {/* "Not you?" signs in with another address. The accounts this browser
          holds show here after the press, each with its own sign-out. */}
      {showHeld && (
        <div className="mx-auto mt-6 max-w-sm">
          <OrglessAccounts />
        </div>
      )}
      <div aria-busy={pending || undefined} className={`mt-10 grid gap-4 sm:gap-6 ${joinIsMain ? "mx-auto max-w-sm" : "sm:grid-cols-2"}`}>
        {!joinIsMain && start}
        {join}
      </div>
      {error && (
        <p role="alert" className="mt-4 text-center text-xs text-destructive">
          {error}
        </p>
      )}
      <div className="mt-6 flex flex-col items-center gap-2">
        <div className="flex flex-wrap items-center justify-center gap-x-6 gap-y-1">
          <Button variant="text" loading={busy === "check"} disabled={busy !== null} onClick={() => void checkAgain()}>
            I was invited — check again
          </Button>
          <Button variant="text" loading={busy === "signout"} disabled={busy !== null} onClick={() => void signOut()}>
            Sign out
          </Button>
        </div>
        {checked && busy !== "check" && (
          <div className="flex flex-col items-center gap-2">
            <p role="status" className="text-center text-xs text-muted-foreground">
              {STILL_NO_ACCESS}
            </p>
            <Button variant="secondary" size="sm" icon="LogOut" loading={busy === "signout"} disabled={busy !== null} onClick={() => void signOut()}>
              Sign out and sign in again
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}

export function NoMembershipChooser({
  email,
  name,
  onCheckAgain,
}: {
  email: string;
  /** The display name of the session, for the greeting. */
  name?: string | null;
  onCheckAgain: () => Promise<void>;
}) {
  // Task 6341: "Start my company" shows unless the server said that signup is
  // off. On an error it shows, and the `/signup` page says so when signup is
  // off. While the answer waits, a placeholder keeps its place
  // (`useSignupAnswer` of `lib/signupStatus.ts`). Aroh only: the default
  // brand keeps the fail-closed rule of task 6232.
  const answer = useSignupAnswer();
  const heading = welcomeHeading(name);
  const acts = <NoMembershipChooserActs email={email} onCheckAgain={onCheckAgain} offerSignup={signupOffer(answer)} />;
  if (onboardingFrameOn()) {
    return (
      <OnboardingFrame full wide scene="welcome" heading={heading}>
        {acts}
      </OnboardingFrame>
    );
  }
  return (
    <div data-no-membership="" className="flex min-h-full items-center justify-center p-4 sm:p-8">
      <div className="w-full max-w-[760px]">
        <h1 className="text-center text-2xl font-semibold tracking-tight text-foreground">{heading}</h1>
        {acts}
      </div>
    </div>
  );
}
