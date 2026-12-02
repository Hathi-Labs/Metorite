"use client";

/**
 * The "…" menu of one row of the forms list (CRM-FORMS-UI, task 4934). It is
 * an `AnchoredPanel` with `Button` rows, the shape of `ChatMoreMenu`. A tap
 * outside, or Escape, closes it and gives focus back to the control.
 */

import { useEffect, useState } from "react";

import AnchoredPanel from "@/components/ui/AnchoredPanel";
import Button from "@/components/ui/Button";
import { domClickWalk, shouldDismiss } from "@/lib/outsideClick";

export type RowMenuItem = { id: string; label: string; icon?: string; destructive?: boolean };

export default function RowMenu({
  label,
  items,
  onPick,
}: {
  /** The name of the row, for the control's accessible name. */
  label: string;
  items: readonly RowMenuItem[];
  onPick: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLSpanElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (event: MouseEvent) => {
      if (shouldDismiss(event.target as Element | null, domClickWalk(anchor))) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      event.preventDefault();
      setOpen(false);
      anchor?.querySelector<HTMLElement>("button")?.focus();
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey, true);
    const id = requestAnimationFrame(() => {
      document.querySelector<HTMLElement>("[data-forms-row-menu] [role='menuitem']")?.focus();
    });
    return () => {
      cancelAnimationFrame(id);
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey, true);
    };
  }, [open, anchor]);

  return (
    <>
      <span ref={setAnchor} className="inline-flex shrink-0">
        <Button
          variant="ghost"
          size="icon-sm"
          icon="MoreHorizontal"
          aria-label={`More for ${label}`}
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        />
      </span>
      <AnchoredPanel
        anchor={anchor}
        open={open}
        align="end"
        maxHeight={320}
        className="w-48 p-1"
        panelProps={{ role: "menu", "aria-label": `Actions for ${label}`, "data-forms-row-menu": "" }}
      >
        {items.map((item) => (
          <Button
            key={item.id}
            type="button"
            role="menuitem"
            variant="ghost"
            size="sm"
            layout="flex w-full items-center justify-start"
            icon={item.icon}
            onClick={() => {
              setOpen(false);
              onPick(item.id);
            }}
          >
            {item.label}
          </Button>
        ))}
      </AnchoredPanel>
    </>
  );
}
