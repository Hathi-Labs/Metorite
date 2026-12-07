/**
 * Tabs: the data-driven Tabs of the app, and the compositional Tabs of shadcn/ui, in ONE name
 * (STU-CF-R1). A call with a `tabs` prop draws the old bar. A call with children draws parts.
 *
 *     <Tabs defaultValue="all">
 *       <TabsList><TabsTrigger value="all">All</TabsTrigger><TabsTrigger value="won">Won</TabsTrigger></TabsList>
 *       <TabsContent value="all">...</TabsContent>
 *       <TabsContent value="won">...</TabsContent>
 *     </Tabs>
 */
import { createContext, useContext } from "react";
import type { KeyboardEvent, ReactElement, ReactNode } from "react";

import AppTabs, { SEGMENT_TRACK, segmentClass } from "@/components/Tabs";
import type { TabsProps as DataTabsProps } from "@/components/Tabs";

import { cx, useControllable } from "./cx";

export interface TabsRootProps {
  value?: string;
  defaultValue?: string;
  onValueChange?: (value: string) => void;
  className?: string;
  children?: ReactNode;
}

interface TabsState {
  value: string;
  setValue: (value: string) => void;
}

const TabsContext = createContext<TabsState | null>(null);

function useTabs(part: string): TabsState {
  const ctx = useContext(TabsContext);
  if (!ctx) throw new Error(`${part} must sit inside Tabs.`);
  return ctx;
}

function Root({ value, defaultValue = "", onValueChange, className, children }: TabsRootProps): ReactElement {
  const [current, setValue] = useControllable<string>(value, defaultValue, onValueChange);
  return (
    <TabsContext.Provider value={{ value: current, setValue }}>
      <div className={cx("flex flex-col gap-3", className)}>{children}</div>
    </TabsContext.Provider>
  );
}

export function Tabs(props: DataTabsProps | TabsRootProps): ReactElement {
  if ("tabs" in props) return <AppTabs {...props} />;
  return <Root {...props} />;
}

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
