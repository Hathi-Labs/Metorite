"use client";

/**
 * Projects · a button that opens its content as a bottom sheet on a phone and
 * as an anchored popover on a desktop (WS-64 OP-1, `one_projects_app.md` §5.3).
 *
 * Both surfaces are the house primitives: `Modal placement="sheet"` and
 * `AnchoredPanel`. This file owns only the choice between them, so the Filters
 * and View controls are one component on both screens and not two.
 */

import { useRef, useState, type ReactNode } from "react";

import AnchoredPanel from "@/components/ui/AnchoredPanel";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import { OFF_DEFAULT } from "@/components/ui/SelectButton";
import { useDismiss } from "@/hooks/useDismiss";

export function SheetButton({
  label,
  title,
  icon,
  phone,
  highlighted = false,
  iconOnly = false,
  ariaLabel,
  containFocus = false,
  children,
}: {
  /** The visible words of the button, and the title of the sheet. */
  label: string;
  /** The title of the sheet when it differs from the button's words. */
  title?: string;
  icon: string;
  /** True on a phone: a bottom sheet. False: a popover under the button. */
  phone: boolean;
  /** The button wears the active pair while something it holds is on. */
  highlighted?: boolean;
  /** Draw the icon only. `label` is then its name, its tip and the sheet title. */
  iconOnly?: boolean;
  ariaLabel?: string;
  /** Hold the keyboard focus in the popover (`AnchoredPanel.containFocus`).
   *  For content of plain links and buttons, which Tab cannot reach else. */
  containFocus?: boolean;
  /** The content, given a function that closes the sheet. */
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const root = useRef<HTMLSpanElement | null>(null);
  const close = () => setOpen(false);
  // The Modal dismisses itself. The popover needs the outside-click walk.
  useDismiss(open && !phone, close, root);

  return (
    <span ref={root} className="inline-flex shrink-0">
      <Button
        variant={iconOnly ? "ghost" : "secondary"}
        size="sm"
        icon={icon}
        className={highlighted ? OFF_DEFAULT : undefined}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={ariaLabel ?? (iconOnly ? label : undefined)}
        title={iconOnly ? label : undefined}
        onClick={(event) => {
          setAnchor(event.currentTarget);
          setOpen((now) => !now);
        }}
      >
        {iconOnly ? null : label}
      </Button>
      {phone ? (
        <Modal
          open={open}
          onClose={close}
          title={title ?? label}
          placement="sheet"
          size="md"
          className="max-h-[85vh]"
        >
          <div className="min-h-0 overflow-y-auto p-3">{children(close)}</div>
        </Modal>
      ) : (
        <AnchoredPanel
          anchor={anchor}
          open={open}
          align="end"
          maxHeight={560}
          containFocus={containFocus}
          className="w-80 max-h-[560px]"
          panelProps={{
            role: "dialog",
            "aria-label": title ?? label,
            // A portal bubbles its keys to the React parents. Without this,
            // Escape here also closes the task panel that holds the button.
            onKeyDown: containFocus
              ? (event) => {
                  if (event.key !== "Escape") return;
                  event.preventDefault();
                  event.stopPropagation();
                  close();
                }
              : undefined,
          }}
        >
          <div className="p-3">{children(close)}</div>
        </AnchoredPanel>
      )}
    </span>
  );
}

export default SheetButton;
