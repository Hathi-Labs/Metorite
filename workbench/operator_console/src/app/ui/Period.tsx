// The period of a money page. The URL is the state (`lib/range.ts`): a preset
// is a link, and a custom period is a form that submits to the same page.

import { PRESETS, presetHref, type RangeKey, type UsageRange } from "@/lib/range";
import s from "./ui.module.css";

const SHORT: Record<Exclude<RangeKey, "custom">, string> = {
  "7d": "7d",
  "30d": "30d",
  "90d": "90d",
  month: "Month",
  "last-month": "Last month",
};

export function Period({
  path,
  range,
  keep: more = {},
}: {
  path: string;
  range: UsageRange;
  /** Other parameters of the URL to keep, such as the tab. */
  keep?: Record<string, string>;
}) {
  const keep = range.older ? { ...more, older: "1" } : more;
  return (
    <div className={s.range}>
      <nav aria-label="Period">
        {PRESETS.map((p) => (
          <a
            key={p.key}
            className={s.chip}
            href={presetHref(path, p.key, keep)}
            aria-label={p.label}
            aria-current={range.key === p.key ? "page" : undefined}
          >
            {SHORT[p.key]}
          </a>
        ))}
      </nav>
      <details>
        <summary className={s.chip} data-on={range.key === "custom" ? "" : undefined}>
          {range.key === "custom" ? range.label : "Custom"}
        </summary>
        <form method="get" action={path} className={s.rangeForm}>
          {Object.entries(keep).map(([k, v]) => (
            <input key={k} type="hidden" name={k} value={v} />
          ))}
          <input type="hidden" name="range" value="custom" />
          <label className={s.field}>
            <span>From</span>
            <input type="date" name="from" defaultValue={range.from ?? ""} required />
          </label>
          <label className={s.field}>
            <span>To</span>
            <input type="date" name="to" defaultValue={range.to ?? ""} />
          </label>
          <button type="submit" className={`${s.btn} ${s.main}`}>
            Show
          </button>
        </form>
      </details>
      {range.error && <span className={s["text-warn"]}>{range.error}</span>}
    </div>
  );
}
