"use client";

/**
 * The member's chats, as Claude Code lists sessions in an editor (D99,
 * owner 2026-10-12): a search, one list newest first with each chat's age,
 * and the archived chats folded under their count. A row opens its chat. On
 * hover a row renames and archives, and an archived row restores or deletes.
 * With the pin switch on (CO-11), a row also pins, and the pinned chats come
 * first under "Pinned". With the topic switch on (CO-2b), the chats of each
 * topic come next, under the name of the topic.
 *
 * One component, in four places: a column of the assistant's full view, a
 * dropdown of its side panel, its whole sheet on a phone, and the chat list
 * of the Artifacts app (slice 6c). A file of its own, so Artifacts can show
 * it without the chat (`seams.test.ts` lets one shell file mount AgentChat).
 *
 * Fence (R7): `chatHistory.test.ts` holds the lists. `sessionPicker.test.ts`
 * holds the owner's acts.
 */

import { useId, useMemo, useState } from "react";

import { ContextMenu, type CtxItem } from "@/components/ContextMenu";
import Icon, { themedIcon } from "@/components/Icon";
import SessionRunDot from "@/components/SessionRunDot";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { useActiveSessions, useNeedsInputIds, useUnreadIds } from "@/hooks/useActiveSessions";
import { confirmDeleteChat } from "@/lib/chatDelete";
import type { ChatSession } from "@/lib/sessions";

import {
  BRIEFS_GROUP,
  type BriefsOpenState,
  foldBriefs,
  groupKey,
  isPinned,
  nextBriefsOpen,
  pickerGroups,
  relativeAge,
  rowKey,
  sessionTitle,
  splitSessions,
} from "./chatHistory";

// ── The session picker ───────────────────────────────────────────────────────

/** The delete question while the artifact registry is off (`lib/chatDelete.ts`). */
const deleteAsk = (title: string) => `Delete "${title}" and its files? This cannot be undone.`;

/**
 * The acts of one row as menu items, for a touch device (task 3566). The same
 * acts, in the same order, under the same guards as the hover strip. Pure, so
 * the set is a test. Delete keeps its confirm.
 */
export function sessionRowMenuItems(a: {
  session: ChatSession;
  title: string;
  onRenameStart: () => void;
  onPin?: (pinned: boolean) => void;
  onArchive?: () => void;
  onRestore?: () => void;
  onRemove?: () => void;
}): CtxItem[] {
  const items: CtxItem[] = [];
  if (a.session.isOwner !== false) {
    items.push({ kind: "item", label: "Rename", icon: themedIcon("Pencil"), onSelect: a.onRenameStart });
  }
  const onPin = a.onPin;
  if (onPin) {
    const pinned = isPinned(a.session);
    items.push({
      kind: "item",
      label: pinned ? "Unpin" : "Pin to the top",
      icon: themedIcon(pinned ? "PinOff" : "Pin"),
      onSelect: () => onPin(!pinned),
    });
  }
  if (a.onArchive) items.push({ kind: "item", label: "Archive", icon: themedIcon("Archive"), onSelect: a.onArchive });
  if (a.onRestore) items.push({ kind: "item", label: "Restore", icon: themedIcon("ArchiveRestore"), onSelect: a.onRestore });
  const onRemove = a.onRemove;
  if (onRemove) {
    items.push({
      kind: "item",
      label: "Delete for good",
      icon: themedIcon("Trash2"),
      danger: true,
      onSelect: () => {
        void confirmDeleteChat(a.session.id, deleteAsk(a.title)).then((yes) => { if (yes) onRemove(); });
      },
    });
  }
  return items;
}

/** One row: the name and its age, and on hover the row's own acts. */
function SessionRow({
  rowId,
  session,
  on,
  now,
  running,
  unread,
  needsInput = false,
  onSelect,
  onRename,
  onPin,
  onArchive,
  onRestore,
  onRemove,
}: {
  /** The DOM id of the row: the chat id, or `recent:<id>` for its copy in Recent. */
  rowId: string;
  session: ChatSession;
  on: boolean;
  now: number;
  running: boolean;
  unread: boolean;
  needsInput?: boolean;
  onSelect: () => void;
  onRename: (title: string) => void;
  /** CO-11: pin or unpin the chat for this member. Absent: no pin act. */
  onPin?: (pinned: boolean) => void;
  onArchive?: () => void;
  onRestore?: () => void;
  onRemove?: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [menuAt, setMenuAt] = useState<{ x: number; y: number } | null>(null);
  const title = sessionTitle(session);
  // Rename is the owner's. Archive, restore and delete come as props.
  const hasActions = session.isOwner !== false || Boolean(onArchive || onRestore || onRemove || onPin);
  if (editing) {
    return (
      <li className="px-1 py-0.5">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            onRename(draft);
            setEditing(false);
          }}
        >
          <Input
            autoFocus
            inputSize="md"
            value={draft}
            maxLength={120}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={() => {
              onRename(draft);
              setEditing(false);
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                setEditing(false);
              }
            }}
            aria-label="Chat name"
          />
        </form>
      </li>
    );
  }
  return (
    <li
      className={`group relative flex items-center rounded-md glass:rounded-[10px] ${
        on ? "bg-primary/10 glass:bg-sidebar-accent" : "hover:bg-secondary has-[:focus-visible]:bg-secondary"
      }`}
      data-session-row={rowId}
      data-has-actions={hasActions ? "" : undefined}
    >
      <Button
        variant="ghost"
        size="none"
        layout="flex items-center"
        onClick={onSelect}
        aria-current={on ? "true" : undefined}
        className={`min-w-0 flex-1 gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-transparent! glass:rounded-[10px] glass:px-3 glass:py-2 glass:text-label ${
          on ? "text-primary glass:text-foreground" : ""
        }`}
      >
        {/* A dot only when it says something: a live run or an unread
            reply (CO-0). A grey dot on every row said nothing. */}
        <span className={`min-w-0 flex-1 truncate ${on ? "font-medium" : ""}`}>{title}</span>
        {/* The dot and the age give their place to the row's acts on hover
            and on keyboard focus (`rail-row-meta`), so nothing is covered. */}
        <span className="rail-row-meta flex shrink-0 items-center gap-2">
          <SessionRunDot running={running} unread={unread} needsInput={needsInput} />
          <span className="text-[11px] text-muted-foreground glass:text-caption">
            {relativeAge(session.updatedAt, now)}
          </span>
        </span>
      </Button>
      {/* The acts are IN the row, after the title, and take no width at rest
          (`rail-row-actions`). On hover the title gives up exactly their
          width, for two icons or for more. Add an act as one more Button
          here, never an offset. Fence: `sessionPickerStrip.test.ts`. */}
      <span
        data-session-acts=""
        className={`reveal-on-hover rail-row-actions flex shrink-0 items-center gap-0.5 pointer-coarse:hidden ${hasActions ? "" : "hidden"}`}
      >
        {/* A room's name is its owner's to change: every member sees it. */}
        {session.isOwner !== false ? (
          <Button
            variant="ghost"
            size="icon-xs"
            icon="Pencil"
            aria-label={`Rename ${title}`}
            title="Rename"
            onClick={() => {
              setDraft(title === "New chat" ? "" : title);
              setEditing(true);
            }}
          />
        ) : null}
        {/* A pin is the member's own (CO-11), so each member who can read
            the chat sees the act, a room's guest too. */}
        {onPin ? (
          isPinned(session) ? (
            <Button variant="ghost" size="icon-xs" icon="PinOff" aria-label={`Unpin ${title}`} title="Unpin" onClick={() => onPin(false)} />
          ) : (
            <Button variant="ghost" size="icon-xs" icon="Pin" aria-label={`Pin ${title}`} title="Pin to the top" onClick={() => onPin(true)} />
          )
        ) : null}
        {onArchive ? (
          <Button variant="ghost" size="icon-xs" icon="Archive" aria-label={`Archive ${title}`} title="Archive" onClick={onArchive} />
        ) : null}
        {onRestore ? (
          <Button variant="ghost" size="icon-xs" icon="ArchiveRestore" aria-label={`Restore ${title}`} title="Restore" onClick={onRestore} />
        ) : null}
        {onRemove ? (
          <Button
            variant="ghost"
            size="icon-xs"
            icon="Trash2"
            aria-label={`Delete ${title}`}
            title="Delete for good"
            onClick={() => {
              void confirmDeleteChat(session.id, deleteAsk(title)).then((yes) => { if (yes) onRemove(); });
            }}
          />
        ) : null}
      </span>
      {/* Touch (task 3566): nothing hovers, so the strip above gives way to ONE
          "More actions" button that opens the same acts in the shared menu.
          `pointer-coarse` is the shared variant, so a desktop draws no button. */}
      {hasActions ? (
        <span data-session-more="" className="hidden shrink-0 items-center pointer-coarse:flex">
          <Button
            variant="ghost"
            size="icon-xs"
            icon="MoreHorizontal"
            aria-label={`More actions for ${title}`}
            aria-haspopup="menu"
            aria-expanded={menuAt !== null}
            onClick={(e) => {
              e.stopPropagation();
              const r = e.currentTarget.getBoundingClientRect();
              setMenuAt({ x: Math.max(4, r.right - 200), y: r.bottom + 4 });
            }}
          />
        </span>
      ) : null}
      {menuAt ? (
        <ContextMenu
          x={menuAt.x}
          y={menuAt.y}
          autoFocus
          items={sessionRowMenuItems({
            session,
            title,
            onRenameStart: () => {
              setDraft(title === "New chat" ? "" : title);
              setEditing(true);
            },
            onPin,
            onArchive,
            onRestore,
            onRemove,
          })}
          onClose={() => setMenuAt(null)}
        />
      ) : null}
    </li>
  );
}

/**
 * The member's chats, as Claude Code lists sessions in an editor (owner,
 * 2026-10-12): a search, one list newest first with each chat's age, and the
 * archived chats folded under their count. A row opens its chat. On hover a
 * row renames and archives, and an archived row restores or deletes. With
 * `pinsOn` and `onPin` (CO-11), a row pins too, and "Pinned" comes first.
 *
 * Four places: a column of the full view, a dropdown of the side panel, the
 * whole sheet on a phone, and the chat list of the Artifacts app (`list`).
 */
export function SessionPicker({
  sessions,
  activeId,
  onSelect,
  onRename,
  onArchive,
  onRemove,
  onPin,
  pinsOn = false,
  topicsOn = false,
  variant,
  autoFocus = false,
}: {
  sessions: readonly ChatSession[];
  activeId: string;
  onSelect: (id: string) => void;
  onRename: (id: string, title: string) => void;
  onArchive: (id: string, archived: boolean) => void;
  onRemove: (id: string) => void;
  /** CO-11: pin or unpin a chat. A list with no `onPin` shows no pin act. */
  onPin?: (id: string, pinned: boolean) => void;
  /** CO-11: the shell read says `chat_pin: true` (`useChatPinOn`). */
  pinsOn?: boolean;
  /** CO-2b: the shell read says `chat_topics: true` (`useChatTopicsOn`). */
  topicsOn?: boolean;
  variant: "column" | "dropdown" | "sheet" | "list";
  autoFocus?: boolean;
}) {
  const [query, setQuery] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const running = useActiveSessions();
  const unread = useUnreadIds();
  const needsInputIds = useNeedsInputIds();
  const [now] = useState(() => Date.now());
  const lists = useMemo(() => splitSessions(sessions, query, activeId), [sessions, query, activeId]);
  // Daily briefs fold into one closed group at the end (task 3564). A search
  // shows one flat list, so there the briefs stay in it.
  const folded = useMemo(
    () => (query ? { main: lists.open, briefs: [] as ChatSession[] } : foldBriefs(lists.open)),
    [lists.open, query],
  );
  // The group opens when the chat on screen is a folded brief, whether the
  // list loads late or the member moves into one. The member may close it.
  const [briefsState, setBriefsState] = useState<BriefsOpenState>({ open: false, handled: null });
  const nextBriefs = nextBriefsOpen(briefsState, activeId, folded.briefs.map((s) => s.id));
  if (nextBriefs !== briefsState) setBriefsState(nextBriefs);
  const showBriefs = nextBriefs.open;
  const briefsListId = useId();
  // The open chats in groups, or null for a search (one flat list, no Recent).
  const groups = useMemo(
    () => pickerGroups(folded.main, query, now, topicsOn, pinsOn && Boolean(onPin)),
    [folded.main, query, now, topicsOn, pinsOn, onPin],
  );
  // `rowId` is the key and the DOM id of the row. A chat in Recent shows
  // twice, so its copy in Recent takes a prefix (CO-2c). Both copies mark the
  // chat on screen, and both act on the same chat.
  const row = (s: ChatSession, archived: boolean, rowId: string = s.id) => (
    <SessionRow
      key={rowId}
      rowId={rowId}
      session={s}
      on={s.id === activeId}
      now={now}
      running={running.has(s.id)}
      unread={unread.has(s.id)}
      needsInput={needsInputIds.has(s.id)}
      onSelect={() => onSelect(s.id)}
      onRename={(t) => onRename(s.id, t)}
      // CO-11: an archived chat is not pinned, so it offers no pin.
      onPin={pinsOn && onPin && !archived ? (pinned) => onPin(s.id, pinned) : undefined}
      // Archive, restore and delete are the owner's: the server refuses
      // anybody else (`_MAY_DELETE_SQL`), so nobody else sees the buttons.
      onArchive={archived || s.isOwner === false ? undefined : () => onArchive(s.id, true)}
      onRestore={archived && s.isOwner !== false ? () => onArchive(s.id, false) : undefined}
      onRemove={archived && s.isOwner !== false ? () => onRemove(s.id) : undefined}
    />
  );
  const shape =
    variant === "column"
      ? "h-full w-72 shrink-0 border-r border-border bg-card glass:border-transparent"
      : variant === "sheet" || variant === "list"
        ? "h-full w-full bg-card"
        : "w-full rounded-lg border border-border bg-popover shadow-lg glass:rounded-[16px] glass:border-transparent glass:glass-menu-flat";
  return (
    <nav
      aria-label="Chats"
      data-assistant-sessions={variant}
      className={`flex flex-col ${shape}`}
      style={variant === "dropdown" ? { maxHeight: "min(70vh, 32rem)" } : undefined}
    >
      <div className="p-2">
        <Input
          icon="Search"
          inputSize="md"
          autoFocus={autoFocus}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search chats…"
          aria-label="Search chats"
          className="glass:rounded-full glass:border-transparent glass:bg-secondary"
        />
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-1 pb-2">
        {folded.main.length === 0 && folded.briefs.length === 0 ? (
          <p className="px-3 py-3 text-xs text-muted-foreground glass:text-footnote">
            {query ? "No chat matches." : "Your chats will show here."}
          </p>
        ) : (
          groups === null ? (
            <ul className="flex flex-col gap-0.5">{folded.main.map((s) => row(s, false))}</ul>
          ) : (
            // By day, newest first (CO-0), with the pinned chats first
            // (CO-11). With topics on, Recent comes first, then Pinned, then a
            // group for each topic by its newest chat (CO-2b, CO-2c). A search
            // shows one list. A topic group keys on its id, never its name.
            groups.map((g) => (
              <section
                key={groupKey(g)}
                aria-label={g.label}
                data-chat-group={g.label}
                data-chat-topic={g.topicId}
                className="mb-1"
              >
                <h3 className="px-2 pb-1 pt-2 text-[11px] font-medium text-muted-foreground glass:px-3 glass:text-caption">{g.label}</h3>
                <ul className="flex flex-col gap-0.5">{g.items.map((s) => row(s, false, rowKey(g, s.id)))}</ul>
              </section>
            ))
          )
        )}
        {folded.briefs.length > 0 ? (
          <div className="mt-1 border-t border-border pt-1" data-chat-group={BRIEFS_GROUP}>
            <Button
              variant="ghost"
              size="none"
              layout="flex items-center"
              onClick={() => setBriefsState((st) => ({ ...st, open: !st.open }))}
              aria-expanded={showBriefs}
              aria-controls={briefsListId}
              className="w-full gap-2 rounded-md px-2 py-1.5 text-left text-xs"
            >
              <Icon name={showBriefs ? "ChevronDown" : "ChevronRight"} size={14} />
              <span className="flex-1">{BRIEFS_GROUP}</span>
              <span className="rounded-full bg-secondary px-1.5 py-0.5 text-[10px] font-medium text-foreground">
                {folded.briefs.length}
              </span>
            </Button>
            {showBriefs ? (
              <ul id={briefsListId} className="flex flex-col gap-0.5">{folded.briefs.map((s) => row(s, false))}</ul>
            ) : null}
          </div>
        ) : null}
        {lists.archived.length > 0 ? (
          <div className="mt-1 border-t border-border pt-1">
            <Button
              variant="ghost"
              size="none"
              layout="flex items-center"
              onClick={() => setShowArchived((o) => !o)}
              aria-expanded={showArchived}
              className="w-full gap-2 rounded-md px-2 py-1.5 text-left text-xs"
            >
              <Icon name={showArchived ? "ChevronDown" : "ChevronRight"} size={14} />
              <span className="flex-1">Archived chats</span>
              <span className="rounded-full bg-secondary px-1.5 py-0.5 text-[10px] font-medium text-foreground">
                {lists.archived.length}
              </span>
            </Button>
            {showArchived ? (
              <ul className="flex flex-col gap-0.5">{lists.archived.map((s) => row(s, true))}</ul>
            ) : null}
          </div>
        ) : null}
      </div>
    </nav>
  );
}
