"use client";

/**
 * Projects · the tree sidebar.
 *
 * Departments, projects and subprojects are one self-FK (D-PM-2), so this is
 * one recursive list rather than three panes — the indentation IS the
 * hierarchy.
 *
 * Rendered twice by the page and identically both times: the collapsible rail
 * on desktop and the shell drawer's sheet on a phone (WS-27ag). The selected
 * row wears the house active token, `bg-primary/10 text-primary` — the same one
 * the sidebar, the tabs and every other nav in the tree use.
 *
 * Every row is a `RailRow` (owner, 2026-10-10). The "···" and the "+" show on
 * hover only, the open-task count shows at rest, and a cut name shows whole
 * in a tip. `components/ui/RailRow.tsx` holds the rules.
 */
import { ContextMenu } from "@/components/ContextMenu";
import Icon, { themedIcon } from "@/components/Icon";
import {
  type NodeProgress,
  openCount,
  showsWheel,
  wheelLabel,
} from "../lib/progressWheel";
import { StateMark, stateMarkIcon } from "./StateMark";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import RailRow from "@/components/ui/RailRow";
import { PROJECT_STATES, projectStateAccent } from "@/lib/statusAccent";
import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react";

import type { ProjectRow } from "../lib/api";
import { type ProjectMenuHandlers, projectMenuItems } from "../lib/projectMenu";
import { accentForSlot } from "@/lib/categorical";
import { openFolds, toggleFold, useFoldOpen } from "../lib/treeFold";
import { type DropNode, type TreeDropTarget, planTreeDrop } from "../lib/treeDrop";

import {
  childCreationOptions,
  effectiveState,
  hasRunState,
  LEVEL_ICONS,
  type ChildOption,
  type NodeKind,
  type NodeLevel,
  nodeKind,
  nodeLevel,
  pathTo,
  spaceMarker,
} from "../lib/tree";

/**
 * The run-state indicator (WS-27bg, owner-directed: *"each project should show
 * one colored indicator in front of it"*).
 *
 * It REPLACES the generic folder glyph rather than sitting beside it. In a tree
 * where every row is a project, "this is a project" is not information — the
 * icon slot was carrying none, and the state is the fact worth the space.
 *
 * Hue AND glyph, never hue alone (D-PM-27): amber and green are the pair most
 * commonly confused, and this is a dense list read at a glance.
 *
 * An INHERITED state draws at lower emphasis and says so in its tooltip. A node
 * paused because somebody paused *it* and a node paused because its department
 * is paused are different facts; a reader who cannot tell them apart goes
 * looking for the pause on the wrong row.
 */
function StateDot({
  state,
  inherited,
  projectName,
  level,
  progress,
}: {
  state: string;
  inherited: boolean;
  projectName: string;
  /** 'project' or 'subproject' — the two levels that own a run state. */
  level: NodeLevel;
  /** The subtree roll-up `GET /projects/tree` now carries. */
  progress: NodeProgress;
}) {
  const accent = projectStateAccent(state);
  const label = PROJECT_STATES[state]?.label ?? state;
  // A subproject draws the same mark one step smaller. Indentation alone
  // stops being readable once a folder sits between the two (owner
  // directive 2026-08-31), and the STATE must stay the information — so the
  // level changes the size, never the hue.
  //
  // ⚠️ One step up from 14/12 px, 2026-09-23. The mark family draws every
  // state on one heavy ring, and at 14px a pause or a stop left too small a
  // hole to read. The folder glyph and the draft row's glyph moved to 16px in
  // the same change (`MARKER_SIZE`), or a folder beside a project at one depth
  // would start its label 2px to the left of the project's.
  const size = level === "subproject" ? "h-3.5 w-3.5" : MARKER_SIZE;

  // ⚠️ **A LIVE project draws a completion wheel.** Owner directive
  // 2026-09-23. Every live project, including one with no tasks — it draws an
  // empty ring. See `showsWheel`.
  //
  // ⚠️ **Every other state draws the SAME ring with a different inside**
  // (owner directive 2026-09-23: *"continuity of iconography and everything
  // looks like it has the same weight"*). They used to be Lucide glyphs at a
  // thin stroke beside a heavy wheel. Shape still differs per state, so
  // D-PM-27 holds: hue AND glyph, never hue alone. `lib/stateMark.ts` owns
  // the shapes.
  const live = showsWheel(state, progress);
  const name = live
    ? wheelLabel(level, projectName, progress)
    : `${level}, ${label} — ${projectName}.`;
  return (
    <StateMark
      state={state}
      progress={live ? progress : undefined}
      className={`${size} shrink-0 ${accent.text}`}
      // ⚠️ `dim`, not `opacity-50` in `className`. The class would land on the
      // wrapper span, and `opacity` does not inherit, so anything that reads
      // the svg's own computed opacity (e2e/project-state.spec.ts does) sees
      // 1 on a row that is visibly dimmed.
      dim={inherited}
      // ⚠️ Lower-case "inherited", as the Lucide path said it before. The
      // browser spec matches the word case-sensitively, and a screen reader
      // gains nothing from a capital in the middle of one sentence.
      label={inherited ? `${name} (inherited from a parent project)` : name}
    />
  );
}

/**
 * The marker size for a project row, a folder row and a draft row. One value,
 * so the three start their labels at the same x at one depth. A space marker
 * draws at the same 16px by its own class.
 */
const MARKER_SIZE = "h-4 w-4";

/**
 * The marker for a node that is NOT a project or subproject — a space or a
 * folder (owner directive 2026-08-31: *"I cannot tell any difference
 * between a project, a space, a folder or a subproject"*).
 *
 * The four levels now read apart at a glance, and each marker carries the
 * fact its level actually has:
 *
 *   • **space** — its own icon, in its own ramp slot. A space is a place,
 *     and a place is recognised by its sign. Larger, because it is the row
 *     you scan the sidebar for.
 *   • **folder** — a folder glyph, muted. Folders are furniture: they group,
 *     they hold no work, they have no state.
 *   • **project / subproject** — `StateDot`, because for a row that DOES
 *     work the run state is the fact worth the slot, not its kind. They part
 *     on indentation and on dot size.
 */
function LevelGlyph({
  level,
  node,
}: {
  level: NodeLevel;
  node: ProjectRow;
}) {
  if (level === "space") {
    const marker = spaceMarker(node);
    return (
      <Icon
        name={marker.icon}
        className={`h-4 w-4 shrink-0 ${accentForSlot(marker.slot).text}`}
        aria-label={`Space — ${node.name}`}
      />
    );
  }
  return (
    <Icon
      name="Folder"
      className={`${MARKER_SIZE} shrink-0 text-muted-foreground`}
      aria-label={`Folder — ${node.name}`}
    />
  );
}

/** What is being created, and where. `parentId: null` = a new space. */
export interface CreatingDraft {
  parentId: string | null;
  kind: NodeKind;
  /** The level's own word — "New subproject", not "New project". */
  label: string;
  /** The level the new node will occupy, for its glyph. */
  level: NodeLevel;
  /** A name that the chat or a link filled in (OB-5). The member checks it and saves it. */
  name?: string;
  /** The chat or a filled link opened the row, with a name or with none (OB-5). */
  suggested?: boolean;
  /** The name of the last create that was sent. The row starts with it when the phone sheet opens again. */
  refused?: string;
  /** Which press opened the row. It is in the key of the row (`draftKey`). */
  opened?: number;
  /** The create of this row runs. The name is fixed until it answers. */
  busy?: boolean;
}

/**
 * A new press of the member's own act starts a new, empty row, so the name of a
 * refused create never stays to be sent again (task 6823). The same link of the
 * chat keeps its row, so an edit of the filled name is not lost.
 */
const draftKey = (d: CreatingDraft) => (d.suggested ? `chat|${d.name ?? ""}` : `own|${d.opened ?? 0}`);

/**
 * The row a node is being named ON, at the position it will occupy.
 *
 * ⚠️ **In place, never above the tree.** The field used to sit at the top of
 * the sidebar, detached from the row it belonged to: you clicked + on
 * "Firmware" and a box appeared four rows away saying "New folder in
 * Firmware", so the app had to NAME the parent because the position could
 * no longer show it. Owner, 2026-08-31: *"why do I need to go up and have
 * another space where we are setting up the name?"*
 *
 * The platform answer is Finder's, and Xcode's, and every tree that gets
 * this right: the new item appears where it will live, already selected,
 * and you type over it. The indentation states the parent, so no sentence
 * has to. Enter commits, Escape cancels, and blurring with a name commits
 * — Finder's exact contract.
 */
function DraftRow({
  draft,
  depth,
  onCommit,
  onCancel,
}: {
  draft: CreatingDraft;
  depth: number;
  onCommit: (name: string) => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState(draft.refused ?? draft.name ?? "");
  // One commit path for Enter and for blur, so the two cannot diverge.
  const commit = () => {
    const trimmed = name.trim();
    if (trimmed) onCommit(trimmed);
    else onCancel();
  };
  // Leaving a name that was sent and refused is no second try (task 6823). Enter is.
  const leave = () => {
    if (!name.trim() || name.trim() !== draft.refused) commit();
  };
  // OB-5: what the chat opens is a suggestion, never an act (navigation_shell.md
  // §6.4 rule 2). The row can open while the member types in the chat, so it takes
  // no focus, and leaving the field saves nothing, edited or not. Save and Enter do.
  const filled = Boolean(draft.suggested);
  return (
    <li>
      <RailRow
        label={draft.label}
        depth={depth}
        guides
        tree
        editor={
        <form
          className="flex min-w-0 flex-1 items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            commit();
          }}
        >
          <Icon
            name={LEVEL_ICONS[draft.level]}
            className={`${MARKER_SIZE} shrink-0 text-muted-foreground`}
          />
          <Input
            autoFocus={!filled}
            readOnly={draft.busy}
            aria-busy={draft.busy || undefined}
            inputSize="sm"
            value={name}
            // The placeholder is the level's word ALONE. It does not name
            // the parent, because the row's indentation already does — and
            // a label that restates the position is the tell that the
            // position stopped being visible.
            placeholder={draft.label}
            aria-label={draft.label}
            className="min-w-0 flex-1"
            onChange={(e) => setName(e.target.value)}
            onBlur={filled ? undefined : leave}
            onKeyDown={(e) => {
              if (e.key !== "Escape") return;
              // The substrate binds Escape on `document`, above React's
              // root — an unstopped key would also dismiss the drawer this
              // tree is drawn inside on a phone. Same rule the rename
              // field records.
              e.stopPropagation();
              onCancel();
            }}
          />
        </form>
        }
      />
      {/* The rail is narrow, so a long name shows in full below its field: the
          member checks all of a name that they did not type. */}
      {filled && name.length > 20 ? (
        <p className="px-3 pt-1 text-xs break-words text-foreground">{name}</p>
      ) : null}
      {draft.busy && !filled ? (
        <p role="status" className="px-3 py-1 text-xs text-muted-foreground">Saving…</p>
      ) : null}
      {filled ? (
        <div className="flex items-center gap-1.5 px-3 py-1 text-xs text-muted-foreground">
          <Icon name="Sparkles" size={13} className="shrink-0 text-primary" />
          <span className="min-w-0 flex-1">{draft.busy ? "Saving…" : draft.name ? "Filled by AI" : "Opened by AI"}</span>
          <Button variant="ghost" size="icon-xs" icon="Check" onClick={commit} disabled={!name.trim() || draft.busy} aria-label={`Save ${draft.label.toLowerCase()}`} />
          <Button variant="ghost" size="icon-xs" icon="X" onClick={onCancel} disabled={draft.busy} aria-label={`Cancel ${draft.label.toLowerCase()}`} />
        </div>
      ) : null}
    </li>
  );
}

interface Props {
  roots: ProjectRow[];
  selectedId: string | null;
  onSelect: (project: ProjectRow) => void;
  /**
   * Start creating a child under this node. What each row offers comes from
   * `childCreationOptions` — the grammar's UI half (migration 193).
   *
   * The whole OPTION travels, not just its kind: the option carries the
   * word for the LEVEL ("New subproject"), and the kind alone cannot
   * reconstruct it — a project and a subproject are both `kind: "project"`.
   * Passing only the kind is why the create form used to say "New project"
   * while creating a subproject inside a folder.
   *
   * Omitted = read-only tree.
   */
  onAddChild?: (parent: ProjectRow, option: ChildOption) => void;
  /** Open Space Settings for a space (migration 194). */
  onOpenSettings?: (space: ProjectRow) => void;
  /** WS-27bk §9.12.4 — open the "Move to…" picker for a row. */
  onMove?: (node: ProjectRow) => void;
  /**
   * WS-27bk §9.12.4 slice 2 — a completed drag. Absent makes the tree
   * read-only for dragging, and no row becomes draggable.
   */
  onDropNode?: DropNode;
  /** The line of an empty tree, when the caller knows a better next step. */
  emptyText?: string;
  /** The node being named, drawn in place. Null = nothing is being created. */
  creating?: CreatingDraft | null;
  onCommitCreate?: (name: string) => void;
  onCancelCreate?: () => void;
  /** WS-27bg — right-click actions. Omitted = a read-only tree, no menu. */
  actions?: ProjectMenuHandlers;
  /**
   * The four ROOT-scoped screens, offered on a space row only.
   *
   * Each is optional and an absent one drops its entry, so the page decides
   * what the tree can reach rather than the tree deciding what the page must
   * implement. They travel by context rather than by prop for the reason the
   * drag does — see `TreeManage` below.
   */
  onManageStatuses?: (space: ProjectRow) => void;
  onManageFields?: (space: ProjectRow) => void;
  onManageTags?: (space: ProjectRow) => void;
  onManageLifecycle?: (space: ProjectRow) => void;
  /** WS-39 SP-3a — "How this team works", on the row it opened from. */
  onWorkStyle?: (node: ProjectRow) => void;
  /**
   * Project generations above a ROOT row. Absent = 0, which is right for the
   * live tree. The Archived section lists heads that sit deeper in the full
   * tree, so the level of a filed project (and its menu) comes from here.
   */
  rootParentGen?: (node: ProjectRow) => number;
}

/**
 * ── The space screens, as context (owner directive 2026-09-06) ─────────────
 *
 * The same reasoning `TreeDrag` records, for the same reason: `Node` is
 * recursive, and threading four more handlers through it would add four lines
 * to three places and put page-level state into the shape of the tree. These
 * four are not tree-shaped either — every one of them acts on the ONE row its
 * menu opened from, wherever that row sits.
 *
 * An empty object is the read-only default, so every entry drops and the menu
 * is exactly what the surface can do.
 */
interface TreeManageValue {
  onManageStatuses?: (space: ProjectRow) => void;
  onManageFields?: (space: ProjectRow) => void;
  onManageTags?: (space: ProjectRow) => void;
  onManageLifecycle?: (space: ProjectRow) => void;
  onWorkStyle?: (node: ProjectRow) => void;
}

const TreeManage = createContext<TreeManageValue>({});

/**
 * ── The drag, as context (WS-27bk §9.12.4 slice 2) ─────────────────────────
 *
 * A context rather than props, because `Node` is recursive and a drag concerns
 * every row at once. Threading four more props through the recursion would put
 * the drag's state in the shape of the tree, and the drag is not tree-shaped —
 * exactly one row is being dragged and exactly one target is lit, wherever
 * they sit.
 *
 * ⚠️ **The planner decides, and it lives in `lib/treeDrop.ts`.** Nothing here
 * works out where a node lands, whether a target is legal, or what position to
 * write. This file turns mouse coordinates into a `TreeDropTarget` and draws
 * the answer. That split is what lets the hard part be tested without a DOM.
 */
interface TreeDragValue {
  roots: readonly ProjectRow[];
  draggingId: string | null;
  over: TreeDropTarget | null;
  begin: (id: string) => void;
  hover: (target: TreeDropTarget | null) => void;
  drop: (target: TreeDropTarget) => void;
  end: () => void;
}

const TreeDrag = createContext<TreeDragValue | null>(null);

/**
 * Which third of a row the cursor is in.
 *
 * ⚠️ **The middle band is the BIGGEST**, and deliberately. Re-parenting is the
 * act people mean most often, and the two reorder bands only have to be wide
 * enough to aim at. Equal thirds make "into this folder" the hardest of the
 * three gestures to hit, which is backwards.
 */
export function dropZoneAt(offsetY: number, height: number): "before" | "into" | "after" {
  if (height <= 0) return "into";
  const edge = height * 0.25;
  if (offsetY < edge) return "before";
  if (offsetY > height - edge) return "after";
  return "into";
}

/** The target a zone means, for a row at `index` under `parentId`. */
export function targetFor(
  zone: "before" | "into" | "after",
  node: { id: string },
  parentId: string | null,
  index: number,
): TreeDropTarget {
  if (zone === "into") return { kind: "onto", nodeId: node.id };
  return {
    kind: "between",
    parentId,
    index: zone === "before" ? index : index + 1,
  };
}

function Node({
  node,
  depth,
  parentGen,
  parentId,
  index,
  selectedId,
  onSelect,
  onAddChild,
  onOpenSettings,
  onMove,
  creating,
  onCommitCreate,
  onCancelCreate,
  inheritedState,
  actions,
}: {
  node: ProjectRow;
  depth: number;
  /**
   * PROJECT generations above this node (folders count nothing): 0 at a
   * root, so a space is generation 1, a project 2, a subproject 3 — the
   * numbers `childCreationOptions` keys on.
   */
  parentGen: number;
  /** This row's parent, and its slot among its siblings. The drag needs both. */
  parentId: string | null;
  index: number;
  selectedId: string | null;
  onSelect: (project: ProjectRow) => void;
  onAddChild?: (parent: ProjectRow, option: ChildOption) => void;
  onOpenSettings?: (space: ProjectRow) => void;
  /** WS-27bk §9.12.4 — open the "Move to…" picker for a row. */
  onMove?: (node: ProjectRow) => void;
  /**
   * WS-27bk §9.12.4 slice 2 — a completed drag. Absent makes the tree
   * read-only for dragging, and no row becomes draggable.
   */
  onDropNode?: DropNode;
  creating?: CreatingDraft | null;
  onCommitCreate?: (name: string) => void;
  onCancelCreate?: () => void;
  /** The effective state of this node's PARENT; absent at a root. */
  inheritedState?: string | null;
  /** Omitted = a read-only tree, and no menu is offered at all. */
  actions?: ProjectMenuHandlers;
}) {
  // The fold lives in `treeFold`, not here: a row's own state forgot itself
  // on every re-mount and opened every space (owner, 2026-10-10).
  const open = useFoldOpen(node.id);
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null);
  const [addMenu, setAddMenu] = useState<{ x: number; y: number } | null>(null);
  // WS-27bg slice 2 remainder — the rename field, inline on the row.
  //
  // Inline rather than a dialog, and the choice is the TagManager idiom (§9.11
  // `components/TagManager.tsx:155`) rather than a preference: renaming a node
  // in a tree wants the surrounding rows visible, because the name's job is to
  // be distinguishable from its siblings. A modal hides exactly the context
  // that makes a good name obvious.
  const [renaming, setRenaming] = useState(false);
  const [draft, setDraft] = useState(node.name);
  const children = node.children ?? [];
  const isSelected = node.id === selectedId;
  const kind = nodeKind(node);
  const gen = kind === "folder" ? parentGen : parentGen + 1;
  const level = nodeLevel(kind, gen);
  // Derived on the way down, never written (D-PM-26): this node's effective
  // state is what its own column says OR the more restrictive thing an
  // ancestor says, and the same value is what its children inherit. A FOLDER
  // is transparent here too: its own `status` column is meaningless
  // (migration 193), so the ancestor state passes straight through it.
  // A space and a folder have no run state of their own (owner directive
  // 2026-08-31 / migration 194), so the ancestor's state passes straight
  // through them to the projects below.
  const run = hasRunState(level)
    ? effectiveState(node, inheritedState)
    : { state: inheritedState ?? "active", inherited: Boolean(inheritedState) };
  const addOptions = onAddChild
    ? childCreationOptions(kind, gen, Boolean(actions?.onNewFromTemplate))
    : [];
  // Is the row being named a child of THIS node? If so this node opens,
  // whatever its own fold state said — you cannot name what you cannot see.
  const draftHere = creating != null && creating.parentId === node.id;
  const expanded = open || draftHere;

  /**
   * The drag, for THIS row. `null` when the tree is read-only, and then every
   * handler below is `undefined` and the row is not draggable at all.
   */
  const drag = useContext(TreeDrag);
  /** The space-scoped screens this row's menu may open. Empty = none. */
  const manage = useContext(TreeManage);
  const dragging = drag?.draggingId === node.id;
  const over = drag?.over;
  const litInto =
    over?.kind === "onto" && over.nodeId === node.id && !dragging;
  const litBefore =
    over?.kind === "between" &&
    over.parentId === parentId &&
    over.index === index;
  const litAfter =
    over?.kind === "between" &&
    over.parentId === parentId &&
    over.index === index + 1;

  const rowDragProps = drag
    ? {
        draggable: true,
        onDragStart: (event: React.DragEvent) => {
          event.dataTransfer.effectAllowed = "move";
          // Firefox refuses to start a drag with no payload. The id is also
          // the honest thing to carry, although the state below is what the
          // drop reads — dataTransfer is unreadable during dragover.
          event.dataTransfer.setData("text/plain", node.id);
          drag.begin(node.id);
        },
        onDragEnd: () => drag.end(),
        onDragOver: (event: React.DragEvent) => {
          if (!drag.draggingId || drag.draggingId === node.id) return;
          const box = event.currentTarget.getBoundingClientRect();
          const zone = dropZoneAt(event.clientY - box.top, box.height);
          const target = targetFor(zone, node, parentId, index);
          // ⚠️ A target the grammar refuses is NOT a drop target. Skipping
          // `preventDefault` leaves the browser's "no drop" cursor, so the
          // refusal arrives as the pointer rather than as an error later.
          const planned = planTreeDrop(drag.roots, drag.draggingId, target);
          if (planned && "refusal" in planned) {
            drag.hover(null);
            return;
          }
          event.preventDefault();
          event.dataTransfer.dropEffect = "move";
          drag.hover(target);
        },
        onDrop: (event: React.DragEvent) => {
          event.preventDefault();
          if (!drag.draggingId || drag.draggingId === node.id) return;
          const box = event.currentTarget.getBoundingClientRect();
          const zone = dropZoneAt(event.clientY - box.top, box.height);
          drag.drop(targetFor(zone, node, parentId, index));
        },
      }
    : {};

  return (
    <li className="relative">
      {/* The reorder line. Drawn on the row rather than between rows so it
          cannot fall out of step with the list it describes. */}
      {litBefore ? (
        <div className="pointer-events-none absolute left-0 right-0 top-0 h-0.5 bg-primary" />
      ) : null}
      {litAfter ? (
        <div className="pointer-events-none absolute left-0 right-0 bottom-0 h-0.5 bg-primary" />
      ) : null}
      <RailRow
        label={node.name}
        depth={depth}
        guides
        tree
        // A space shows its chevron at rest, so a member sees it holds projects.
        chevronColumn={level === "space"}
        tier={level === "space" ? "group" : "item"}
        selected={isSelected && !litInto}
        onSelect={() => {
          // A pick of a row that holds others opens it, to show them. Here
          // and not on a selection change, so a phone drawer that unmounts
          // on the pick, and a re-pick of the selected row, both open it.
          if (children.length > 0) openFolds([node.id]);
          onSelect(node);
        }}
        // The row's menu is open: keep its controls on screen under it.
        pinned={menu != null || addMenu != null}
        className={`${dragging ? "opacity-40" : ""} ${litInto ? "ring-1 ring-primary" : ""}`}
        rowProps={{
          ...rowDragProps,
          onContextMenu: actions
            ? (e: React.MouseEvent) => {
                e.preventDefault();
                setMenu({ x: e.clientX, y: e.clientY });
              }
            : undefined,
        }}
        // The chevron takes the icon's slot on hover (owner, 2026-10-10,
        // ClickUp's move). `RailRow` keeps it a labelled button at rest.
        expand={
          children.length > 0 || draftHere
            ? { expanded, onToggle: () => toggleFold(node.id) }
            : undefined
        }
        icon={
          hasRunState(level) ? (
            <StateDot
              state={run.state}
              inherited={run.inherited}
              projectName={node.name}
              level={level}
              progress={node}
            />
          ) : (
            <LevelGlyph level={level} node={node} />
          )
        }
        // The open work under this node, from the `/tree` roll-up the row
        // already carries. No count is drawn for an empty subtree, and none
        // for a row from `/nodes`, which carries no roll-up.
        meta={
          openCount(node) ? (
            <>
              {openCount(node)}
              <span className="sr-only"> open tasks</span>
            </>
          ) : null
        }
        editor={
          renaming && actions ? (
            <form
              className="flex min-w-0 flex-1 items-center gap-1.5"
              onSubmit={(e) => {
                e.preventDefault();
                const next = draft.trim();
                // An empty field and an unchanged one are both "never mind",
                // not errors: the row is already named, so there is nothing to
                // report and nothing to write.
                if (next && next !== node.name) actions.onRename(node, next);
                setRenaming(false);
              }}
            >
              {hasRunState(level) ? (
                <StateDot
                  state={run.state}
                  inherited={run.inherited}
                  projectName={node.name}
                  level={level}
                  progress={node}
                />
              ) : (
                <LevelGlyph level={level} node={node} />
              )}
              <Input
                autoFocus
                inputSize="sm"
                value={draft}
                aria-label={`Rename ${node.name}`}
                className="min-w-0 flex-1"
                onChange={(e) => setDraft(e.target.value)}
                // Deliberately NO `onBlur` cancel. Clicking Save blurs the field
                // first, so a blur-cancel closes the form before the click can
                // submit it — the button would be dead and only Enter would
                // work. Escape and Save are the two ways out, both explicit.
                onKeyDown={(e) => {
                  if (e.key !== "Escape") return;
                  // The same rule TagManager records: the substrate binds
                  // Escape on `document`, above React's root container, so an
                  // unstopped key would cancel the rename AND dismiss whatever
                  // surface the tree is drawn inside — the drawer, on a phone.
                  e.stopPropagation();
                  setRenaming(false);
                }}
              />
              <Button type="submit" size="sm">
                Save
              </Button>
            </form>
          ) : undefined
        }
        // On a phone every row shows ONE "···", always, at a 40 px target. It
        // opens the same menu, and that menu already offers the "+" options
        // (`createOptions`). Nothing can hover there, and selecting a row
        // closes the drawer, so a control on the selected row only was a
        // control a phone member reached in three steps (review, 2026-10-10).
        phoneActions={
          actions ? (
            <Button
              variant="ghost"
              size="none"
              radius="keep"
              className="h-10 w-10 rounded"
              icon="MoreHorizontal"
              aria-label={`Actions for ${node.name}`}
              onClick={(e) => {
                const rect = e.currentTarget.getBoundingClientRect();
                setMenu({ x: rect.left, y: rect.bottom + 2 });
              }}
            />
          ) : onAddChild && addOptions.length > 0 ? (
            <Button
              variant="ghost"
              size="none"
              radius="keep"
              className="h-10 w-10 rounded"
              icon="Plus"
              aria-label={`${addOptions[0].label} under ${node.name}`}
              onClick={(e) => {
                if (addOptions.length === 1) {
                  onAddChild(node, addOptions[0]);
                  return;
                }
                const rect = e.currentTarget.getBoundingClientRect();
                setAddMenu({ x: rect.left, y: rect.bottom + 2 });
              }}
            />
          ) : undefined
        }
        actions={
          actions || (onAddChild && addOptions.length > 0) ? (
            <>
              {actions ? (
                // The SAME menu the right-click opens, from a control you can
                // see (owner directive 2026-09-06). A right-click is the fast
                // path for people who already know the menu is there.
                //
                // ⚠️ On hover only since 2026-10-10 (owner, with ClickUp as
                // the reference). It is still reachable without a hover: by
                // keyboard focus in the row, by the right-click and the
                // long-press menu, and on a phone the selected row keeps it
                // on screen (`RailRow`).
                <Button
                  variant="ghost"
                  size="icon-xs"
                  radius="keep"
                  className="rounded"
                  icon="MoreHorizontal"
                  aria-label={`Actions for ${node.name}`}
                  title="Actions"
                  onClick={(e) => {
                    // Anchored under the button rather than at the pointer, so
                    // the menu opens in the same place whichever way you asked.
                    const rect = e.currentTarget.getBoundingClientRect();
                    setMenu({ x: rect.left, y: rect.bottom + 2 });
                  }}
                />
              ) : null}
              {onAddChild && addOptions.length > 0 ? (
                // A child is created HERE rather than from a dialog that asks
                // "which parent?" — the answer is already on screen. One
                // option acts on click; two open a menu; a subproject offers
                // nothing at all, because it is the grammar's floor
                // (migration 193).
                <Button
                  variant="ghost"
                  size="icon-xs"
                  radius="keep"
                  className="rounded"
                  icon="Plus"
                  aria-label={`${addOptions[0].label} under ${node.name}`}
                  title={addOptions.map((o) => o.label).join(" / ")}
                  onClick={(e) => {
                    if (addOptions.length === 1) {
                      onAddChild(node, addOptions[0]);
                      return;
                    }
                    const rect = e.currentTarget.getBoundingClientRect();
                    setAddMenu({ x: rect.left, y: rect.bottom + 2 });
                  }}
                />
              ) : null}
            </>
          ) : undefined
        }
      />
      {addMenu && onAddChild ? (
        <ContextMenu
          x={addMenu.x}
          y={addMenu.y}
          items={addOptions.map((option) => ({
            kind: "item" as const,
            label: option.label,
            icon: themedIcon(
              option.kind === "folder" ? "Folder" : option.template ? "LayoutTemplate" : "Plus"
            ),
            onSelect: () => onAddChild(node, option),
          }))}
          onClose={() => setAddMenu(null)}
        />
      ) : null}
      {menu && actions ? (
        <ContextMenu
          x={menu.x}
          y={menu.y}
          items={projectMenuItems(
            node,
            actions,
            {
              onBeginRename: () => {
                // Seed from the row, not from whatever the last cancelled
                // edit left behind: reopening the field must offer the
                // CURRENT name.
                setDraft(node.name);
                setRenaming(true);
              },
              onOpenSettings: onOpenSettings
                ? () => onOpenSettings(node)
                : undefined,
              onMove: onMove ? () => onMove(node) : undefined,
              // The same options the `+` button reads, so the two cannot
              // offer different children of the same row.
              onCreate: onAddChild
                ? (option) => onAddChild(node, option)
                : undefined,
              createOptions: addOptions,
              onManageStatuses: manage.onManageStatuses
                ? () => manage.onManageStatuses?.(node)
                : undefined,
              onManageFields: manage.onManageFields
                ? () => manage.onManageFields?.(node)
                : undefined,
              onManageTags: manage.onManageTags
                ? () => manage.onManageTags?.(node)
                : undefined,
              onManageLifecycle: manage.onManageLifecycle
                ? () => manage.onManageLifecycle?.(node)
                : undefined,
              onWorkStyle: manage.onWorkStyle
                ? () => manage.onWorkStyle?.(node)
                : undefined,
            },
            level
          ).map((entry) =>
            entry.kind === "item"
              ? {
                  ...entry,
                  // A run-state row draws the SAME mark the tree does: the
                  // picker is where the state is changed, and a picker in one
                  // icon set beside a tree in another is the discontinuity
                  // the mark family removes.
                  icon: entry.runState
                    ? stateMarkIcon(entry.runState)
                    : entry.icon
                      ? themedIcon(entry.icon)
                      : undefined,
                }
              : entry
          )}
          onClose={() => setMenu(null)}
        />
      ) : null}
      {/* Children, plus the draft row when this node is the one being
          added to. `expanded`, not `open`: a collapsed node must open to
          show what you are naming, or the field appears nowhere. */}
      {expanded && (children.length > 0 || draftHere) ? (
        <ul>
          {children.map((child, childIndex) => (
            <Node
              key={child.id}
              node={child}
              depth={depth + 1}
              parentGen={gen}
              parentId={node.id}
              index={childIndex}
              selectedId={selectedId}
              onSelect={onSelect}
              onAddChild={onAddChild}
              onOpenSettings={onOpenSettings}
          onMove={onMove}
              creating={creating}
              onCommitCreate={onCommitCreate}
              onCancelCreate={onCancelCreate}
              inheritedState={run.state}
              actions={actions}
            />
          ))}
          {/* LAST, so the new row lands where a new row lands. */}
          {draftHere && onCommitCreate && onCancelCreate ? (
            <DraftRow
              key={draftKey(creating!)}
              draft={creating!}
              depth={depth + 1}
              onCommit={onCommitCreate}
              onCancel={onCancelCreate}
            />
          ) : null}
        </ul>
      ) : null}
    </li>
  );
}

export function ProjectTree({
  roots,
  selectedId,
  onSelect,
  onAddChild,
  onOpenSettings,
  onMove,
  onDropNode,
  emptyText,
  creating,
  onCommitCreate,
  onCancelCreate,
  actions,
  onManageStatuses,
  onManageFields,
  onManageTags,
  onManageLifecycle,
  onWorkStyle,
  rootParentGen,
}: Props) {
  const draftAtRoot = creating != null && creating.parentId === null;

  // A selected row is never hidden in a closed parent: a deep link to a
  // subproject opens the path to it. The ACTIVE space opens too, so a member
  // sees the projects under it (owner, 2026-12-10, task 5923). It opens once
  // for each time it becomes active: a close by the member wins, and a
  // refetch does not re-open it. Its children may arrive after the page does,
  // so the open waits for them (`pendingSpace`).
  const pendingSpace = useRef<string | null>(null);
  const activeSpace = roots.find((r) => r.id === selectedId);
  const activeKids = activeSpace?.children?.length ?? 0;
  useEffect(() => {
    pendingSpace.current = selectedId ?? null;
    if (!selectedId) return;
    const ids = pathTo(roots, selectedId).slice(0, -1).map((n) => n.id);
    if (ids.length) openFolds(ids);
    // `roots` is read, not watched: a refetch must not re-open what the
    // member closed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);
  useEffect(() => {
    if (!activeSpace || activeKids === 0 || pendingSpace.current !== activeSpace.id) return;
    pendingSpace.current = null;
    openFolds([activeSpace.id]);
  }, [activeSpace, activeKids]);

  /** One object for the whole tree, so a re-render does not re-key every row. */
  const manageValue = useMemo<TreeManageValue>(
    () => ({ onManageStatuses, onManageFields, onManageTags, onManageLifecycle, onWorkStyle }),
    [onManageStatuses, onManageFields, onManageTags, onManageLifecycle, onWorkStyle]
  );

  /**
   * The drag's state, held once for the whole tree.
   *
   * `onDropNode` absent means a read-only tree: no context, so no row is
   * draggable and every handler above is `undefined`. That is the same shape
   * the menu already uses for `actions`.
   */
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [over, setOver] = useState<TreeDropTarget | null>(null);

  const dragValue: TreeDragValue | null = onDropNode
    ? {
        roots,
        draggingId,
        over,
        begin: (id) => {
          setDraggingId(id);
          setOver(null);
        },
        hover: setOver,
        drop: (target) => {
          const moving = draggingId;
          setDraggingId(null);
          setOver(null);
          if (moving) onDropNode(moving, target, roots);
        },
        end: () => {
          setDraggingId(null);
          setOver(null);
        },
      }
    : null;



  // The empty state yields to the draft: a first space being named must not
  // sit under a line telling you to create one.
  if (roots.length === 0 && !draftAtRoot) {
    return (
      <div className="px-2 py-6">
        <p className="text-sm text-muted-foreground">
          {emptyText ?? "No spaces yet. Create one with the + above."}
        </p>
      </div>
    );
  }
  return (
    <TreeDrag.Provider value={dragValue}>
    <TreeManage.Provider value={manageValue}>
    <ul className="space-y-0.5">
      {roots.map((root, rootIndex) => (
        <Node
          key={root.id}
          node={root}
          depth={0}
          parentGen={rootParentGen?.(root) ?? 0}
          parentId={null}
          index={rootIndex}
          selectedId={selectedId}
          onSelect={onSelect}
          onAddChild={onAddChild}
          onOpenSettings={onOpenSettings}
          onMove={onMove}
          creating={creating}
          onCommitCreate={onCommitCreate}
          onCancelCreate={onCancelCreate}
          actions={actions}
        />
      ))}
      {draftAtRoot && onCommitCreate && onCancelCreate ? (
        <DraftRow
          key={draftKey(creating!)}
          draft={creating!}
          depth={0}
          onCommit={onCommitCreate}
          onCancel={onCancelCreate}
        />
      ) : null}
    </ul>
    </TreeManage.Provider>
    </TreeDrag.Provider>
  );
}
