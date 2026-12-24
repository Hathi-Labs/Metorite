"use client";

/**
 * The screen of a person who holds a row in a company that is not open to them
 * (SGN-2, task 6615, `signin_and_joining.md` §3.5): paused, removed, or invited
 * and not yet signed in again. `AccessGate` draws it, and `AppShell` draws no
 * app around it, as for `NoMembership`.
 *
 * It says what is true, and it offers only what works. Before rung 5 the row
 * holds the address, so the person cannot make or join a company with it. So
 * no state shows "Create my company", and no state shows "I was invited".
 *
 * - Paused and removed: sign in with another address, or sign out. Only an
 *   admin brings the person back.
 * - Invited: sign in again, because an invitation opens the company at a
 *   sign-in only (D50.3).
 *
 * It may name the company, and `NoMembership` may not. The gateway sends the
 * name only for the person row of the session address, and only with the
 * landing on. Each sign-in then proves the address. A session from before the
 * flip has no such proof (spec §4.8).
 *
 * One component for both brands. The brand changes the skin only, through
 * `OnboardingFrame` and `OnboardingAct` (task 6217).
 *
 * Fence: `membershipState.test.tsx`.
 */
import { useState } from "react";

import { OrglessAccounts } from "@/components/AccountSwitcher";
import Icon from "@/components/Icon";
import { openAnotherSignIn, SIGN_OUT_FAILED, signInAgain, signOutOf, SWITCH_FAILED } from "@/components/onboarding/accountActs";
import { OnboardingAct } from "@/components/onboarding/OnboardingAct";
import { OnboardingFrame } from "@/components/onboarding/OnboardingFrame";
import type { ClosedState } from "@/lib/access";
import { onboardingFrameOn } from "@/lib/designRefresh";

/** The heading and the one line under it. With no name it says "your company". */
export function stateWords(state: ClosedState, company?: string | null): { title: string; next: string } {
  const name = company?.trim() || "your company";
  switch (state) {
    case "suspended":
      return { title: `Your access to ${name} is paused`, next: `Ask an admin of ${name}.` };
    case "removed":
      return { title: `You are no longer a member of ${name}`, next: "" };
    case "invited":
      return { title: `You are invited to ${name}`, next: "Sign in again to open it." };
  }
}

const ICON: Record<ClosedState, "CirclePause" | "UserMinus" | "Mail"> = {
  suspended: "CirclePause",
  removed: "UserMinus",
  invited: "Mail",
};

export function MembershipStateActs({ state, email }: { state: ClosedState; email: string }) {
  const [busy, setBusy] = useState<"switch" | "signout" | null>(null);
  const [showHeld, setShowHeld] = useState(false);
  const [error, setError] = useState<string | null>(null);

  /** Run one act. A good one leaves the page, so `busy` stays on. */
  const run = async (which: "switch" | "signout", act: () => Promise<boolean>, failed: string) => {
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
        const leaves = await openAnotherSignIn(email);
        if (!leaves) setShowHeld(true);
        return leaves;
      },
      SWITCH_FAILED,
    );
  const signOut = () =>
    run(
      "signout",
      async () => {
        await signOutOf(email);
        return true;
      },
      SIGN_OUT_FAILED,
    );
  const again = () =>
    run(
      "signout",
      async () => {
        await signInAgain(email);
        return true;
      },
      SWITCH_FAILED,
    );

  const invited = state === "invited";
  // No icon on an act, and labels that sit on one line at 390 px in the Aroh
  // pill, as on the Aroh chooser (task 6341).
  const other = (
    <OnboardingAct
      rank={invited ? "second" : "main"}
      variant={invited ? "secondary" : undefined}
      loading={busy === "switch"}
      disabled={busy !== null}
      onClick={() => void anotherAddress()}
    >
      Use another address
    </OnboardingAct>
  );
  const leave = (
    <OnboardingAct
      rank={invited ? "main" : "second"}
      variant={invited ? undefined : "secondary"}
      loading={busy === "signout"}
      disabled={busy !== null}
      onClick={() => void (invited ? again() : signOut())}
    >
      {invited ? "Sign in again" : "Sign out"}
    </OnboardingAct>
  );
  return (
    <div className="space-y-2">
      {invited ? leave : other}
      {/* The accounts this browser holds, each with its own sign-out. */}
      {showHeld && <OrglessAccounts />}
      {invited ? other : !showHeld && leave}
      {error && (
        <p role="alert" className="pt-1 text-center text-xs text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

export function MembershipStateScreen({
  state,
  company,
  email,
}: {
  state: ClosedState;
  company?: string | null;
  email: string;
}) {
  const { title, next } = stateWords(state, company);
  const lead = (
    <>
      {next && <span className="block">{next}</span>}
      <span className="block">
        You signed in as <span className="break-words font-medium text-foreground">{email}</span>.
      </span>
    </>
  );
  const acts = <MembershipStateActs state={state} email={email} />;
  if (onboardingFrameOn()) {
    return (
      <OnboardingFrame full scene="welcome" heading={title} lead={lead}>
        {acts}
      </OnboardingFrame>
    );
  }
  return (
    <div data-membership-state={state} className="flex min-h-full items-center justify-center p-4 sm:p-8">
      <div className="w-full max-w-md rounded-xl border border-border bg-card p-6 sm:p-8">
        <div className="mx-auto mb-4 flex h-11 w-11 items-center justify-center rounded-full bg-muted">
          <Icon name={ICON[state]} size={20} className="text-muted-foreground" />
        </div>
        <h1 className="break-words text-center text-base font-semibold text-foreground">{title}</h1>
        <p className="mt-2 text-center text-sm text-muted-foreground">{lead}</p>
        <div className="mt-6">{acts}</div>
      </div>
    </div>
  );
}
