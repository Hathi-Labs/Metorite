"use client";

/**
 * The "…" menu of one app, workflow or skill in AI Studio (task 5280).
 *
 * The control is always visible, so a touch screen has it too. The menu is the
 * shared `ContextMenu`, hung from the control and portalled to `<body>`, so no
 * card clips it. Escape, Tab, a click outside and a pick close it, and the focus
 * goes back to the control. Put it BESIDE the open control of a card and never
 * inside it. Then a click or an Enter here cannot open the card.
 * Fence: `cardMenu.test.ts` and `e2e/studio-card-delete.spec.ts`.
 */
import { useRef, useState } from "react";
import { createPortal } from "react-dom";

import { ContextMenu } from "@/components/ContextMenu";
import { themedIcon } from "@/components/Icon";
import Button from "@/components/ui/Button";

export interface CardMenuItem {
  label: string;
  icon: string;
  onSelect: () => void;
  danger?: boolean;
}

export interface CardMenuProps {
  /** The name of the thing, for the accessible name of the control. */
  name: string;
  items: readonly CardMenuItem[];
  /** A quiet line above the items. It is not a control. */
  note?: string;
  busy?: boolean;
  className?: string;
  /** A words button (secondary, with a plus) in place of the round "…" button. */
  label?: string;
}

/** The width that `ContextMenu` takes at the least. The menu hangs by its right edge. */
const MENU_WIDTH = 196;

export default function CardMenu({ name, items, note, busy = false, className, label }: CardMenuProps) {
  const trigger = useRef<HTMLSpanElement>(null);
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);

  const close = () => {
    setAt(null);
    trigger.current?.querySelector("button")?.focus();
  };
  const toggle = () => {
    const rect = trigger.current?.getBoundingClientRect();
    if (at || !rect) { setAt(null); return; }
    // A round "…" hangs by its right edge. A words button hangs by its left edge.
    setAt({ x: label ? rect.left : Math.max(4, rect.right - MENU_WIDTH), y: rect.bottom + 4 });
  };

  return (
    <span ref={trigger} className={`inline-flex shrink-0 ${className ?? ""}`}>
      {label ? (
        <Button type="button" variant="secondary" size="sm" icon="Plus" loading={busy} disabled={busy}
          aria-haspopup="menu" aria-expanded={at !== null} onClick={toggle}>
          {label}
        </Button>
      ) : (
        <Button type="button" variant="ghost" size="icon-sm" icon="MoreHorizontal" loading={busy}
          aria-label={`More for ${name}`} aria-haspopup="menu" aria-expanded={at !== null} onClick={toggle} />
      )}
      {at
        ? createPortal(
          <div onKeyDown={(e) => {
            if (e.key === "Tab") { e.preventDefault(); close(); }
            // Inside a dialog, one Escape closes the menu and not the dialog behind it.
            else if (e.key === "Escape") { e.stopPropagation(); close(); }
          }}>
            <ContextMenu x={at.x} y={at.y} autoFocus onClose={close}
              items={[
                ...(note ? [{ kind: "label" as const, label: note }] : []),
                ...items.map((item) => ({
                  kind: "item" as const, label: item.label, icon: themedIcon(item.icon),
                  onSelect: item.onSelect, danger: item.danger,
                })),
              ]} />
          </div>,
          document.body,
        )
        : null}
    </span>
  );
}
