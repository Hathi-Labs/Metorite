/**
 * The mark of this build's product (AROH-3, Metorite task 4240).
 *
 * With the default brand it IS `MetoriteMark`, with the same props, so a
 * Metorite screen does not change by one pixel. With `BRAND=aroh` it draws a
 * plain placeholder until Ishaan gives the real Aroh asset. Then the asset's
 * master goes in `brand/`, and this file draws it the way `MetoriteMark`
 * draws the comet.
 *
 * The placeholder fills with `currentColor`: it takes the text colour of its
 * row and adds no colour of its own, so the design system stays one seam.
 *
 * The logo slot (AROH-3d, task 4568). This file is the one slot for the mark.
 * Every surface that shows our mark draws `ProductMark`, and no other file
 * imports `MetoriteMark`. The Aroh masters go in `brand/` as
 * `aroh-logo.svg` (for light surfaces) and `aroh-logo-dark.svg` (for dark
 * surfaces), as `brand/README.md` says. Then an `ArohMark` replaces
 * `ArohPlaceholderMark` below, and swaps its fill with the colour mode, as
 * `MetoriteMark` does. The mark keeps its own colours under every accent
 * (DESIGN_SYSTEM.md §1, exception 4).
 *
 * ⚠️ Do not paste the comet path here. `MetoriteMark` is its one holder
 * (`metoriteMark.test.ts`). Fence: `src/lib/brand.test.ts`.
 */
import { MetoriteMark } from "@/components/MetoriteMark";
import { brand } from "@/lib/brand";

type Props = {
  /** The box, in CSS px, as `<Icon size>` takes it. */
  size?: number;
  /** Pin one colour mode, for a preview of it. Absent, the page's mode picks. */
  mode?: "light" | "dark";
  /** The spoken name. Absent, the mark is hidden from assistive technology. */
  label?: string;
  className?: string;
};

/** The Aroh placeholder: a plain "A" chevron, one solid fill of the text colour. */
function ArohPlaceholderMark({ size = 16, label, className = "" }: Props) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      focusable="false"
      data-aroh-mark=""
      className={`shrink-0 ${className}`}
    >
      <path fill="currentColor" d="M12 2.5 22 21.5h-4.6L12 11.2 6.6 21.5H2Z" />
    </svg>
  );
}

export function ProductMark(props: Props) {
  return brand().key === "aroh" ? <ArohPlaceholderMark {...props} /> : <MetoriteMark {...props} />;
}
