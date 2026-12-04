"use client";

/**
 * The Export button of a list: one button that opens a short menu, "Excel"
 * and "CSV" (task 4139). The CRM and Projects toolbars draw it, so the two
 * apps offer the same choice in the same place.
 *
 * Each choice calls `onExport` with its format. The caller fetches the file
 * (see `@/lib/export`): a refusal of the server comes back as a sentence, not
 * as a tab of JSON. The button shows its busy state while the fetch runs.
 *
 * It is built from the house `Button` and `AnchoredPanel`, the same panel as
 * "Board options" of the CRM, so it adds no control of its own.
 *
 * The keyboard (verifier, task 4139): the old Export was one button, so the
 * menu must stay usable with no pointer. On open the focus moves to the first
 * choice, ArrowDown and ArrowUp move between choices, and Escape closes the
 * menu and puts the focus back on "Export". The panel draws one frame after it
 * opens, so the focus moves on the next frame.
 */

import { useCallback, useEffect, useId, useRef, useState } from "react";

import AnchoredPanel from "@/components/ui/AnchoredPanel";
import Button, { type ButtonSize, type ButtonVariant } from "@/components/ui/Button";
import { useDismiss } from "@/hooks/useDismiss";
import type { ExportFormat } from "@/lib/export";

export interface ExportMenuProps {
  onExport: (format: ExportFormat) => Promise<void> | void;
  /** True while the caller's fetch runs (a caller that tracks it itself). */
  busy?: boolean;
  variant?: ButtonVariant;
  size?: ButtonSize;
  /** False draws the icon only (a phone toolbar). */
  showLabel?: boolean;
  /** What the export holds, for the hint: "these filters and columns". */
  what?: string;
  /**
   * One muted line above the choices, and the end of the hint. For a
   * filter on screen that the file does not apply (SF-7a, task 4380).
   */
  note?: string;
}

/** The hint of the Export button, with the note at its end. */
export function exportTitle(what: string, note?: string): string {
  const base = `Export ${what} as Excel or CSV`;
  return note ? `${base}. ${note}` : base;
}

const CHOICES: { format: ExportFormat; label: string; icon: string; hint: string }[] = [
  { format: "xlsx", label: "Excel (.xlsx)", icon: "FileSpreadsheet", hint: "Typed columns, ready for Excel" },
  { format: "csv", label: "CSV", icon: "FileText", hint: "Plain text, for any tool" },
];

export default function ExportMenu({
  onExport,
  busy = false,
  variant = "ghost",
  size = "sm",
  showLabel = true,
  what = "what is on screen",
  note,
}: ExportMenuProps) {
  const [open, setOpen] = useState(false);
  const [running, setRunning] = useState(false);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const root = useRef<HTMLDivElement | null>(null);
  const menuId = useId();
  const noteId = useId();
  // The house `Button` takes no ref, so the menu finds its buttons by DOM.
  const items = useCallback(
    () => Array.from(document.getElementById(menuId)?.querySelectorAll<HTMLButtonElement>(
      "[data-export-format]") ?? []),
    [menuId],
  );
  const close = useCallback(() => setOpen(false), []);
  const escape = useCallback(() => {
    setOpen(false);
    root.current?.querySelector<HTMLButtonElement>("button")?.focus();
  }, []);
  useDismiss(open, close, root, escape);
  const loading = busy || running;

  useEffect(() => {
    if (!open) return;
    const frame = requestAnimationFrame(() => items()[0]?.focus());
    return () => cancelAnimationFrame(frame);
  }, [open, items]);

  function onMenuKey(event: React.KeyboardEvent) {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    const list = items();
    const at = list.findIndex((el) => el === document.activeElement);
    const step = event.key === "ArrowDown" ? 1 : -1;
    const next = (((at < 0 ? 0 : at + step) % list.length) + list.length) % list.length;
    list[next]?.focus();
  }

  return (
    <div ref={root} className="inline-flex">
      <Button
        variant={variant}
        size={size}
        icon="Download"
        loading={loading}
        disabled={loading}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Export"
        title={exportTitle(what, note)}
        selected={open}
        onClick={(e) => {
          setAnchor(e.currentTarget);
          setOpen((v) => !v);
        }}
      >
        {showLabel ? (loading ? "Exporting…" : "Export") : null}
      </Button>
      <AnchoredPanel
        anchor={anchor}
        open={open}
        align="end"
        className="w-52"
        panelProps={{
          role: "menu",
          "aria-label": "Export format",
          "aria-describedby": note ? noteId : undefined,
        }}
      >
        {note ? (
          <p id={noteId} className="px-3 pb-0.5 pt-2 text-[11px] leading-snug text-muted-foreground">
            {note}
          </p>
        ) : null}
        <div id={menuId} className="flex flex-col p-1" onKeyDown={onMenuKey}>
          {CHOICES.map((choice) => (
            <Button
              key={choice.format}
              role="menuitem"
              variant="ghost"
              size="sm"
              className="w-full justify-start"
              icon={choice.icon}
              title={choice.hint}
              data-export-format={choice.format}
              onClick={async () => {
                setOpen(false);
                setRunning(true);
                try {
                  await onExport(choice.format);
                } finally {
                  setRunning(false);
                }
              }}
            >
              {choice.label}
            </Button>
          ))}
        </div>
      </AnchoredPanel>
    </div>
  );
}
