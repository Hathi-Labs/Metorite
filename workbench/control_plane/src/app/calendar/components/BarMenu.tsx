"use client";

/**
 * A menu of the calendar bar (CAL-UX-2): a button that opens a short list. Each
 * row has a label and one line that says what it does. A row that cannot run
 * now is off, and its line gives the reason.
 *
 * Fence: `BarMenu.test.tsx`.
 */
import { useEffect, useState, type ReactNode } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import AnchoredPanel from "@/components/ui/AnchoredPanel";
import type { MenuRow } from "../lib/calendarBar";

export function BarMenuList({
  rows,
  onPick,
  label,
}: {
  rows: MenuRow[];
  onPick: (id: string) => void;
  label: string;
}) {
  return (
    <div role="menu" aria-label={label} className="w-72 p-1">
      {rows.map((r) => (
        <button
          key={r.id}
          type="button"
          role="menuitem"
          disabled={!!r.offReason}
          onClick={() => onPick(r.id)}
          className="tech-transition flex w-full items-start gap-2 rounded-md px-2.5 py-2 text-left hover:bg-muted focus-visible:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-60 disabled:hover:bg-transparent"
        >
          {r.icon && (
            <Icon
              name={r.icon}
              className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground"
            />
          )}
          <span className="min-w-0">
            <span className="block text-xs font-medium text-foreground">
              {r.label}
            </span>
            <span className="block text-xs text-muted-foreground">
              {r.offReason ?? r.hint}
            </span>
          </span>
        </button>
      ))}
    </div>
  );
}

export function BarMenu({
  label,
  icon,
  primary = false,
  rows,
  onPick,
  children,
}: {
  label: string;
  icon: string;
  primary?: boolean;
  rows: MenuRow[];
  onPick: (id: string) => void;
  children?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [btn, setBtn] = useState<HTMLElement | null>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      const el = e.target as HTMLElement | null;
      if (btn?.contains(el) || el?.closest("[role=menu]")) return;
      setOpen(false);
    };
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        btn?.querySelector("button")?.focus();
      }
    };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", esc);
    };
  }, [open, btn]);
  return (
    <>
      <span ref={setBtn} className="inline-flex">
        <Button
          variant={primary ? "primary" : "secondary"}
          size="none"
          radius="keep"
          layout=""
          type="button"
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
          className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-2.5 py-1.5 text-xs font-medium"
        >
          <Icon name={icon} className="h-3.5 w-3.5" />
          {label}
          <Icon name="ChevronDown" className="h-3 w-3" />
        </Button>
      </span>
      <AnchoredPanel anchor={btn} open={open} align="end">
        <BarMenuList
          label={label}
          rows={rows}
          onPick={(id) => {
            setOpen(false);
            onPick(id);
          }}
        />
        {children}
      </AnchoredPanel>
    </>
  );
}
