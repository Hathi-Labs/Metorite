/**
 * Tabs: the data-driven Tabs of the app, and the compositional Tabs of shadcn/ui, in ONE name
 * (STU-CF-R1). A call with a `tabs` prop draws the old bar. A call with children draws parts.
 *
 * The parts (TabsList, TabsTrigger, TabsContent) are in `tabsParts.tsx` (STU-LAND review P1 of PR 4156).
 * `Tabs` is one of main's kit names, so this file is in the class closure of main's sheet
 * (`buildMainFrameCss`). The classes of the parts belong to the kit of the code-first fact only.
 *
 *     <Tabs defaultValue="all">
 *       <TabsList><TabsTrigger value="all">All</TabsTrigger><TabsTrigger value="won">Won</TabsTrigger></TabsList>
 *       <TabsContent value="all">...</TabsContent>
 *       <TabsContent value="won">...</TabsContent>
 *     </Tabs>
 */
import { createContext, useContext } from "react";
import type { ReactElement, ReactNode } from "react";

import AppTabs from "@/components/Tabs";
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

/** The state of the Tabs around a part. A part outside Tabs throws. */
export function useTabs(part: string): TabsState {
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
