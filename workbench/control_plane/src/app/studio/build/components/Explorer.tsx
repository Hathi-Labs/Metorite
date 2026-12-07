"use client";

/**
 * The Explorer of the Studio IDE: the tree of the parts of the app (`ai_studio.md` §6.3, G3a).
 * `buildOutline` makes the tree from the draft. A branch opens and closes. A click on a node
 * tells the page which object and which tab to show. The rows are `RailRow`, the one tree row.
 */
import { useState } from "react";

import Icon from "@/components/Icon";
import { RailRow } from "@/components/ui/RailRow";
import type { Reveal } from "@/lib/studio/codeReveal";
import type { Outline, OutlineKind, OutlineNode, OutlineTab } from "@/lib/studio/buildOutline";
import type { FormPart } from "@/lib/studio/fileForms";

const ICONS: Record<OutlineKind, string> = {
  app: "Boxes", branch: "Folder", object: "Table", field: "Hash", view: "LayoutGrid", action: "Zap", rule: "ShieldCheck",
  workflow: "Workflow", skill: "Sparkles", code: "Code", page: "FileText", rail: "PanelLeft", file: "FileCode", none: "Minus",
  folder: "Folder", settings: "SlidersHorizontal",
};

export interface ExplorerProps {
  outline: Outline;
  /** STU-CF-R2: the top rows of the one IDE (the files, app.json and Settings). They replace the tree of `outline`. */
  nodes?: readonly OutlineNode[];
  /** STU-CF-R2: the ids of the rows that start closed. Each other branch starts open. */
  startClosed?: readonly string[];
  /** STU-CF-R2: the mark of each file after a turn of Mira, by path. */
  marks?: Readonly<Record<string, "new" | "changed">>;
  /** The node that shows as picked: the selected object's id. */
  selectedObject: string | null;
  /** The draft file that shows as picked: its path (G8c). */
  selectedFile?: string | null;
  /** `part` is the part that opens as a form in the one IDE (ONE-4). The old tabs ignore it. */
  onPick: (pick: { object: string | null; tab: OutlineTab | null; reveal?: Reveal; page?: string; file?: string; part?: FormPart }) => void;
  /** ONE-1a: each row carries its full name as a tooltip, so a cut name can still be read. */
  fullNames?: boolean;
}

/** A row that only opens and closes. A click on it picks nothing. */
const ONLY_OPENS = new Set<OutlineKind>(["folder", "settings"]);

export default function Explorer({ outline, selectedObject, selectedFile = null, onPick, fullNames = false, nodes, startClosed, marks }: ExplorerProps) {
  // A branch is open until the member closes it, so a new part shows without a click.
  const [closed, setClosed] = useState<ReadonlySet<string>>(() => new Set(startClosed));
  const toggle = (id: string) =>
    setClosed((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  if (!nodes && !outline.root) {
    return <p role="status" className="p-3 text-xs text-muted-foreground">{outline.hint}</p>;
  }

  const row = (n: OutlineNode, depth: number): React.ReactNode => {
    const kids = n.children;
    const isNone = n.kind === "none";
    const open = !closed.has(n.id);
    const picked = (n.kind === "object" && n.object === selectedObject) || (n.kind === "file" && n.file === selectedFile);
    return (
      <div key={n.id}>
        <RailRow
          label={n.label}
          depth={depth}
          tree
          tier={n.kind === "app" || n.kind === "branch" || n.kind === "settings" ? "group" : "item"}
          icon={<Icon name={ICONS[n.kind]} size={14} />}
          meta={n.file && marks?.[n.file]
            ? <span data-file-mark={marks[n.file]} className={marks[n.file] === "new" ? "text-success" : "text-info"}>{marks[n.file]}</span>
            : n.hint}
          selected={picked}
          expand={kids?.length && !isNone ? { expanded: open, onToggle: () => toggle(n.id) } : undefined}
          buttonProps={fullNames ? { title: n.label, ...(isNone ? { disabled: true } : {}) } : isNone ? { disabled: true } : undefined}
          onSelect={isNone ? undefined : () => {
            if (kids?.length && (n.kind === "branch" || n.kind === "app" || ONLY_OPENS.has(n.kind))) toggle(n.id);
            if (ONLY_OPENS.has(n.kind)) return;
            onPick({ object: n.object ?? null, tab: n.tab ?? null, reveal: n.reveal, page: n.page, file: n.file, part: n.part });
          }}
        />
        {kids?.length && open ? kids.map((k) => row(k, depth + 1)) : null}
      </div>
    );
  };

  return (
    <nav aria-label="Explorer" className="py-1">
      {nodes ? nodes.map((n) => row(n, 0)) : row(outline.root as OutlineNode, 0)}
    </nav>
  );
}
