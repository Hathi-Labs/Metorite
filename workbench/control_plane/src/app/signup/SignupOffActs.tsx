"use client";

/**
 * The two acts of the signup-off page (review of task 6341): "Back to start"
 * and "Sign out". Before, the page had no act, so a person who reached it
 * from the chooser had no way out but the browser.
 *
 * - "Back to start" goes to `/`. A signed-in person with no company sees the
 *   chooser there, with "Join my company".
 * - "Sign out" is the sign-out of the chooser (`signOutAll` of
 *   `lib/accountSwitch.ts`). There is no second sign-out path.
 *
 * The acts are the shared controls. In the onboarding frame, "Back to start"
 * is the one main act (`OnboardingAct`). On the classic card it is the shared
 * `Button`. Fence: `signupOff.aroh.test.tsx`.
 */
import { useState } from "react";

import { OnboardingAct } from "@/components/onboarding/OnboardingAct";
import Button from "@/components/ui/Button";
import { signOutAll } from "@/lib/accountSwitch";

export function SignupOffActs({ frame }: { frame: boolean }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const signOut = async () => {
    setBusy(true);
    setFailed(false);
    try {
      await signOutAll();
    } catch {
      setFailed(true);
      setBusy(false);
    }
  };

  const signOutAct = (
    <Button variant="text" loading={busy} disabled={busy} onClick={() => void signOut()}>
      Sign out
    </Button>
  );

  return (
    <div data-signup-off-acts="" className="flex flex-col items-center gap-3">
      {frame ? (
        <OnboardingAct href="/" disabled={busy}>
          Back to start
        </OnboardingAct>
      ) : (
        <Button variant="secondary" href="/" disabled={busy} className="w-full">
          Back to start
        </Button>
      )}
      {signOutAct}
      {failed && (
        <p role="alert" className="text-center text-xs text-destructive">
          Could not sign out. Check your connection, then try again.
        </p>
      )}
    </div>
  );
}
