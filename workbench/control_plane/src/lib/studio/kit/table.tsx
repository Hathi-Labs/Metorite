/** Table, with the parts of shadcn/ui (STU-CF-R1). A wide table scrolls inside its own box. */
import type { HTMLAttributes, ReactElement, TdHTMLAttributes, ThHTMLAttributes } from "react";

import { cx } from "./cx";
import { OverflowTip } from "./overflowTip";

export type KitTableProps = HTMLAttributes<HTMLTableElement>;
export type KitSectionProps = HTMLAttributes<HTMLTableSectionElement>;
export type KitRowProps = HTMLAttributes<HTMLTableRowElement>;
export type KitHeadProps = ThHTMLAttributes<HTMLTableCellElement>;
export type KitCellProps = TdHTMLAttributes<HTMLTableCellElement> & {
  /** One line with an ellipsis, and the whole text in a tooltip. Set `max-w-*` in `className` to choose the width. */
  truncate?: boolean;
};
export type KitCaptionProps = HTMLAttributes<HTMLTableCaptionElement>;

export function Table({ className, ...rest }: KitTableProps): ReactElement {
  return (
    <div className="relative w-full overflow-x-auto">
      <table {...rest} className={cx("w-full caption-bottom border-collapse text-sm text-foreground", className)} />
    </div>
  );
}

export function TableHeader({ className, ...rest }: KitSectionProps): ReactElement {
  return <thead {...rest} className={cx("text-muted-foreground", className)} />;
}

export function TableBody({ className, ...rest }: KitSectionProps): ReactElement {
  return <tbody {...rest} className={className} />;
}

export function TableRow({ className, ...rest }: KitRowProps): ReactElement {
  return <tr {...rest} className={cx("border-b border-border tech-transition hover:bg-secondary/40", className)} />;
}

export function TableHead({ className, ...rest }: KitHeadProps): ReactElement {
  return (
    <th
      {...rest}
      className={cx("h-9 whitespace-nowrap px-3 text-left align-middle text-xs font-medium text-muted-foreground", className)}
    />
  );
}

/** A text with no space and no more than 40 characters: an id, a date, a code. It never wraps. */
const SHORT_WORD = /^\S{1,40}$/;

/** A cell is never narrower than 7rem, so a text never breaks to one word on a line. A wide table scrolls in its box. */
export function TableCell({ className, truncate, children, ...rest }: KitCellProps): ReactElement {
  const word = typeof children === "string" && SHORT_WORD.test(children);
  return (
    <td {...rest} className={cx("min-w-[7rem] px-3 py-2 align-middle", (word || truncate) && "whitespace-nowrap", truncate && "max-w-[20rem]", className)}>
      {truncate ? <OverflowTip>{children}</OverflowTip> : children}
    </td>
  );
}

export function TableCaption({ className, ...rest }: KitCaptionProps): ReactElement {
  return <caption {...rest} className={cx("mt-2 text-xs text-muted-foreground", className)} />;
}
