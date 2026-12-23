/**
 * The small parts of shadcn/ui (STU-CF-R1): Badge, Label, Switch, Separator, Alert, Progress,
 * Skeleton and Avatar. Each wraps a part of the app, or draws with its tokens, so each one follows
 * the colour mode, the density and the accent.
 */
import { createContext, useContext, useState } from "react";
import type { ChangeEvent, ImgHTMLAttributes, LabelHTMLAttributes, ReactElement, ReactNode } from "react";

import Icon from "@/components/Icon";
import { BADGE_BASE, badgeTone } from "@/components/ui/Badge";
import type { BadgeTone } from "@/components/ui/Badge";
import ProgressBar from "@/components/ui/ProgressBar";
import { Skeleton as AppSkeleton } from "@/components/ui/Skeleton";
import AppSwitch from "@/components/ui/Switch";
import AppCheckbox from "@/components/ui/Checkbox";
import type { CheckboxProps as AppCheckboxProps } from "@/components/ui/Checkbox";

import { cx, useControllable } from "./cx";
import type { KitDivProps } from "./cx";

export type KitBadgeVariant = "default" | "secondary" | "outline" | "destructive" | "success" | "warning";

const BADGE_TONE: Record<Exclude<KitBadgeVariant, "outline">, BadgeTone> = {
  default: "primary",
  secondary: "neutral",
  destructive: "destructive",
  success: "success",
  warning: "warning",
};

export interface KitBadgeProps {
  variant?: KitBadgeVariant;
  className?: string;
  /** The whole text in a tooltip, for a badge that truncates. */
  title?: string;
  children?: ReactNode;
}

export function Badge({ variant = "default", className, title, children }: KitBadgeProps): ReactElement {
  const tone = variant === "outline" ? "border border-border text-foreground" : badgeTone(BADGE_TONE[variant]);
  return <span title={title} className={cx(BADGE_BASE, "px-1.5 py-0.5 text-[11px] font-medium leading-4", tone, className)}>{children}</span>;
}

export type KitLabelProps = LabelHTMLAttributes<HTMLLabelElement>;

export function Label({ className, ...rest }: KitLabelProps): ReactElement {
  return <label {...rest} className={cx("text-sm font-medium leading-none text-foreground", className)} />;
}

export interface KitSwitchProps {
  checked?: boolean;
  defaultChecked?: boolean;
  onCheckedChange?: (checked: boolean) => void;
  disabled?: boolean;
  id?: string;
  "aria-label"?: string;
  className?: string;
}

export function Switch({ checked, defaultChecked = false, onCheckedChange, disabled, id, className, ...rest }: KitSwitchProps): ReactElement {
  const [on, setOn] = useControllable<boolean>(checked, defaultChecked, onCheckedChange);
  return <AppSwitch id={id} checked={on} onChange={setOn} disabled={disabled} label={rest["aria-label"]} className={className} />;
}

export type KitCheckboxProps = AppCheckboxProps & {
  /** The new checked value: the shadcn shape, as the kit Switch takes it (task 6673). `onChange` still works. */
  onCheckedChange?: (checked: boolean) => void;
};

/**
 * The checkbox of a screen. It is the app's checkbox, and it also takes `onCheckedChange(checked)`, the shape that
 * Mira writes and that the kit Switch takes. Round 5 (task 6673): a screen passed `onCheckedChange` to the app's
 * checkbox, which reads only `onChange`, so no checklist box could be ticked.
 */
export function Checkbox({ onCheckedChange, onChange, ...rest }: KitCheckboxProps): ReactElement {
  const handle = onChange || onCheckedChange
    ? (e: ChangeEvent<HTMLInputElement>) => { onChange?.(e); onCheckedChange?.(e.currentTarget.checked); }
    : undefined;
  return <AppCheckbox {...rest} onChange={handle} />;
}

export interface KitSeparatorProps {
  orientation?: "horizontal" | "vertical";
  className?: string;
}

export function Separator({ orientation = "horizontal", className }: KitSeparatorProps): ReactElement {
  return (
    <div
      role="separator"
      aria-orientation={orientation}
      className={cx("shrink-0 bg-border", orientation === "vertical" ? "h-full w-px" : "h-px w-full", className)}
    />
  );
}

export interface KitAlertProps extends KitDivProps {
  variant?: "default" | "destructive";
  /** The name of an icon, drawn before the words. */
  icon?: string;
}

export function Alert({ variant = "default", icon, className, children, ...rest }: KitAlertProps): ReactElement {
  return (
    <div
      role="alert"
      {...rest}
      className={cx(
        "flex items-start gap-3 rounded-lg border p-3 text-sm",
        variant === "destructive"
          ? "border-destructive/40 bg-destructive/10 text-destructive"
          : "border-border bg-card text-foreground",
        className,
      )}
    >
      {icon ? <Icon name={icon} size={16} className="mt-0.5 shrink-0" /> : null}
      <div className="flex min-w-0 flex-1 flex-col gap-1">{children}</div>
    </div>
  );
}

export function AlertTitle({ className, ...rest }: KitDivProps): ReactElement {
  return <div {...rest} className={cx("font-medium leading-none", className)} />;
}

export function AlertDescription({ className, ...rest }: KitDivProps): ReactElement {
  return <div {...rest} className={cx("text-xs opacity-90", className)} />;
}

export interface KitProgressProps {
  /** 0 to 100. */
  value?: number;
  "aria-label"?: string;
  className?: string;
}

export function Progress({ value = 0, className, ...rest }: KitProgressProps): ReactElement {
  return (
    <div className={className}>
      <ProgressBar percent={value} label={rest["aria-label"] ?? "Progress"} caption={false} />
    </div>
  );
}

export interface KitSkeletonProps {
  className?: string;
}

export function Skeleton({ className }: KitSkeletonProps): ReactElement {
  return <AppSkeleton className={className ?? "h-4 w-full"} />;
}

type ImageState = "idle" | "loaded" | "error";
const AvatarContext = createContext<{ state: ImageState; set: (s: ImageState) => void }>({ state: "idle", set: () => {} });

export function Avatar({ className, children, ...rest }: KitDivProps): ReactElement {
  const [state, set] = useState<ImageState>("idle");
  return (
    <AvatarContext.Provider value={{ state, set }}>
      <div
        {...rest}
        className={cx("relative inline-flex h-9 w-9 shrink-0 items-center justify-center overflow-hidden rounded-full bg-secondary text-xs font-medium text-muted-foreground", className)}
      >
        {children}
      </div>
    </AvatarContext.Provider>
  );
}

export type KitAvatarImageProps = ImgHTMLAttributes<HTMLImageElement>;

export function AvatarImage({ className, alt = "", ...rest }: KitAvatarImageProps): ReactElement | null {
  const { state, set } = useContext(AvatarContext);
  if (state === "error" || !rest.src) return null;
  return (
    <img
      {...rest}
      alt={alt}
      onLoad={() => set("loaded")}
      onError={() => set("error")}
      className={cx("absolute inset-0 h-full w-full object-cover", state === "loaded" ? "" : "opacity-0", className)}
    />
  );
}

export function AvatarFallback({ className, ...rest }: KitDivProps): ReactElement | null {
  const { state } = useContext(AvatarContext);
  if (state === "loaded") return null;
  return <span {...rest} className={cx("uppercase", className)} />;
}
