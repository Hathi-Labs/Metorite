"use client";

/**
 * ViewChips — row 1 of a list toolbar: which view am I looking at
 * (WS-53 CRM-U8).
 *
 * One strip of chips: the default view ("All deals"), the member's private
 * views, then the shared views. After them, the one save control that
 * `dirtyState` allows: "+ Save view", or "Update view" and "Reset". The app
 * puts its own controls at the right end through `trailing`.
 *
 * A chip is the house `Button`. A right click on a chip you may change, and the
 * "View options" button that sits after the strip, open one menu: Rename,
 * Share or Make private (admin), and Delete. Delete asks first. Rename and
 * Save open a small dialog, so a click away cannot lose a name.
 *
 * With `shareNote`, a share asks first: the Save dialog shows the note under its share box, and
 * "Share with everyone" opens a confirm that holds the note (STU-AF-10b-2). Without it, a share
 * acts at once, as the CRM does.
 *
 * `counts` puts a number after a chip: the records that its view lists
 * (CRM-UI-3). While the value is null (pending or failed), the chip shows no
 * number. It keeps the width of its last number, or of "0", hidden. So a chip
 * does not move when its count comes again, and the pill keeps its normal
 * gaps. A chip that the map does not hold keeps no room. With no `counts`,
 * the chips draw as before.
 *
 * It is generic on purpose. An app passes its default label, its views, and
 * the callbacks. It owns no fetch and no table. The CRM is the first user.
 * Projects (`pm_views`) is the next one: it passes the same props and adds no
 * second strip. Fence: `src/lib/savedViews/index.test.ts` for the rules, and
 * `src/app/crm/components/crmU8.test.ts` for the markup.
 */

import { useRef, useState, type ReactNode } from "react";

import { themedIcon } from "@/components/Icon";

import { ContextMenu, type CtxItem } from "@/components/ContextMenu";
import ScrollStrip from "@/components/ScrollStrip";
import Button from "@/components/ui/Button";
import Checkbox from "@/components/ui/Checkbox";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import type { ChipCount } from "@/lib/savedViews/counts";
import {
  canEditView,
  chipList,
  viewById,
  type DirtyState,
  type SavedView,
} from "@/lib/savedViews";

export type ViewChipsProps<V extends SavedView> = {
  /** The words of the default view, such as "All deals". */
  allLabel: string;
  views: readonly V[];
  /** The id of the view in effect, or null. */
  activeId: string | null;
  /** False when the list holds a filter that no chip shows, so the default chip is not active either. */
  allActive?: boolean;
  dirty: DirtyState;
  isAdmin: boolean;
  /** The member's email, for the order. Optional: `mine` decides first. */
  me?: string | null;
  busy?: boolean;
  /** Open a view, or the default view with null. */
  onSelect: (view: V | null) => void;
  onSave: (name: string, shared: boolean) => Promise<void>;
  onUpdate: () => Promise<void>;
  onReset: () => void;
  onRename: (view: V, name: string) => Promise<void>;
  onShare: (view: V) => Promise<void>;
  onDelete: (view: V) => Promise<void>;
  deleteCopy: (view: V) => { title: string; body: string };
  /** The controls at the right end: layout, options, columns, export. */
  trailing?: ReactNode;
  /** Names the strip for a screen reader. */
  stripLabel?: string;
  /** A warning that a share shows first. Absent: a share acts at once. */
  shareNote?: string;
  /** What one view is called in the controls: "Save view". The CRM Funnel saves a "funnel". */
  noun?: string;
  /** The guide may ring "Save view": the CRM sets it (GD-10b-2). Absent: no anchor. */
  guideSave?: boolean;
  /** Put the save controls after the strip, so a long row of chips never hides them. Absent: in the strip. */
  controlsOutside?: boolean;
  /**
   * The chips that can have a count, by view id (null: the default view).
   * `value` is the count, or null while there is none to show.
   */
  counts?: ReadonlyMap<string | null, ChipCount>;
};

type Menu = { id: string; x: number; y: number; keyboard: boolean };

/**
 * What the share item of the chip menu does. `none`: no item (not an admin). `ask`: a confirm with
 * the note first. `now`: at once. Only a share asks. A "Make private" takes the name away from
 * the other members, so it acts at once.
 */
export function shareAction(
  view: { shared: boolean },
  isAdmin: boolean,
  shareNote?: string,
): "none" | "ask" | "now" {
  if (!isAdmin) return "none";
  return shareNote && !view.shared ? "ask" : "now";
}

/**
 * The slot of a chip's count (CRM-UI-3), in tabular digits. It has the width
 * of its number, so the pill keeps the gap of the button and no hole.
 */
export const COUNT_SLOT = "text-[11px] tabular-nums text-muted-foreground";

/** "funnel" as "Funnel". */
const capital = (word: string) => word.charAt(0).toUpperCase() + word.slice(1);

/** A count with a comma for each thousand. */
const grouped = (n: number) => n.toLocaleString("en-US");

/** The number of one chip. A null value keeps the room of `room`, hidden. */
function CountSlot({ count }: { count: ChipCount }) {
  return (
    <span className={COUNT_SLOT} data-testid="view-count">
      {count.value !== null ? (
        grouped(count.value)
      ) : (
        <span className="invisible" aria-hidden="true">
          {grouped(count.room)}
        </span>
      )}
    </span>
  );
}

export default function ViewChips<V extends SavedView>({
  allLabel,
  views,
  activeId,
  allActive = true,
  dirty,
  isAdmin,
  me = null,
  busy = false,
  onSelect,
  onSave,
  onUpdate,
  onReset,
  onRename,
  onShare,
  onDelete,
  deleteCopy,
  trailing,
  stripLabel = "Views",
  shareNote,
  noun = "view",
  guideSave = false,
  controlsOutside = false,
  counts,
}: ViewChipsProps<V>) {
  const chips = chipList(allLabel, views, activeId, me, allActive);
  const active = viewById(views, activeId);
  const [menu, setMenu] = useState<Menu | null>(null);
  const [renaming, setRenaming] = useState<V | null>(null);
  const [deleting, setDeleting] = useState<V | null>(null);
  const [sharing, setSharing] = useState<V | null>(null);
  const optionsSlot = useRef<HTMLSpanElement | null>(null);

  const byId = (id: string) => views.find((v) => v.id === id) ?? null;

  function menuItems(view: V): CtxItem[] {
    const items: CtxItem[] = [
      {
        kind: "item",
        label: "Rename",
        icon: themedIcon("Pencil"),
        onSelect: () => setRenaming(view),
      },
    ];
    const share = shareAction(view, isAdmin, shareNote);
    if (share !== "none") {
      items.push({
        kind: "item",
        label: view.shared ? "Make private" : "Share with everyone",
        icon: themedIcon(view.shared ? "Lock" : "Users"),
        onSelect: () => (share === "ask" ? setSharing(view) : void onShare(view)),
      });
    }
    items.push({ kind: "sep" });
    items.push({
      kind: "item",
      label: "Delete",
      icon: themedIcon("Trash2"),
      danger: true,
      onSelect: () => setDeleting(view),
    });
    return items;
  }

  const menuView = menu ? byId(menu.id) : null;

  const saveControls = (
    <>
      {dirty === "unsaved" ? (
        <SaveButton isAdmin={isAdmin} busy={busy} onSave={onSave} shareNote={shareNote} noun={noun} guide={guideSave} />
      ) : null}
      {dirty === "changed" && active ? (
        <>
          {canEditView(active, isAdmin) ? (
            <Button
              size="sm"
              icon="Save"
              className="shrink-0 whitespace-nowrap"
              loading={busy}
              title={`${active.name} has unsaved changes`}
              onClick={() => void onUpdate()}
            >
              Update {noun}
            </Button>
          ) : null}
          <Button
            variant="ghost"
            size="sm"
            icon="RotateCcw"
            className="shrink-0 whitespace-nowrap"
            onClick={onReset}
          >
            Reset
          </Button>
        </>
      ) : null}
    </>
  );

  return (
    <div
      className="flex shrink-0 items-center gap-2 border-b border-border px-3 py-1.5 sm:px-4"
      data-testid="crm-view-chips"
    >
      {/* One strip holds the chips AND the dirty controls, so a narrow pane
          gives the strip its whole width and a phone scrolls to "Save view"
          instead of cutting the first chip. */}
      <div className="min-w-0 flex-1">
        <ScrollStrip
          label={stripLabel}
          revealKey={activeId ?? ""}
          className="gap-1"
        >
          {chips.map((chip) => (
            <Button
              key={chip.id ?? "__all"}
              variant="ghost"
              size="sm"
              className="shrink-0 whitespace-nowrap"
              selected={chip.active}
              icon={chip.shared ? "Users" : undefined}
              title={chip.shared ? `${chip.label} (shared)` : undefined}
              onClick={() => onSelect(chip.id ? byId(chip.id) : null)}
              onContextMenu={(e) => {
                if (!chip.id) return;
                const view = byId(chip.id);
                if (!view || !canEditView(view, isAdmin)) return;
                e.preventDefault();
                setMenu({
                  id: view.id,
                  x: e.clientX,
                  y: e.clientY,
                  keyboard: false,
                });
              }}
            >
              {chip.label}
              {counts?.has(chip.id) ? <CountSlot count={counts.get(chip.id)!} /> : null}
            </Button>
          ))}
          {active && canEditView(active, isAdmin) ? (
            <span ref={optionsSlot} className="inline-flex shrink-0">
              <Button
                variant="ghost"
                size="icon-xs"
                icon="MoreHorizontal"
                aria-label={`${capital(noun)} options for ${active.name}`}
                aria-haspopup="menu"
                onClick={(e) => {
                  const r = e.currentTarget.getBoundingClientRect();
                  setMenu({
                    id: active.id,
                    x: r.left,
                    y: r.bottom + 2,
                    keyboard: true,
                  });
                }}
              />
            </span>
          ) : null}
          {controlsOutside ? null : saveControls}
        </ScrollStrip>
      </div>
      {controlsOutside ? <div className="flex shrink-0 items-center gap-1">{saveControls}</div> : null}
      {trailing ? (
        <div className="flex shrink-0 items-center gap-1">{trailing}</div>
      ) : null}

      {menu && menuView ? (
        <ContextMenu
          x={menu.x}
          y={menu.y}
          items={menuItems(menuView)}
          autoFocus={menu.keyboard}
          onClose={() => {
            setMenu(null);
            if (menu.keyboard)
              optionsSlot.current?.querySelector("button")?.focus();
          }}
        />
      ) : null}

      <RenameDialog
        view={renaming}
        noun={noun}
        onClose={() => setRenaming(null)}
        onRename={async (name) => {
          if (renaming) await onRename(renaming, name);
          setRenaming(null);
        }}
      />

      {sharing && shareNote ? (
        <ConfirmDialog
          open
          title={`Share “${sharing.name}”?`}
          body={shareNote}
          confirmLabel={`Share ${noun}`}
          confirmVariant="primary"
          icon="Users"
          busy={busy}
          onCancel={() => setSharing(null)}
          onConfirm={async () => {
            const view = sharing;
            await onShare(view);
            setSharing(null);
          }}
        />
      ) : null}

      {deleting ? (
        <ConfirmDialog
          open
          title={deleteCopy(deleting).title}
          body={deleteCopy(deleting).body}
          confirmLabel={`Delete ${noun}`}
          busy={busy}
          onCancel={() => setDeleting(null)}
          onConfirm={async () => {
            const gone = deleting;
            await onDelete(gone);
            setDeleting(null);
          }}
        />
      ) : null}
    </div>
  );
}

/** "+ Save view" and the small dialog that names the new view. */
function SaveButton({
  isAdmin,
  busy,
  onSave,
  shareNote,
  noun,
  guide = false,
}: {
  isAdmin: boolean;
  busy: boolean;
  onSave: (name: string, shared: boolean) => Promise<void>;
  shareNote?: string;
  noun: string;
  guide?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [share, setShare] = useState(false);
  const [working, setWorking] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return;
    setWorking(true);
    try {
      await onSave(trimmed, isAdmin && share);
      setName("");
      setShare(false);
      setOpen(false);
    } finally {
      setWorking(false);
    }
  }

  const trigger = (
    <Button
      variant="ghost"
      size="sm"
      icon="Plus"
      className="shrink-0 whitespace-nowrap"
      onClick={() => setOpen(true)}
    >
      Save {noun}
    </Button>
  );

  return (
    <>
      {guide ? (
        <span data-guide="crm.save-view" className="inline-flex shrink-0">
          {trigger}
        </span>
      ) : (
        trigger
      )}
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title={`Save ${noun}`}
        icon="Bookmark"
        size="sm"
      >
        <form className="flex flex-col gap-3 p-4" onSubmit={submit}>
          <Input
            autoFocus
            inputSize="sm"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder={`${capital(noun)} name`}
            aria-label={`${capital(noun)} name`}
            maxLength={120}
          />
          {isAdmin ? (
            <label className="flex items-center gap-2 text-xs text-foreground">
              <Checkbox
                checked={share}
                onChange={() => setShare((s) => !s)}
                aria-label="Share with everyone"
              />
              Share with everyone
            </label>
          ) : null}
          {isAdmin && share && shareNote ? (
            <p role="note" className="text-xs text-muted-foreground">
              {shareNote}
            </p>
          ) : null}
          <div className="flex justify-end gap-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => setOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              size="sm"
              loading={working || busy}
              disabled={!name.trim()}
            >
              Save
            </Button>
          </div>
        </form>
      </Modal>
    </>
  );
}

/** The rename dialog. A dialog, not an inline box, so a click away does not lose the name. */
function RenameDialog({
  view,
  noun,
  onClose,
  onRename,
}: {
  view: SavedView | null;
  noun: string;
  onClose: () => void;
  onRename: (name: string) => Promise<void>;
}) {
  const [draft, setDraft] = useState<{ id: string; name: string } | null>(null);
  // Seat the text when a new view opens the dialog. State that follows a prop.
  if (view && draft?.id !== view.id) setDraft({ id: view.id, name: view.name });
  if (!view && draft) setDraft(null);
  const name = draft?.name ?? "";

  return (
    <Modal
      open={view !== null}
      onClose={onClose}
      title={`Rename ${noun}`}
      icon="Pencil"
      size="sm"
    >
      <form
        className="flex flex-col gap-3 p-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) void onRename(name.trim());
        }}
      >
        <Input
          autoFocus
          inputSize="sm"
          value={name}
          onChange={(e) =>
            setDraft((d) => (d ? { ...d, name: e.target.value } : d))
          }
          aria-label={`${capital(noun)} name`}
          maxLength={120}
        />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" size="sm" disabled={!name.trim()}>
            Rename
          </Button>
        </div>
      </form>
    </Modal>
  );
}
