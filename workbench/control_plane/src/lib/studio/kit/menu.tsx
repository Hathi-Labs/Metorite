/**
 * DropdownMenu and Tooltip, with the parts of shadcn/ui (STU-CF-R1), on `AnchoredPanel` of the
 * app. The panel draws in the document of the frame, on the card surface, and it closes on an
 * outside press and on Escape.
 *
 *     <DropdownMenu>
 *       <DropdownMenuTrigger asChild><Button variant="ghost">Actions</Button></DropdownMenuTrigger>
 *       <DropdownMenuContent>
 *         <DropdownMenuItem onSelect={archive}>Archive</DropdownMenuItem>
 *       </DropdownMenuContent>
 *     </DropdownMenu>
 */
import { createContext, isValidElement, useCallback, useContext, useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent, ReactElement, ReactNode } from "react";

import AnchoredPanel from "@/components/ui/AnchoredPanel";
import Button from "@/components/ui/Button";
import { domClickWalk, shouldDismiss } from "@/lib/outsideClick";

import { cx, mergeInto, useControllable } from "./cx";

interface MenuState {
  open: boolean;
  setOpen: (open: boolean) => void;
  anchor: HTMLSpanElement | null;
  id: string;
}

const MenuContext = createContext<MenuState | null>(null);

function useMenu(part: string): MenuState {
  const ctx = useContext(MenuContext);
  if (!ctx) throw new Error(`${part} must sit inside DropdownMenu.`);
  return ctx;
}

export interface DropdownMenuProps {
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
  children?: ReactNode;
}

export function DropdownMenu({ open, defaultOpen = false, onOpenChange, children }: DropdownMenuProps): ReactElement {
  const [isOpen, setOpen] = useControllable<boolean>(open, defaultOpen, onOpenChange);
  const [anchor, setAnchor] = useState<HTMLSpanElement | null>(null);
  const id = useId();
  // A stable ref callback, so React does not detach and attach it on each render.
  const attach = useCallback((node: HTMLSpanElement | null) => setAnchor(node), []);

  useEffect(() => {
    if (!isOpen) return;
    const onDown = (event: MouseEvent) => {
      if (shouldDismiss(event.target as Element | null, domClickWalk(anchor))) setOpen(false);
    };
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      anchor?.querySelector<HTMLElement>("button")?.focus({ preventScroll: true });
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
    // `setOpen` is new on each render and only forwards to the state.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, anchor]);

  return (
    <MenuContext.Provider value={{ open: isOpen, setOpen, anchor, id }}>
      <span ref={attach} className="relative inline-flex">
        {children}
      </span>
    </MenuContext.Provider>
  );
}

export interface DropdownMenuTriggerProps {
  asChild?: boolean;
  children?: ReactNode;
}

export function DropdownMenuTrigger({ asChild, children }: DropdownMenuTriggerProps): ReactElement {
  const { open, setOpen, id } = useMenu("DropdownMenuTrigger");
  const props = {
    onClick: () => setOpen(!open),
    "aria-haspopup": "menu" as const,
    "aria-expanded": open,
    "aria-controls": open ? id : undefined,
  };
  if (asChild && isValidElement(children)) return mergeInto(children, props);
  return (
    <Button variant="secondary" {...props}>
      {children}
    </Button>
  );
}

export interface DropdownMenuContentProps {
  /** The edge of the trigger that the menu lines up with. Default `start`. */
  align?: "start" | "end";
  className?: string;
  children?: ReactNode;
}

function move(e: KeyboardEvent<HTMLDivElement>) {
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  const items = Array.from(e.currentTarget.querySelectorAll<HTMLElement>('[role="menuitem"]:not([disabled])'));
  if (items.length === 0) return;
  const at = items.findIndex((el) => el === document.activeElement);
  const to = (at + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
  e.preventDefault();
  items[to].focus();
}

/** The list of items. It takes the focus on its first item when it mounts, and it runs the arrow keys itself. */
function MenuList({ children }: { children?: ReactNode }): ReactElement {
  const list = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    list.current?.querySelector<HTMLElement>('[role="menuitem"]:not([disabled])')?.focus({ preventScroll: true });
  }, []);
  return (
    <div ref={list} role="menu" onKeyDown={move}>
      {children}
    </div>
  );
}

export function DropdownMenuContent({ align = "start", className, children }: DropdownMenuContentProps): ReactElement {
  const { open, anchor, id } = useMenu("DropdownMenuContent");
  return (
    <AnchoredPanel
      anchor={anchor}
      open={open}
      align={align}
      maxHeight={320}
      className={cx("min-w-40 p-1", className)}
      panelProps={{ id }}
    >
      <MenuList>{children}</MenuList>
    </AnchoredPanel>
  );
}

export interface DropdownMenuItemProps {
  /** Runs when the member picks the item. The menu closes after it. */
  onSelect?: () => void;
  disabled?: boolean;
  /** The item does harm, such as a delete. It draws in the destructive tone. */
  destructive?: boolean;
  className?: string;
  children?: ReactNode;
}

export function DropdownMenuItem({ onSelect, disabled, destructive, className, children }: DropdownMenuItemProps): ReactElement {
  const { setOpen } = useMenu("DropdownMenuItem");
  return (
    <button
      type="button"
      role="menuitem"
      disabled={disabled}
      onClick={() => {
        onSelect?.();
        setOpen(false);
      }}
      className={cx(
        "flex w-full cursor-pointer items-center gap-2 rounded px-2 py-1.5 text-left text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring glass:rounded-lg",
        "hover:bg-muted focus-visible:bg-muted disabled:cursor-not-allowed disabled:opacity-50",
        destructive ? "text-destructive" : "text-foreground",
        className,
      )}
    >
      {children}
    </button>
  );
}

export function DropdownMenuLabel({ className, children }: { className?: string; children?: ReactNode }): ReactElement {
  return <div className={cx("px-2 py-1.5 text-[11px] font-medium text-muted-foreground", className)}>{children}</div>;
}

export function DropdownMenuSeparator(): ReactElement {
  return <div role="separator" className="-mx-1 my-1 h-px bg-border" />;
}

interface TipState {
  open: boolean;
  setOpen: (open: boolean) => void;
  anchor: HTMLSpanElement | null;
}

const TipContext = createContext<TipState | null>(null);

function useTip(part: string): TipState {
  const ctx = useContext(TipContext);
  if (!ctx) throw new Error(`${part} must sit inside Tooltip.`);
  return ctx;
}

/** shadcn wraps a screen in this. Here it only passes its children on. */
export function TooltipProvider({ children }: { children?: ReactNode }): ReactElement {
  return <>{children}</>;
}

export function Tooltip({ children }: { children?: ReactNode }): ReactElement {
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLSpanElement | null>(null);
  const attach = useCallback((node: HTMLSpanElement | null) => setAnchor(node), []);
  return (
    <TipContext.Provider value={{ open, setOpen, anchor }}>
      <span
        ref={attach}
        className="inline-flex"
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => setOpen(false)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => {
          if (e.key === "Escape") setOpen(false);
        }}
      >
        {children}
      </span>
    </TipContext.Provider>
  );
}

/** The element that the tip hangs from. The tip needs no props of its own. */
export function TooltipTrigger({ children }: { asChild?: boolean; children?: ReactNode }): ReactElement {
  return <>{children}</>;
}

export function TooltipContent({ className, children }: { className?: string; children?: ReactNode }): ReactElement {
  const { open, anchor } = useTip("TooltipContent");
  const id = useId();
  return (
    <AnchoredPanel
      anchor={anchor}
      open={open}
      variant="tip"
      layer="top"
      maxHeight={80}
      className={cx("max-w-64 px-2 py-1 text-xs", className)}
      panelProps={{ id, role: "tooltip" }}
    >
      {children}
    </AnchoredPanel>
  );
}
