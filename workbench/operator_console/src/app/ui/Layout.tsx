// The blocks of a page. Each one is a server component, so a page can draw
// with no script.

import type { ReactNode } from "react";

import type { IconName } from "@/lib/icons";
import { Icon } from "./Icon";
import s from "./ui.module.css";

/** The heading of a RECORD page: the name, then its state and its acts. A list
 *  page has none, because the top bar already shows its title. */
export function PageHead({ title, children }: { title: ReactNode; children?: ReactNode }) {
  return (
    <div className={s.head}>
      <h1>{title}</h1>
      {children}
    </div>
  );
}

/** The filters above a table, with the main button at the end. */
export function Bar({ children }: { children: ReactNode }) {
  return <div className={s.bar}>{children}</div>;
}

export function Card({
  title,
  end,
  children,
  flush,
}: {
  title?: string;
  /** Small text or an icon at the end of the heading. */
  end?: ReactNode;
  children: ReactNode;
  /** For a `Table flush`: no padding. */
  flush?: boolean;
}) {
  return (
    <section className={s.card}>
      {title && (
        <header>
          <h2>{title}</h2>
          {end && <span className={s.end}>{end}</span>}
        </header>
      )}
      {flush ? children : <div className={s.cardIn}>{children}</div>}
    </section>
  );
}

/** Blocks under each other, 16 px apart. */
export function Stack({ children }: { children: ReactNode }) {
  return <div className={s.stack}>{children}</div>;
}

/** The main column, and a side column of 320 px. One column on a phone. */
export function Two({ children, side }: { children: ReactNode; side: ReactNode }) {
  return (
    <div className={s.two}>
      <div className={s.stack}>{children}</div>
      <div className={s.stack}>{side}</div>
    </div>
  );
}

/** The facts that stay above the tabs of a record: at most five. `need` is the
 *  one line that says what a person must do. */
export function Facts({ children, need }: { children: ReactNode; need?: ReactNode }) {
  return (
    <section className={s.facts}>
      <dl>{children}</dl>
      {need && <div className={s.need}>{need}</div>}
    </section>
  );
}

export function Fact({
  label,
  children,
  small,
  tone,
  tip,
}: {
  label: string;
  children: ReactNode;
  small?: ReactNode;
  tone?: "warn" | "danger" | null;
  tip?: string;
}) {
  return (
    <div>
      <dt data-tip={tip}>{label}</dt>
      <dd className={tone ? s[`text-${tone}`] : undefined}>
        {children} {small && <small>{small}</small>}
      </dd>
    </div>
  );
}

/** Large figures in one line, such as the four of Money. */
export function Figures({
  items,
}: {
  items: { label: string; value: ReactNode; tone?: "danger" | null; tip?: string }[];
}) {
  return (
    <dl className={s.figures}>
      {items.map((f) => (
        <div key={f.label}>
          <dt data-tip={f.tip}>{f.label}</dt>
          <dd className={f.tone ? s[`text-${f.tone}`] : undefined}>{f.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** A short list of a word and its value. */
export function Pairs({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className={s.pairs}>
      {items.map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** An act that happened: its icon and its words. */
export function Did({ icon, children }: { icon: IconName; children: ReactNode }) {
  return (
    <span className={s.did}>
      <Icon name={icon} />
      {children}
    </span>
  );
}

/** A message that a person must read: a refusal, or a read that failed. */
export function Notice({ tone = "warn", children }: { tone?: "info" | "warn" | "danger" | "ok"; children: ReactNode }) {
  return (
    <div className={`${s.notice} ${s[`notice-${tone}`]}`} role={tone === "danger" ? "alert" : "status"}>
      {children}
    </div>
  );
}
