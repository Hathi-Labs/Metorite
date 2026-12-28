import { axisTop, barHeight, labelStep } from "@/lib/chart";
import s from "./ui.module.css";

export type Bar = {
  key: string;
  /** Under the bar: "28 Dec". */
  label: string;
  value: number;
  /** On hover: "28 Dec: 412 credits". The tooltip draws the value first. */
  tip: string;
  /** A day that a person must look at. */
  odd?: boolean;
};

/** One value for each day. HTML and not SVG, so its text keeps its size at
 *  each width. The last bar is today, and it draws at full strength. */
export function BarChart({ name, bars, format }: { name: string; bars: Bar[]; format: (n: number) => string }) {
  const top = axisTop(Math.max(0, ...bars.map((b) => b.value)));
  if (top === 0) return <p className={s["text-muted"]}>None</p>;
  const step = labelStep(bars.length);
  const high = bars.reduce((a, b) => (b.value > a.value ? b : a));
  return (
    <div className={s.chart} role="img" aria-label={`${name}, ${bars.length} days. Highest ${high.tip}`}>
      <div className={s.axis} aria-hidden="true">
        <span>{format(top)}</span>
        <span>{format(top / 2)}</span>
        <span>{format(0)}</span>
      </div>
      <div className={s.bars} aria-hidden="true">
        {bars.map((b, i) => (
          <div key={b.key} className={s.slot} data-tip={b.tip} data-tip-of={b.label}>
            <i className={b.odd ? s.odd : undefined} style={{ height: `${barHeight(b.value, top)}%` }} />
            {i % step === 0 && <span>{b.label}</span>}
          </div>
        ))}
      </div>
    </div>
  );
}
