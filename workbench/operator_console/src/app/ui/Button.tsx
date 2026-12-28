"use client";

// The two controls of the console: an icon for an act on a thing, and a button
// with a word for the main act of a page or a dialog.

import type { MouseEventHandler, ReactNode } from "react";

import type { IconName } from "@/lib/icons";
import { Icon } from "./Icon";
import s from "./ui.module.css";

/** An act on the thing beside it. `label` is the tooltip AND the accessible
 *  name, so say the act and, in a table, the thing: "Release seat, asha@…".
 *
 * `refused` keeps the control on screen, dims it, and says why on hover and
 * on focus. Use it when the act exists but cannot run now. */
export function IconButton({
  icon,
  label,
  onClick,
  href,
  danger,
  framed,
  refused,
  busy,
}: {
  icon: IconName;
  label: string;
  onClick?: MouseEventHandler<HTMLButtonElement>;
  href?: string;
  danger?: boolean;
  framed?: boolean;
  refused?: string | null;
  busy?: boolean;
}) {
  const cls = [s.icon, framed && s.framed, danger && s.iconDanger, (refused || busy) && s.dim]
    .filter(Boolean)
    .join(" ");
  const tip = refused ? `${label}. ${refused}` : label;
  if (href && !refused) {
    return (
      <a className={cls} href={href} aria-label={label} data-tip={tip}>
        <Icon name={icon} />
      </a>
    );
  }
  return (
    <button
      type="button"
      className={cls}
      aria-label={tip}
      data-tip={tip}
      // `aria-disabled` and not `disabled`: a disabled button takes no focus
      // and no hover, so nobody could read why it refuses.
      aria-disabled={refused || busy ? true : undefined}
      onClick={(e) => {
        if (refused || busy) return;
        onClick?.(e);
      }}
    >
      <Icon name={icon} />
    </button>
  );
}

/** A button with a word. A page has at most one `main`. */
export function Button({
  children,
  icon,
  kind = "plain",
  type = "button",
  onClick,
  href,
  disabled,
  title,
  name,
  end,
}: {
  children: ReactNode;
  icon?: IconName;
  /** `away`: red words at the start of a foot, for the act that a dialog confirms. */
  kind?: "main" | "plain" | "danger" | "away";
  type?: "button" | "submit";
  onClick?: MouseEventHandler<HTMLButtonElement>;
  href?: string;
  disabled?: boolean;
  /** Why it is off. `actionrow.test.ts` asks for it. */
  title?: string;
  /** The accessible name, when the word alone does not name the target. */
  name?: string;
  /** Push it to the end of its row. */
  end?: boolean;
}) {
  const cls = [s.btn, kind === "main" && s.main, kind === "danger" && s.fill, kind === "away" && s.away, end && s.end]
    .filter(Boolean)
    .join(" ");
  const inner = (
    <>
      {icon && <Icon name={icon} />}
      {children}
    </>
  );
  if (href) {
    return (
      <a className={cls} href={href}>
        {inner}
      </a>
    );
  }
  return (
    <button type={type} className={cls} onClick={onClick} disabled={disabled} title={title} aria-label={name}>
      {inner}
    </button>
  );
}

/** A row of icons on one thing. */
export function Acts({ children, end }: { children: ReactNode; end?: boolean }) {
  return <span className={end ? `${s.acts} ${s.end}` : s.acts}>{children}</span>;
}
