/** Card, with the parts of shadcn/ui (STU-CF-R1). The surface is `bg-card` on `border-border`. */
import type { ReactElement } from "react";

import { cx } from "./cx";
import type { KitDivProps } from "./cx";

export function Card({ className, ...rest }: KitDivProps): ReactElement {
  return (
    <div
      {...rest}
      className={cx("rounded-xl border border-border bg-card text-card-foreground shadow-sm glass:shadow-none", className)}
    />
  );
}

export function CardHeader({ className, ...rest }: KitDivProps): ReactElement {
  return <div {...rest} className={cx("flex flex-col gap-1 p-4 pb-2", className)} />;
}

export function CardTitle({ className, ...rest }: KitDivProps): ReactElement {
  return <div {...rest} className={cx("text-sm font-semibold leading-none text-foreground", className)} />;
}

export function CardDescription({ className, ...rest }: KitDivProps): ReactElement {
  return <div {...rest} className={cx("text-xs text-muted-foreground", className)} />;
}

export function CardContent({ className, ...rest }: KitDivProps): ReactElement {
  return <div {...rest} className={cx("p-4 pt-2", className)} />;
}

export function CardFooter({ className, ...rest }: KitDivProps): ReactElement {
  return <div {...rest} className={cx("flex items-center gap-2 p-4 pt-0", className)} />;
}
