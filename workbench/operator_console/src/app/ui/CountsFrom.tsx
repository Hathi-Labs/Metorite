// "Counts from 29 Dec. Show older" beside the period of a money page.

import { countsFromLine } from "@/lib/countsFrom";
import type { UsageRange } from "@/lib/range";
import s from "./ui.module.css";

export function CountsFrom({
  orgs,
  path,
  range,
  now,
  keep,
}: {
  orgs: { counts_from?: string | null }[];
  path: string;
  range: UsageRange;
  now: Date;
  keep?: Record<string, string>;
}) {
  const line = countsFromLine(orgs, path, range, now, keep);
  if (!line) return null;
  return (
    <span className={s["text-muted"]}>
      {line.text}. <a className={s.name} href={line.href}>{line.link}</a>
    </span>
  );
}
