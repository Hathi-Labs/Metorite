/**
 * The mark of this build's product (AROH-3, Metorite task 4240).
 *
 * With the default brand it IS `MetoriteMark`, with the same props, so a
 * Metorite screen does not change by one pixel. With `BRAND=aroh` it IS
 * `ArohMark`, the rising bars in a circle (AROH-9, task 5940), with the same props.
 *
 * The logo slot (AROH-3d, task 4568). This file is the one slot for the mark.
 * Every surface that shows our mark draws `ProductMark`, and no other file
 * imports `MetoriteMark` or `ArohMark`. The masters are in `brand/`, as
 * `brand/README.md` says. Each mark swaps its fill with the colour mode and
 * keeps its own colours under every accent (DESIGN_SYSTEM.md §1, exception 4).
 *
 * ⚠️ Do not paste a mark path here. `MetoriteMark` and `ArohMark` each hold
 * their one copy (`metoriteMark.test.ts`, `arohMark.test.ts`). Fence:
 * `src/lib/brand.test.ts`.
 */
import { ArohMark } from "@/components/ArohMark";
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

export function ProductMark(props: Props) {
  return brand().key === "aroh" ? <ArohMark {...props} /> : <MetoriteMark {...props} />;
}
