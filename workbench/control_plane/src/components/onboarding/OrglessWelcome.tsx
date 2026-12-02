"use client";

/**
 * The "no organization" page of the design refresh (AROH-8, Metorite task
 * 4947, stage 8a). `AccessGate` renders it in place of the classic card, only
 * when `NEXT_PUBLIC_DESIGN_REFRESH=1`.
 *
 * The two paths are the classic card's (D51, WS-35), with far less text
 * (Ishaan, 2026-12-02). Setting up a new company is the primary act, because
 * a person who was invited never lands here (D50.3). The invited path stays
 * one step away.
 */
import Button from "@/components/ui/Button";
import { OrglessAccounts } from "@/components/AccountSwitcher";
import { OnboardingFrame } from "@/components/onboarding/OnboardingFrame";
import { productName } from "@/lib/brand";

export function OrglessWelcome({ email, onCheckAgain }: { email: string; onCheckAgain: () => void }) {
  return (
    <OnboardingFrame
      heading="Set up your company"
      lead={
        <>
          Signed in as <span className="font-medium text-foreground">{email}</span>
        </>
      }
    >
      <Button href="/signup" size="lg" className="w-full">
        Create an organization
      </Button>
      {/* The invited path, one step back, with the warning in its title. */}
      <Button
        variant="ghost"
        size="lg"
        className="mt-2 w-full"
        title={`If your company already uses ${productName()}, do not make a second organization. Ask your admin to invite ${email}.`}
        onClick={onCheckAgain}
      >
        I was invited. Check again
      </Button>
      <div className="mt-8">
        <OrglessAccounts />
      </div>
    </OnboardingFrame>
  );
}
