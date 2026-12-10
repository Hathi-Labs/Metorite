"use client";

/**
 * The "no organization" page of the design refresh (AROH-8, Metorite task
 * 4947, stage 8a). `AccessGate` renders it in place of the classic card, when
 * `NEXT_PUBLIC_DESIGN_REFRESH=1` or in an Aroh build (`onboardingFrameOn`).
 *
 * The two paths are the classic card's (D51, WS-35), with far less text
 * (Ishaan, 2026-12-02). Setting up a new company is the primary act, because
 * a person who was invited never lands here (D50.3). The invited path stays
 * one step away.
 */
import { OrglessAccounts } from "@/components/AccountSwitcher";
import { OnboardingAct } from "@/components/onboarding/OnboardingAct";
import { OnboardingFrame } from "@/components/onboarding/OnboardingFrame";
import { productName } from "@/lib/brand";

export function OrglessWelcome({ email, onCheckAgain }: { email: string; onCheckAgain: () => void }) {
  return (
    <OnboardingFrame
      scene="welcome"
      heading="Set up your company"
      lead={
        <>
          Signed in as <span className="font-medium text-foreground">{email}</span>
        </>
      }
    >
      <OnboardingAct href="/signup">Create an organization</OnboardingAct>
      {/* The invited path, one step back, with the warning in its title. */}
      <OnboardingAct
        rank="second"
        variant="ghost"
        className="mt-2 w-full"
        title={`If your company already uses ${productName()}, do not make a second organization. Ask your admin to invite ${email}.`}
        onClick={onCheckAgain}
      >
        I was invited. Check again
      </OnboardingAct>
      <div className="mt-8">
        <OrglessAccounts />
      </div>
    </OnboardingFrame>
  );
}
