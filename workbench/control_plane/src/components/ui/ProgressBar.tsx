/**
 * ProgressBar — a determinate bar for a job the member is waiting on.
 *
 * Tokens only (DESIGN_SYSTEM.md §1): a `bg-muted` track and a `bg-primary`
 * fill, so it follows colour mode and accent like every other surface. It
 * carries `role="progressbar"` and the three `aria-value*` numbers, so a
 * screen reader hears the same number the eye sees.
 *
 * First caller: the Projects file import (WS-41 I-4).
 */

interface Props {
  /** 0 to 100. Clamped. `null`: not reported. The bar has no fill, no `aria-valuenow`, and the caption says "Not reported". */
  percent: number | null;
  /** What is progressing, for assistive technology. */
  label: string;
  /** The words beside the number, for example "1,200 of 2,423 tasks". */
  detail?: string;
  /**
   * The fill. Not given: the primary fill, as always. `neutral`, `warning` and
   * `critical` are the machine tones (MCAP-3), and take no new colour.
   */
  tone?: "neutral" | "warning" | "critical";
  /** `sm` is a thin bar. Not given: the default height. */
  size?: "sm";
  /**
   * `false` draws the bar only, with no caption. The caller puts the words and
   * the number on its own line. `aria-label` and `aria-valuenow` stay.
   * Not given: the caption, as always.
   */
  caption?: boolean;
  /**
   * The words in place of the number, for a share that the 0 to 100 bar cannot
   * show, for example "130%" past a target (task 4149). Screen readers hear it
   * too. Not given: the clamped number.
   */
  valueText?: string;
}

const FILL = {
  neutral: "bg-muted-foreground",
  warning: "bg-warning",
  critical: "bg-destructive",
} as const;

export default function ProgressBar({
  percent,
  label,
  detail,
  tone,
  size,
  caption = true,
  valueText,
}: Props) {
  const value =
    percent === null ? null : Math.max(0, Math.min(100, Math.round(percent)));
  const bar = (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={value ?? undefined}
      aria-valuetext={valueText}
      className={`${size === "sm" ? "h-1" : "h-2"} w-full overflow-hidden rounded-full bg-muted`}
    >
      <div
        className={`h-full rounded-full ${tone ? FILL[tone] : "bg-primary"} transition-[width]`}
        style={{ width: `${value ?? 0}%` }}
      />
    </div>
  );
  if (!caption) return bar;
  return (
    <div className="flex flex-col gap-1">
      {bar}
      <div className="flex justify-between gap-2 text-[11px] text-muted-foreground">
        <span className="min-w-0 [overflow-wrap:anywhere]">{detail}</span>
        <span>{valueText ?? (value === null ? "Not reported" : `${value}%`)}</span>
      </div>
    </div>
  );
}
