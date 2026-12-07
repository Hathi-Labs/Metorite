/** Table, with the parts of shadcn/ui (STU-CF-R1). A wide table scrolls inside its own box. */
import type { HTMLAttributes, ReactElement, TdHTMLAttributes, ThHTMLAttributes } from "react";

import { cx } from "./cx";

export type KitTableProps = HTMLAttributes<HTMLTableElement>;
export type KitSectionProps = HTMLAttributes<HTMLTableSectionElement>;
export type KitRowProps = HTMLAttributes<HTMLTableRowElement>;
export type KitHeadProps = ThHTMLAttributes<HTMLTableCellElement>;
export type KitCellProps = TdHTMLAttributes<HTMLTableCellElement>;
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

export function TableCell({ className, ...rest }: KitCellProps): ReactElement {
  return <td {...rest} className={cx("px-3 py-2 align-middle", className)} />;
}

export function TableCaption({ className, ...rest }: KitCaptionProps): ReactElement {
  return <caption {...rest} className={cx("mt-2 text-xs text-muted-foreground", className)} />;
}
