"use client";

// "Changed by Priya, 3 days ago", beside the thing. One press opens the log on
// that thing. The page reads all its stamps in one go (`lib/stamps.ts`) and
// gives them to `Stamps`, so a table draws a hundred with no further read.

import { createContext, useContext, type ReactNode } from "react";

import { NO_RECORD, type StampData, type Target, agoWords, stampTip, targetHref, targetKey, whoWords } from "@/lib/stamp";
import s from "./stamp.module.css";

const Known = createContext<StampData | null>(null);

export function Stamps({ data, children }: { data: StampData; children: ReactNode }) {
  return <Known.Provider value={data}>{children}</Known.Provider>;
}

export function Stamp({
  kind,
  id,
  short,
  quiet,
}: Target & {
  /** Under a "Changed by" heading: no need to say it again. */
  short?: boolean;
  /** Draw nothing when there is no record, such as a vendor with no key. */
  quiet?: boolean;
}) {
  const data = useContext(Known);
  if (!data) return null;
  const last = data.last[targetKey({ kind, id })];
  if (data.failed) {
    return (
      <span className={s.stamp} data-tip="The log did not load">
        {short ? "Not known" : "Last change not known"}
      </span>
    );
  }
  if (!last) {
    if (quiet) return null;
    return (
      <span className={s.stamp} data-tip={short ? NO_RECORD : undefined}>
        {short ? "No record" : NO_RECORD}
      </span>
    );
  }
  const now = new Date(data.now);
  const words = `${whoWords(last)}, ${agoWords(last.created_at, now)}`;
  return (
    <a className={s.stamp} href={targetHref({ kind, id })} data-tip={stampTip(last, now)} aria-label={`Changed by ${words}`}>
      {short ? words : `Changed by ${words}`}
    </a>
  );
}
