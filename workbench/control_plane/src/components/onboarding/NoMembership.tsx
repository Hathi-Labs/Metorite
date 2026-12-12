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
 * only after a press, because each of them signed in here.
 *
 * The design refresh (AROH-8, `NEXT_PUBLIC_DESIGN_REFRESH=1`) puts the same
 * screen in its onboarding frame. An Aroh build does it with no flag
 * (AROH-10f, task 6050), and its three acts are the pills of the look: one
 * main act, and each other act a second one. With the default brand an
 * `OnboardingAct` is the shared `Button` at size `lg`. In an Aroh build the
 * place of the heading holds the title of the page, and the fact is a notice
 * in the card, above the acts (owner, 2026-12-11).
 *
 * Fence: `noMembership.test.tsx`.
 */
import { useState } from "react";

import Icon from "@/components/Icon";
import { OrglessAccounts } from "@/components/AccountSwitcher";
import { OnboardingAct } from "@/components/onboarding/OnboardingAct";
import { OnboardingFrame, OnboardingNotice } from "@/components/onboarding/OnboardingFrame";
import Button from "@/components/ui/Button";
import { addAccount, fetchAccounts, readAccounts, signOutAll, signOutThis, type Accounts } from "@/lib/accountSwitch";
import { arohLook, productName } from "@/lib/brand";
import { onboardingFrameOn } from "@/lib/designRefresh";
import { offersSignup, useSignupOpen } from "@/lib/signupStatus";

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

type Busy = "switch" | "signout" | "check" | null;

export function NoMembershipActs({
  email,
  onCheckAgain,
  offerSignup = true,
}: {
  email: string;
  onCheckAgain: () => Promise<void>;
  /** Task 6206: false hides "Create a new organization". */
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

export function NoMembership({ email, onCheckAgain }: { email: string; onCheckAgain: () => Promise<void> }) {
  const lead = (
    <>
      You signed in as <span className="break-words font-medium text-foreground">{email}</span>.
    </>
  );
  // Task 6206: an Aroh build offers "Create a new organization" only when
  // signup is open here. With signup off the act led to the signup-off page,
  // whose one act led back to this screen. Until the answer comes, and on any
  // error, the act stays hidden (`lib/signupStatus.ts`). The default brand
  // does not ask, and keeps the act as before.
  const aroh = arohLook();
  const signupOpen = useSignupOpen(aroh);
  const acts = <NoMembershipActs email={email} onCheckAgain={onCheckAgain} offerSignup={offersSignup(aroh, signupOpen)} />;
  if (aroh) {
    return (
      <OnboardingFrame full scene="welcome" heading={`Welcome to ${productName()}`} lead={lead}>
        <div className="mb-5">
          <OnboardingNotice>{NO_MEMBERSHIP_TITLE}.</OnboardingNotice>
        </div>
        {acts}
      </OnboardingFrame>
    );
  }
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
