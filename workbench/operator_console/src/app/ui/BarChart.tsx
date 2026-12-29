import { axisTop, barHeight, labelStep } from "@/lib/chart";
import s from "./ui.module.css";

export type Bar = {
  /** The day, such as "2026-12-28". */
  key: string;
  /** Under the bar: "28 Dec". */
  label: string;
  /** 🔴 Null is a day that nobody measured. It draws as a gap, and never as 0. */
  value: number | null;
  /** On hover: "28 Dec: 412 credits". A gap writes its own words. The tooltip draws the value first. */
  tip: string;
  /** A day that a person must look at. */
  odd?: boolean;
};

const LOST = "Not measured";

/** The days in a row that nobody measured, for each such day: "23 Dec to 24 Dec". */
function gapsOf(bars: Bar[]): (string | null)[] {
  const out: (string | null)[] = bars.map(() => null);
  for (let i = 0; i < bars.length; i++) {
    if (bars[i].value !== null) continue;
    let end = i;
    while (end + 1 < bars.length && bars[end + 1].value === null) end++;
    out.fill(end === i ? bars[i].label : `${bars[i].label} to ${bars[end].label}`, i, end + 1);
    i = end;
  }
  return out;
}

/** One value for each day. HTML and not SVG, so its text keeps its size at
 *  each width. The bar of *today* is not complete, and it alone draws at full
 *  strength. A period that ended before today has none. */
export function BarChart({ name, bars, today, format }: { name: string; bars: Bar[]; today: string; format: (n: number) => string }) {
  const gaps = gapsOf(bars);
  const lost = [...new Set(gaps.filter((g) => g !== null))].join(", ");
  const most = axisTop(Math.max(0, ...bars.map((b) => b.value ?? 0)));
  if (most === 0 && !lost) return <p className={s["text-muted"]}>None</p>;
  // Only zeros and gaps: the gaps must still show, so the axis goes to 1.
  const top = most || 1;
  const step = labelStep(bars.length);
  const high = bars.reduce((a, b) => ((b.value ?? 0) > (a.value ?? 0) ? b : a));
  const words = `${name}, ${bars.length} days. ${most ? `Highest ${high.tip}` : "None"}${lost ? `. ${LOST}: ${lost}` : ""}`;
  return (
    <div className={s.chart} role="img" aria-label={words}>
      <div className={s.axis} aria-hidden="true">
        <span>{format(top)}</span>
        <span>{format(top / 2)}</span>
        <span>{format(0)}</span>
      </div>
      <div className={s.bars} aria-hidden="true">
        {bars.map((b, i) => (
          <div
            key={b.key}
            className={gaps[i] === null ? s.slot : `${s.slot} ${s.gap}`}
            data-tip={gaps[i] === null ? b.tip : `${gaps[i]}: ${LOST}`}
            data-tip-of={gaps[i] ?? b.label}
          >
            {b.value !== null && <i className={b.odd ? s.odd : b.key === today ? s.now : undefined} style={{ height: `${barHeight(b.value, top)}%` }} />}
            {i % step === 0 && <span>{b.label}</span>}
          </div>
        ))}
      </div>
    </div>
  );
}
