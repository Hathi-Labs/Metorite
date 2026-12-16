"use client";

/**
 * The "Continue with Google" and "Continue with Microsoft" buttons of
 * onboarding (task 6341). Sign-in and the sign-in step of `/signup` draw
 * them, from this one piece.
 *
 * The providers carry EQUAL weight (Ishaan, 2026-12-15): each one is a second
 * act, of the same height, width and radius, with the provider's own logo at
 * the left and the label in the centre. Neither one gets the seed of the main
 * act. The main act of a view is its own form act ("Email me a sign-in code",
 * "Create my company"), so a view has at most one.
 *
 * The logo follows the provider rules of Google and Microsoft: the full-colour
 * mark, at its own size, beside a label that names the provider
 * (`components/ProviderLogo.tsx`).
 */
import type { ConfiguredProvider } from "@/authPosture";
import { ProviderLogo } from "@/components/ProviderLogo";
import { OnboardingAct } from "@/components/onboarding/OnboardingAct";

import styles from "./onboarding.module.css";

export function ProviderButtons({
  providers,
  pending,
  onPick,
}: {
  /** The one-click providers. An email provider is not one of them. */
  providers: ConfiguredProvider[];
  /** The id of the provider that is on its way, or null. */
  pending: string | null;
  onPick: (id: ConfiguredProvider["id"]) => void;
}) {
  if (providers.length === 0) return null;
  return (
    <div data-provider-buttons="" className="flex flex-col gap-3">
      {providers.map((p) => (
        <OnboardingAct
          key={p.id}
          rank="second"
          variant="secondary"
          className={`w-full ${styles.provider}`}
          loading={pending === p.id}
          disabled={pending !== null}
          onClick={() => onPick(p.id)}
        >
          {pending !== p.id && (
            <span className={styles.providerLogo}>
              <ProviderLogo id={p.id} />
            </span>
          )}
          {p.label}
        </OnboardingAct>
      ))}
    </div>
  );
}

/** A hairline, "or", a hairline: between the providers and the email path. */
export function OrDivider() {
  return (
    <div data-or-divider="" className={styles.divider}>
      <span>or</span>
    </div>
  );
}
