"use client";

/**
 * A full-width act of an onboarding view: "Continue with Google", "Verify
 * code", "Create an organization".
 *
 * With the default brand it IS the shared `Button` at size `lg`, with the
 * props the caller gave, so a Metorite screen does not change.
 *
 * With BRAND=aroh, inside the onboarding frame (AROH-10f, task 6050,
 * `aroh_look.md` §8.3), the rank picks
 * the look of aroh.si. The `main` act is the forest pill with the round seed
 * that holds the arrow. A `second` act is the ghost pill. A view has one main
 * act. The control stays the shared `Button`, with the class `ao-act`. The
 * Aroh onboarding block of `globals.css` draws the pill from that class and
 * from the `data-variant` of the button.
 */
import Icon from "@/components/Icon";
import Button, { type ButtonProps } from "@/components/ui/Button";
import { arohLook } from "@/lib/brand";
import { onboardingFrameOn } from "@/lib/designRefresh";

export function OnboardingAct({
  rank = "main",
  variant,
  className = "w-full",
  children,
  ...rest
}: Omit<ButtonProps, "size"> & {
  /** `main`: the one main act of the view. `second`: each other act. */
  rank?: "main" | "second";
}) {
  // The pill lives in the onboarding frame. The classic card (the refresh
  // flag off) draws the shared Button in both brands (AROH-11d, task 6222).
  if (!arohLook() || !onboardingFrameOn()) {
    return (
      <Button {...rest} variant={variant} size="lg" className={className}>
        {children}
      </Button>
    );
  }
  if (rank === "second") {
    return (
      <Button {...rest} variant="secondary" size="lg" className={`${className} ao-act`}>
        <span className="ao-act-label">{children}</span>
      </Button>
    );
  }
  // The main act shows its loading state in the seed: the spinner takes the
  // place of the arrow, and the label does not move. `Button` puts its own
  // spinner before the label, so `loading` does not go to it. The button is
  // disabled while it loads, as `Button` does it. The seed is the one glyph
  // of the main act, so the caller's `icon` does not go to it either: it
  // stayed beside the spinner while the act loaded (task 6142).
  const { loading = false, disabled, ...other } = rest;
  return (
    <Button
      {...other}
      icon={undefined}
      variant="primary"
      size="lg"
      className={`${className} ao-act`}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
    >
      <span className="ao-act-label">{children}</span>
      <span className="ao-seed" aria-hidden="true">
        {loading ? <Icon name="Loader2" size={16} className="animate-spin" /> : <Icon name="ArrowRight" size={16} />}
      </span>
    </Button>
  );
}
