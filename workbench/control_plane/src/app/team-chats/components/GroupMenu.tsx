"use client";

/** The menu of a group, for an admin (TC-4). The acts open in `TeamChats.tsx`. */

import { useState } from "react";

import { ContextMenu, type CtxItem } from "@/components/ContextMenu";
import { themedIcon } from "@/components/Icon";
import Button from "@/components/ui/Button";

export type GroupAct = "file" | "people" | "keep" | "rename" | "remove" | "answers";

const ACTS: ReadonlyArray<{ act: GroupAct; label: string; icon: string }> = [
  { act: "file", label: "Bring in a newer file", icon: "Upload" },
  { act: "people", label: "Change who can read it", icon: "Users" },
  { act: "keep", label: "Keep messages for...", icon: "Clock" },
  { act: "rename", label: "Rename", icon: "Pencil" },
];

const ANSWERS: (typeof ACTS)[number] = { act: "answers", label: "Mira's answers", icon: "Sparkles" };

/** The width of the menu, so it opens under the right end of its button. */
const MENU_WIDTH = 224;

export default function GroupMenu({
  onAct,
  answers = false,
}: {
  onAct: (act: GroupAct) => void;
  /** The group is linked, and Mira can answer in it (FO-71b part 5). */
  answers?: boolean;
}) {
  const [menu, setMenu] = useState<{
    x: number;
    y: number;
    keyboard: boolean;
    button: HTMLButtonElement;
  } | null>(null);

  const items: CtxItem[] = [
    ...[...(answers ? [ANSWERS] : []), ...ACTS].map(
      (a): CtxItem => ({
        kind: "item",
        label: a.label,
        icon: themedIcon(a.icon),
        onSelect: () => onAct(a.act),
      }),
    ),
    { kind: "sep" },
    {
      kind: "item",
      label: "Remove group",
      icon: themedIcon("Trash2"),
      danger: true,
      onSelect: () => onAct("remove"),
    },
  ];

  return (
    <>
      <Button
        variant="ghost"
        size="icon-sm"
        icon="MoreHorizontal"
        aria-label="Change this group"
        title="Change this group"
        aria-haspopup="menu"
        aria-expanded={menu !== null}
        onClick={(event) => {
          const button = event.currentTarget;
          const rect = button.getBoundingClientRect();
          setMenu({
            x: Math.max(4, rect.right - MENU_WIDTH),
            y: rect.bottom + 2,
            keyboard: event.detail === 0,
            button,
          });
        }}
      />
      {menu ? (
        <ContextMenu
          x={menu.x}
          y={menu.y}
          items={items}
          autoFocus={menu.keyboard}
          onClose={() => {
            setMenu(null);
            if (menu.keyboard) menu.button.focus();
          }}
        />
      ) : null}
    </>
  );
}
