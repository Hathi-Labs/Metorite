"use client";

/**
 * The card of a person with no free seat (SGN-7, task 6620,
 * `signin_and_joining.md` §3.2). The landing refused the sign-in with the code
 * `seat-waiting`, so nobody is signed in here.
 *
 * It says only what is true for every tier: no seat is free FOR THIS PERSON, and
 * the admins see that they wait. The gateway writes that row before it answers.
 * It names no person and no company, because the URL is public.
 *
 * - Check again is a new sign-in with the provider of the last one. For the
 *   email code it sends a new code, and the label says so.
 * - Sign out calls no `signOut()`. No session of this person exists, and another
 *   account can still be live in this browser.
 * - With no memory of the last sign-in, the sign-in buttons take the place of
 *   the two acts.
 *
 * One component for both brands. The brand changes the skin only, through
 * `OnboardingFrame` and `OnboardingAct` (task 6217).
 *
 * Fence: `seatWaiting.test.tsx`.
 */
import { signIn } from "next-auth/react";
import { useEffect, useState, type ReactNode } from "react";

import type { ConfiguredProvider } from "@/authPosture";
import { OnboardingAct } from "@/components/onboarding/OnboardingAct";
import { ClassicCard, OnboardingFrame } from "@/components/onboarding/OnboardingFrame";
import { onboardingFrameOn } from "@/lib/designRefresh";
import { OTP_SENDS_PER_HOUR } from "@/lib/emailOtp";

import { SEAT_WAITING_LINE } from "./errorCopy";
import { forgetSignIn, lastSignIn, type LastSignIn } from "./seatWaiting";

export const SEAT_WAITING_TITLE = "You are waiting for a seat";
/** A person who is the only admin has nobody to ask. It is true for everybody else too. */
export const ONLY_ADMIN_LINE = "If you are the admin, contact support.";
export const CHECK_FAILED = "Could not check again. Check your connection, then try again.";

/**
 * The last sign-in of this tab: undefined until the page read it, then the
 * sign-in or null. Read in an effect, because the server has no storage.
 */
export function useLastSignIn(on: boolean, providers: ConfiguredProvider[]): LastSignIn | null | undefined {
  const [last, setLast] = useState<LastSignIn | null | undefined>(undefined);
  useEffect(() => {
    if (!on) return;
    // Wrapped, so the effect reaches no setState synchronously
    // (react-hooks/set-state-in-effect).
    const run = async () => setLast(lastSignIn(providers));
    void run();
  }, [on, providers]);
  return last;
}

export function SeatWaitingActs({ last, callbackUrl }: { last: LastSignIn | undefined; callbackUrl: string }) {
  const [busy, setBusy] = useState<"check" | "leave" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const byMail = last?.email;

  const again = async () => {
    if (!last) return;
    setBusy("check");
    setError(null);
    try {
      // A good one leaves the page, so `busy` stays on. No account picker: this
      // is the same person again.
      await signIn(last.id, byMail ? { email: byMail, callbackUrl } : { callbackUrl });
    } catch {
      setError(CHECK_FAILED);
      setBusy(null);
    }
  };
  const leave = () => {
    setBusy("leave");
    forgetSignIn();
    // A full load, so no text of this person stays on the page.
    window.location.assign("/signin");
  };

  return (
    <div className="space-y-2">
      <OnboardingAct loading={busy === "check"} disabled={!last || busy !== null} onClick={() => void again()}>
        {byMail ? "Check again by email code" : "Check again"}
      </OnboardingAct>
      <OnboardingAct
        rank="second"
        variant="secondary"
        loading={busy === "leave"}
        disabled={busy !== null}
        onClick={leave}
      >
        Sign out
      </OnboardingAct>
      {/* The card gives the alignment: left in the frame, centred in the classic card. */}
      <p className="break-words pt-1 text-xs text-muted-foreground">
        {byMail
          ? `We send a new code to ${byMail}. When a seat is free, the code signs you in. We can send ${OTP_SENDS_PER_HOUR} codes in an hour.`
          : "When a seat is free, Check again signs you in."}
      </p>
      {error && (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

export function SeatWaitingCard({
  last,
  callbackUrl,
  signInForm,
}: {
  last: LastSignIn | null | undefined;
  callbackUrl: string;
  /** The sign-in buttons of the page, for a tab with no memory of a sign-in. */
  signInForm: ReactNode;
}) {
  const unknown = last === null;
  const lead = (
    <>
      <span className="block">{SEAT_WAITING_LINE}</span>
      {unknown && <span className="block">Sign in again to check.</span>}
    </>
  );
  const acts = (
    <>
      {unknown ? signInForm : <SeatWaitingActs last={last} callbackUrl={callbackUrl} />}
      <p className="mt-3 text-xs text-muted-foreground">{ONLY_ADMIN_LINE}</p>
    </>
  );
  if (onboardingFrameOn()) {
    return (
      <OnboardingFrame full scene="signin" heading={SEAT_WAITING_TITLE} lead={lead}>
        <div data-seat-waiting="" className="[&>*:first-child]:mt-0">{acts}</div>
      </OnboardingFrame>
    );
  }
  return (
    <div data-seat-waiting="" className="flex min-h-dvh items-center justify-center p-4 sm:p-8">
      <ClassicCard icon="Hourglass" heading={SEAT_WAITING_TITLE} lead={lead}>
        <div className="text-center">{acts}</div>
      </ClassicCard>
    </div>
  );
}
