/**
 * The Aroh mark: rising bars in a circle (AROH-9, Metorite task 5940).
 *
 * The source is the 2026-12 brand guide (Dewin, Figma 2026-12-09), page 4,
 * cut by Dewin-Solutions/aroh-web `tools/mark/extract_mark.py`. One path,
 * viewBox 264 x 260. The masters in this repo are `brand/aroh-logo.svg` (the
 * Forest, Growth and Sky gradient, for light surfaces) and
 * `brand/aroh-logo-dark.svg` (white, for dark surfaces). They share this path
 * and differ only in the fill.
 *
 * ⚠️ **This file is the ONE in-app component that draws the mark.** Draw it
 * through `ProductMark`, never by import of this file elsewhere. Do not paste
 * the path into a second file.
 *
 * The fills are literals on purpose, as in `MetoriteMark`. A brand mark keeps
 * its colours under every accent. Light mode takes the gradient. Dark mode
 * takes white, because the dark end of the gradient is Forest and it would
 * vanish on a dark canvas. The argument is in
 * `src/lib/theme/conformance.test.ts` (`COLOR_EXCEPTIONS`).
 *
 * In `auto` mode the page root carries `.light` in light mode and nothing in
 * dark mode, so the white path is the base and `.light` swaps it for the
 * gradient path. Each mark takes its own gradient id (`useId`), so two marks
 * on one page never share a `<defs>` that one of them hides.
 *
 * Fence: `src/components/arohMark.test.ts`.
 */
import { useId } from "react";

/** `brand/aroh-logo.svg`'s path, verbatim. Both masters share it. */
export const MARK_PATH =
  "M 806.707031 478.390625 C 810.195312 481.871094 812.113281 486.503906 812.113281 491.429688 L 812.113281 667.921875 L 811.074219 668.089844 C 804.195312 669.191406 797.15625 669.75 790.140625 669.75 C 783.128906 669.75 776.085938 669.191406 769.199219 668.089844 L 768.160156 667.921875 L 768.160156 491.429688 C 768.160156 486.503906 770.085938 481.871094 773.566406 478.390625 L 790.136719 461.816406 Z M 761.570312 478.125 C 761.570312 488.28125 757.613281 497.828125 750.4375 505.011719 L 741.058594 514.386719 C 738.039062 517.40625 736.378906 521.414062 736.378906 525.675781 L 736.378906 658.285156 L 734.625 657.46875 C 733.933594 657.15625 733.253906 656.824219 732.578125 656.496094 C 723.515625 652.066406 714.960938 646.582031 707.144531 640.199219 L 706.6875 639.828125 L 706.6875 561.011719 C 706.6875 550.855469 710.644531 541.304688 717.828125 534.128906 L 727.203125 524.75 C 730.21875 521.730469 731.878906 517.71875 731.878906 513.457031 L 731.878906 420.742188 L 732.570312 420.402344 C 733.246094 420.070312 733.933594 419.742188 734.625 419.421875 C 742.757812 415.621094 751.3125 412.65625 760.054688 410.605469 L 761.570312 410.25 Z M 820.214844 410.605469 C 828.957031 412.65625 837.519531 415.621094 845.648438 419.421875 C 846.335938 419.746094 847.023438 420.070312 847.703125 420.402344 L 848.390625 420.742188 L 848.390625 513.457031 C 848.390625 517.71875 850.054688 521.730469 853.066406 524.75 L 862.449219 534.128906 C 869.628906 541.304688 873.582031 550.855469 873.582031 561.011719 L 873.582031 639.828125 L 873.125 640.199219 C 865.308594 646.582031 856.753906 652.066406 847.699219 656.492188 C 847.019531 656.824219 846.335938 657.15625 845.644531 657.46875 L 843.890625 658.285156 L 843.890625 525.675781 C 843.890625 521.414062 842.230469 517.40625 839.210938 514.386719 L 829.835938 505.011719 C 822.65625 497.828125 818.699219 488.28125 818.699219 478.125 L 818.699219 410.25 Z M 700.082031 547.71875 C 700.082031 552.648438 698.164062 557.285156 694.679688 560.765625 C 688.433594 567.011719 682.039062 572.863281 675.667969 578.160156 C 673.1875 580.21875 671.203125 582.71875 669.769531 585.589844 L 668.515625 588.097656 L 667.511719 585.480469 C 661.753906 570.480469 658.832031 554.65625 658.832031 538.445312 C 658.835938 503.007812 672.738281 469.789062 697.984375 444.921875 L 700.082031 442.851562 Z M 882.296875 444.921875 C 907.535156 469.789062 921.441406 503.007812 921.441406 538.445312 C 921.441406 554.65625 918.519531 570.484375 912.761719 585.480469 L 911.757812 588.097656 L 910.503906 585.589844 C 909.070312 582.71875 907.085938 580.21875 904.609375 578.160156 C 898.234375 572.859375 891.839844 567.011719 885.59375 560.765625 C 882.113281 557.285156 880.191406 552.648438 880.191406 547.71875 L 880.191406 442.851562 Z M 882.296875 444.921875";

/** The square box around the 264 x 260 mark: 2 units of pad above and below. */
export const AROH_MARK_VIEWBOX = "658 408 264 264";

/**
 * `brand/aroh-logo.svg`'s gradient stops, verbatim: Forest to Growth to Sky.
 * The vector runs along `GRADIENT_VECTOR`.
 */
export const AROH_GRADIENT_STOPS = [
  [0.000, "#326228"],
  [0.121, "#3f7e38"],
  [0.242, "#4c9b48"],
  [0.363, "#59b857"],
  [0.484, "#63c96d"],
  [0.609, "#6aca8b"],
  [0.730, "#70cba9"],
  [0.852, "#76ccc7"],
  [1.000, "#7ccce4"],
] as const;

const GRADIENT_VECTOR = {
  x1: "0.107313",
  x2: "1.026716",
  transform: "matrix(18.367384, 298.683441, 298.683441, -18.367384, 358.179474, 396.564636)",
} as const;

const WHITE = "#ffffff";

/**
 * Which path shows, per colour mode.
 *
 * ⚠️ Literal class strings, never built from parts: Tailwind finds a class
 * only when the source spells it whole.
 */
const SHOW = {
  white: { auto: "[.light_&]:hidden", dark: "", light: "hidden" },
  gradient: { auto: "hidden [.light_&]:inline", dark: "hidden", light: "" },
} as const;

/** The mark alone. Decorative unless `label` names it. */
export function ArohMark({
  size = 16,
  mode,
  label,
  className = "",
}: {
  /** The box, in CSS px, as `<Icon size>` takes it. */
  size?: number;
  /** Pin one colour mode, for a preview of it. Absent, the page's mode picks. */
  mode?: "light" | "dark";
  /** The spoken name. Absent, the mark is hidden from assistive technology. */
  label?: string;
  className?: string;
}) {
  const id = `aroh-g-${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const m = mode ?? "auto";
  return (
    <svg
      viewBox={AROH_MARK_VIEWBOX}
      width={size}
      height={size}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      focusable="false"
      data-aroh-mark=""
      className={`shrink-0 ${className}`}
    >
      {m !== "dark" && (
        <defs>
          <linearGradient
            id={id}
            gradientUnits="userSpaceOnUse"
            x1={GRADIENT_VECTOR.x1}
            y1="0"
            x2={GRADIENT_VECTOR.x2}
            y2="0"
            gradientTransform={GRADIENT_VECTOR.transform}
          >
            {AROH_GRADIENT_STOPS.map(([offset, color]) => (
              <stop key={offset} offset={offset} stopColor={color} />
            ))}
          </linearGradient>
        </defs>
      )}
      {m !== "light" && <path className={SHOW.white[m]} fill={WHITE} d={MARK_PATH} />}
      {m !== "dark" && <path className={SHOW.gradient[m]} fill={`url(#${id})`} d={MARK_PATH} />}
    </svg>
  );
}
