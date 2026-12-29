"use client";

// The one table. A list is one full-width table with its filters above it.
// It scrolls inside its own box, so a page never scrolls sideways.

import type { ReactNode } from "react";

import s from "./ui.module.css";

export type Column = {
  label: string;
  /** Numbers align right. */
  num?: boolean;
  /** Hide the words of the heading, such as over a column of icons. The label
   *  stays for a screen reader. */
  quiet?: boolean;
  /** What the column means, on hover. At most ten words. */
  tip?: string;
  /** A client table can sort. `null` means "not by this column now". */
  sort?: { dir: "asc" | "desc" | null; onSort: () => void };
};

export function Table({
  label,
  cols,
  children,
  foot,
  empty,
  flush,
}: {
  /** The accessible name of the table. */
  label: string;
  cols: Column[];
  children?: ReactNode;
  foot?: ReactNode;
  /** The words of a table with no row: what is absent. */
  empty?: string | null;
  /** Inside a `Card`: no border of its own. */
  flush?: boolean;
}) {
  return (
    <div className={flush ? `${s.table} ${s.flush}` : s.table}>
      <div className={s.scroll}>
        <table aria-label={label}>
          <thead>
            <tr>
              {cols.map((c) => (
                <th
                  key={c.label}
                  className={c.num ? s.num : undefined}
                  data-tip={c.tip}
                  aria-sort={
                    c.sort?.dir === "asc" ? "ascending" : c.sort?.dir === "desc" ? "descending" : undefined
                  }
                >
                  {c.sort ? (
                    <button type="button" className={s.sort} onClick={c.sort.onSort}>
                      {c.label}
                      <span aria-hidden="true">{c.sort.dir === "asc" ? "↑" : c.sort.dir === "desc" ? "↓" : ""}</span>
                    </button>
                  ) : c.quiet ? (
                    <span className={s.hidden}>{c.label}</span>
                  ) : (
                    c.label
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {empty ? (
              <tr>
                <td colSpan={cols.length} className={s.none}>
                  {empty}
                </td>
              </tr>
            ) : (
              children
            )}
          </tbody>
        </table>
      </div>
      {foot && <div className={s.foot}>{foot}</div>}
    </div>
  );
}

const CONTROL = "a,button,input,select,textarea,label,dialog";

/** One row. With `href` or `onOpen` a click anywhere on it opens the thing.
 *
 * ⚠️ The mouse gets the whole row and the keyboard gets the name: put a real
 * link or button in the first cell too (`Name`). */
export function Row({
  children,
  href,
  onOpen,
  child,
}: {
  children: ReactNode;
  href?: string;
  onOpen?: () => void;
  /** A row under a group row. */
  child?: boolean;
}) {
  const opens = Boolean(href || onOpen);
  return (
    <tr
      data-opens={opens || undefined}
      className={[opens && s.opens, child && s.child].filter(Boolean).join(" ") || undefined}
      onClick={
        opens
          ? (e) => {
              // A control inside the row acts for itself. So does a dialog that
              // a cell opened: its clicks bubble to here. The row can sit in a
              // drawer too, and that outer dialog does not count.
              const own = (e.target as Element).closest(CONTROL);
              if (own && e.currentTarget.contains(own)) return;
              if (window.getSelection()?.toString()) return;
              if (onOpen) onOpen();
              else if (href && (e.metaKey || e.ctrlKey)) window.open(href, "_blank", "noopener");
              else if (href) window.location.assign(href);
            }
          : undefined
      }
    >
      {children}
    </tr>
  );
}

export function Cell({
  children,
  num,
  mono,
  muted,
  tone,
  tip,
}: {
  children?: ReactNode;
  num?: boolean;
  mono?: boolean;
  muted?: boolean;
  tone?: "ok" | "warn" | "danger" | null;
  tip?: string;
}) {
  const cls = [num && s.num, mono && s.mono, muted && s["text-muted"], tone && s[`text-${tone}`]]
    .filter(Boolean)
    .join(" ");
  return (
    <td className={cls || undefined} data-tip={tip}>
      {children}
    </td>
  );
}

/** The name of the thing in a row, as a link or a button. */
export function Name({ children, href, onClick }: { children: ReactNode; href?: string; onClick?: () => void }) {
  if (href) {
    return (
      <a className={s.name} href={href}>
        {children}
      </a>
    );
  }
  if (onClick) {
    return (
      <button type="button" className={s.name} onClick={onClick}>
        {children}
      </button>
    );
  }
  return <span className={s.nameOnly}>{children}</span>;
}

/** A row that names the rows below it: a job, or a vendor with its state. */
export function GroupRow({ span, children, big, id }: { span: number; children: ReactNode; big?: boolean; id?: string }) {
  return (
    <tr className={big ? `${s.group} ${s.big}` : s.group} id={id}>
      <th colSpan={span} scope="colgroup">
        <div className={s.groupIn}>{children}</div>
      </th>
    </tr>
  );
}
