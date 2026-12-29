// The period of a money page. The URL is the state (`lib/range.ts`): a preset
// is a link, and a custom period is a form that submits to the same page.

import { PRESETS, presetHref, type RangeKey, type UsageRange } from "@/lib/range";
import { Icon } from "./Icon";
import s from "./ui.module.css";

const SHORT: Record<string, string> = { "7d": "7d", "30d": "30d", "90d": "90d" };
const [LAST, REST] = [PRESETS.filter((p) => p.key in SHORT), PRESETS.filter((p) => !(p.key in SHORT))];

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
  // The control names the choice that is not one of its three parts.
  const other = range.key === "custom" ? range.label : REST.find((p) => p.key === range.key)?.label;
  const link = (p: (typeof PRESETS)[number]) => (
    <a
      key={p.key}
      href={presetHref(path, p.key, keep)}
      aria-label={p.label}
      aria-current={range.key === p.key ? "page" : undefined}
    >
      {SHORT[p.key] ?? p.label}
    </a>
  );
  return (
    <div className={s.range}>
      <div className={s.seg}>
        <nav aria-label="Period">{LAST.map(link)}</nav>
        <details>
          <summary data-on={other ? "" : undefined}>
            <span>{other ?? "More"}</span>
            <Icon name="more" />
          </summary>
          <div className={s.menu}>
            {REST.map(link)}
            <form method="get" action={path}>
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
          </div>
        </details>
      </div>
      {range.error && <span className={s["text-warn"]}>{range.error}</span>}
    </div>
  );
}
