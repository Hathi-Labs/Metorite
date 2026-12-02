"use client";

/**
 * The "no organization" page of the design refresh (AROH-8, Metorite task
 * 4947, stage 8a). `AccessGate` renders it in place of the classic card, only
 * when `NEXT_PUBLIC_DESIGN_REFRESH=1`.
 *
 * The facts and the two paths are the classic card's (D51, WS-35): lead with
 * the fact, then the two choices. Setting up a new company is the primary
 * act, because a person who was invited never lands here (D50.3). The
 * invited path stays one step away, with its warning not to make a second
 * organization.
 */
import Button from "@/components/ui/Button";
import { OrglessAccounts } from "@/components/AccountSwitcher";
import { OnboardingFrame } from "@/components/onboarding/OnboardingFrame";
import { productName } from "@/lib/brand";

export function OrglessWelcome({ email, onCheckAgain }: { email: string; onCheckAgain: () => void }) {
  const name = productName();
  return (
    <OnboardingFrame
      heading="No organization yet"
      lead={
        <>
          You are signed in as <span className="font-semibold text-foreground">{email}</span>. This address
          is not a member of an organization on {name}.
        </>
      }
    >
      <div className="rf-card p-6 sm:p-8">
        <h2 className="text-lg font-semibold tracking-[-0.01em]">Set up {name} for my company</h2>
        <p className="rf-note mt-1.5">You create a new organization, and you are its owner.</p>
        <Button href="/signup" size="lg" className="mt-5 w-full">
          Create an organization
        </Button>

        <div className="rf-rule mt-7 pt-6">
          <h2 className="text-base font-semibold">My company already uses {name}</h2>
          <p className="rf-note mt-1.5">
            Do not make a second organization. Ask your admin to invite{" "}
            <span className="font-medium text-foreground">{email}</span>. Then sign-in works at once.
          </p>
          <Button variant="secondary" size="lg" className="mt-4 w-full" onClick={onCheckAgain}>
            I was invited. Check again
          </Button>
        </div>
      </div>
      <div className="mt-4">
        <OrglessAccounts />
      </div>
    </OnboardingFrame>
  );
}
