"use client";

/**
 * A full-width act of an onboarding view: "Continue with Google", "Verify
 * code", "Create an organization".
 *
 * With the default brand it IS the shared `Button` at size `lg`, with the
 * props the caller gave, so a Metorite screen does not change. `className`
 * must keep `w-full`: the pill rules match a full-width button.
 *
 * With BRAND=aroh (AROH-10f, task 6050, `aroh_look.md` §8.3) the rank picks
 * the look of aroh.si. The `main` act is the forest pill with the round seed
 * that holds the arrow. A `second` act is the ghost pill. A view has one main
 * act. The control stays the shared `Button`. The Aroh onboarding block of
 * `globals.css` draws the pill from its `data-variant`.
 */
import Icon from "@/components/Icon";
import Button, { type ButtonProps } from "@/components/ui/Button";
import { arohOnboarding } from "@/lib/designRefresh";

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
  if (!arohOnboarding()) {
    return (
      <Button {...rest} variant={variant} size="lg" className={className}>
        {children}
      </Button>
    );
  }
  return (
    <Button {...rest} variant={rank === "main" ? "primary" : "secondary"} size="lg" className={className}>
      <span className="ao-act-label">{children}</span>
      {rank === "main" && (
        <span className="ao-seed" aria-hidden="true">
          <Icon name="ArrowRight" size={16} />
        </span>
      )}
    </Button>
  );
}
