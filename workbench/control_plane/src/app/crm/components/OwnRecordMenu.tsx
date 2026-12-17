"use client";

/**
 * The menu of a record of a module that the company made (CRX-1b, task 2734).
 *
 * It holds the place for Delete. With no line (`recordMenuItems`), it draws
 * nothing, so no empty menu shows. The slice that adds the DELETE of a record
 * passes `onDelete` to the record sheet.
 */

import { useState } from "react";

import { ContextMenu, type CtxItem } from "@/components/ContextMenu";
import Button from "@/components/ui/Button";
import { recordMenuItems } from "../lib/ownModules";

export default function OwnRecordMenu({ onDelete }: { onDelete?: () => void }) {
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);
  const lines = recordMenuItems({ onDelete });
  if (lines.length === 0) return null;
  const items: CtxItem[] = lines.map((line) => ({
    kind: "item",
    label: line.label,
    danger: line.danger,
    onSelect: line.run,
  }));
  return (
    <>
      <Button
        variant="ghost"
        size="icon-xs"
        icon="MoreHorizontal"
        aria-label="More for this record"
        aria-haspopup="menu"
        onClick={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          setAt({ x: r.left, y: r.bottom + 4 });
        }}
      />
      {at ? <ContextMenu x={at.x} y={at.y} items={items} autoFocus onClose={() => setAt(null)} /> : null}
    </>
  );
}
