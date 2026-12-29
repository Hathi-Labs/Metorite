import type { ReactNode } from "react";

import { entry, type NavEntry } from "@/lib/nav";
import type { FaultMark } from "@/lib/providerHealth";
import s from "./ui.module.css";

export type Tab = { href: string; label: string; fault?: FaultMark | null };

/** Tabs are LINKS. Each one has its own address, so a bookmark, a refresh and
 *  the Back button all work, and the page stays on the server. */
export function Tabs({
  label,
  tabs,
  current,
  end,
}: {
  label: string;
  tabs: Tab[];
  current: string;
  /** Small text or an icon at the end of the row, such as the credit price. */
  end?: ReactNode;
}) {
  return (
    <div className={s.tabs}>
      <nav aria-label={label}>
        {tabs.map((t) => (
          <a key={t.href} href={t.href} aria-current={t.href === current ? "page" : undefined}>
            {t.label}
            {t.fault && <Fault mark={t.fault} />}
          </a>
        ))}
      </nav>
      {end && <div className={s.tabsEnd}>{end}</div>}
    </div>
  );
}

/** The tabs of one menu entry, from `lib/nav.ts`. */
export function SectionTabs({
  section,
  current,
  faults = {},
  end,
}: {
  section: NavEntry["key"];
  current: string;
  faults?: Record<string, FaultMark | null>;
  end?: ReactNode;
}) {
  const e = entry(section);
  return (
    <Tabs
      label={e.label}
      current={current}
      end={end}
      tabs={e.tabs.map((t) => ({ href: t.href, label: t.label, fault: faults[t.href] }))}
    />
  );
}

/** A count that says "a person must act". */
export function Fault({ mark }: { mark: FaultMark }) {
  return (
    <b
      className={mark.tone === "danger" ? s.faultDanger : s.faultWarn}
      data-tip={mark.tip}
      aria-label={mark.tip}
      role="img"
    >
      {mark.count}
    </b>
  );
}
