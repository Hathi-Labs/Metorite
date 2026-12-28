import { ICONS, type IconName } from "@/lib/icons";

/** One line icon in the colour of its text. It is decoration: the control or
 *  the word beside it carries the name. */
export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      style={{ flex: "none" }}
    >
      <path d={ICONS[name]} />
    </svg>
  );
}
