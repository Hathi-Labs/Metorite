/**
 * The parts of the compositional Tabs of the studio kit (STU-CF-R1): TabsList, TabsTrigger and TabsContent.
 * They sit inside `Tabs` of `tabs.tsx` and read its state. They are a file of their own (STU-LAND review P1
 * of PR 4156), so their classes reach the sheet of the code-first kit and not main's sheet.
 */
import type { KeyboardEvent, ReactElement, ReactNode } from "react";

import { SEGMENT_TRACK, segmentClass } from "@/components/Tabs";

import { cx } from "./cx";
import { useTabs } from "./tabs";

export interface TabsListProps {
  className?: string;
  children?: ReactNode;
}

function step(e: KeyboardEvent<HTMLDivElement>) {
  const keys = ["ArrowRight", "ArrowLeft", "Home", "End"];
  if (!keys.includes(e.key)) return;
  const tabs = Array.from(e.currentTarget.querySelectorAll<HTMLElement>('[role="tab"]:not([disabled])'));
  if (tabs.length === 0) return;
  const at = tabs.findIndex((t) => t === document.activeElement);
  const to =
    e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : (at + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
  e.preventDefault();
  tabs[to].focus();
  tabs[to].click();
}

export function TabsList({ className, children }: TabsListProps): ReactElement {
  return (
    <div role="tablist" onKeyDown={step} className={cx("self-start", SEGMENT_TRACK, className)}>
      {children}
    </div>
  );
}

export interface TabsTriggerProps {
  value: string;
  disabled?: boolean;
  className?: string;
  children?: ReactNode;
}

export function TabsTrigger({ value, disabled, className, children }: TabsTriggerProps): ReactElement {
  const { value: current, setValue } = useTabs("TabsTrigger");
  const active = current === value;
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      tabIndex={active ? 0 : -1}
      disabled={disabled}
      onClick={() => setValue(value)}
      className={cx(segmentClass(active), "disabled:opacity-50", className)}
    >
      {children}
    </button>
  );
}

export interface TabsContentProps {
  value: string;
  className?: string;
  children?: ReactNode;
}

export function TabsContent({ value, className, children }: TabsContentProps): ReactElement | null {
  const { value: current } = useTabs("TabsContent");
  if (current !== value) return null;
  return (
    <div role="tabpanel" className={className}>
      {children}
    </div>
  );
}
