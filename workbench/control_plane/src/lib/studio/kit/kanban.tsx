/**
 * KanbanBoard (STU-CF-R1, task 5547): the board of Projects, drawn from the data of a screen.
 *
 * A lane is the `BoardColumn` shape of the app: a neutral frame with a `StageChip` header that
 * takes its colour from `statusAccent` by NAME. A card is the `TaskCardShell` of the app. The
 * board keeps no records. The screen owns `items` and answers `onMove(id, toColumn, index)` by
 * changing them, and `index` is the place among the other cards of the target column.
 *
 * The drag is built on pointer events, not on `@dnd-kit`. A vendor library loads into the frame
 * only for a screen that imports it (`screenCompile.ts`, `SCREEN_VENDOR_IMPORTS`). A kit part that
 * imported it would bundle a second copy into the runtime that every screen pays for. A screen
 * that wants `@dnd-kit` can still import it and draw its own board around `KanbanColumn`.
 *
 * The keyboard moves a card too: Space lifts it, the arrows choose the lane and the place, Space
 * or Enter drops it, and Escape puts it back. A live line says what happens.
 */
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { HTMLAttributes, KeyboardEvent, ReactElement, ReactNode } from "react";

import Icon from "@/components/Icon";
import { StageChip } from "@/components/board/StageChip";
import { TaskCardShell, TaskCardTitle } from "@/components/TaskCardShell";
import { statusAccent } from "@/lib/statusAccent";

import { cx } from "./cx";
import { kitItems, kitProps } from "./kitProps";
import type { ItemSpec, PartSpec } from "./kitProps";
import { columnIds, holdKey, indexAt } from "./kanbanModel";
import type { KanbanDrop, KanbanHold } from "./kanbanModel";
import { Avatar, AvatarFallback, Badge } from "./parts";
import type { KitBadgeVariant } from "./parts";
import "./utilities";

export interface KanbanColumnDef<T = unknown> {
  id: string;
  title: string;
  /** A hue by name: gray, red, amber, green, blue or violet. A word such as "done" or "blocked" works too. */
  tone?: string;
  /**
   * The cards of this lane. Use it INSTEAD of the `items` and `columnOf` of the board, when the
   * screen groups the cards by lane already. The board reads the lane of a card from where it sits.
   */
  items?: T[];
  /** The same as `items`. */
  cards?: T[];
  /** The same as `id`, `title` and `tone`: a column may use `key`, `label` or `name`. */
  key?: string;
  label?: string;
}

/** What the default card reads. A screen with other fields passes `renderCard`. */
export interface KanbanCardData {
  id: string | number;
  title?: string;
  /** Chips under the title: a word, or a word with a variant. */
  chips?: (string | { label: string; variant?: KitBadgeVariant })[];
  /** A name. The card draws its initials in an avatar. */
  assignee?: string;
  /** A quiet line under the title. */
  subtitle?: string;
  /** A second quiet line, such as a date. */
  meta?: string;
}

export interface KanbanBoardProps<T> {
  columns: KanbanColumnDef<T>[];
  /** Every card. Leave it out when each column holds its own `items`. */
  items?: T[];
  /** The id of the column that an item sits in. Leave it out when each column holds its own `items`. */
  columnOf?: (item: T) => string;
  /** The card. Leave it out to draw the default card. */
  renderCard?: (item: T) => ReactNode;
  /** A card was dropped. `index` counts the other cards of the target column. Leave it out for a board to look at. */
  onMove?: (itemId: string | number, toColumn: string, index: number) => void;
  /** The same as `onMove`. */
  onMoveItem?: (itemId: string | number, toColumn: string, index: number) => void;
  /** The id of an item. Default: `item.id`. */
  getId?: (item: T) => string | number;
  /** A click or Enter on a card that is not lifted. */
  onItemClick?: (item: T) => void;
  /** The same, but it gets the ID of the card, not the card. */
  onCardClick?: (id: string | number) => void;
  /** The same as `onMove`. */
  onCardMove?: (itemId: string | number, toColumn: string, index: number) => void;
  /** The same as `items`. */
  cards?: T[];
  /** The text of an empty lane. */
  emptyLabel?: string;
  className?: string;
}

type PointerDown = Parameters<NonNullable<HTMLAttributes<HTMLDivElement>["onPointerDown"]>>[0];

const TOUCH_HOLD_MS = 280;
const START_PX = 5;

export function initials(name: string | undefined): string {
  const parts = (name ?? "").trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
}

/** The default card: a title, a row of chips and an avatar. */
export function KanbanCardBody({ item }: { item: KanbanCardData }): ReactElement {
  const chips = item.chips ?? [];
  const title = item.title ?? String(item.id);
  return (
    <>
      {/* The title wraps to two lines at most. The whole text is in the tooltip. */}
      <div title={title} className="min-w-0">
        <TaskCardTitle>{title}</TaskCardTitle>
      </div>
      {item.subtitle ? <p title={item.subtitle} className="truncate text-xs text-muted-foreground">{item.subtitle}</p> : null}
      {item.meta ? <p title={item.meta} className="truncate text-xs tabular-nums text-muted-foreground">{item.meta}</p> : null}
      {chips.length > 0 || item.assignee ? (
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-x-2 gap-y-1">
          <div className="flex min-w-0 flex-wrap items-center gap-1">
            {chips.map((c, i) => {
              const chip = typeof c === "string" ? { label: c, variant: "secondary" as KitBadgeVariant } : c;
              return (
                <Badge key={`${chip.label}-${i}`} variant={chip.variant ?? "secondary"} title={chip.label} className="max-w-full truncate">
                  {chip.label}
                </Badge>
              );
            })}
          </div>
          {item.assignee ? (
            <Avatar className="h-6 w-6 shrink-0 text-[10px]" title={item.assignee} aria-label={item.assignee}>
              <AvatarFallback>{initials(item.assignee)}</AvatarFallback>
            </Avatar>
          ) : null}
        </div>
      ) : null}
    </>
  );
}

interface Drag {
  id: string;
  col: string;
  index: number;
  x: number;
  y: number;
  dx: number;
  dy: number;
  width: number;
}

/** The cards of the board, and the lane of each. A column may hold its own `items`, or the screen passes them all. */
export function boardCards<T>(
  columns: readonly KanbanColumnDef<T>[],
  items: readonly T[] | undefined,
  columnOf: ((item: T) => string) | undefined,
): { items: T[]; columnOf: (item: T) => string } {
  const lane = new Map<T, string>();
  const nested: T[] = [];
  for (const c of columns) {
    for (const it of c.items ?? []) {
      lane.set(it, c.id);
      nested.push(it);
    }
  }
  const all = items ?? nested;
  return { items: [...all], columnOf: (it) => columnOf?.(it) ?? lane.get(it) ?? "" };
}

const KANBAN: PartSpec = {
  known: ["columns", "items", "columnOf", "renderCard", "onMove", "onMoveItem", "getId", "onItemClick", "onCardClick", "emptyLabel", "className"],
  aliases: { cards: "items", onCardMove: "onMove", onMoveCard: "onMove" },
  hint: "Use columns (an array of {id, title, items}), items with columnOf, renderCard, onMove(id, toColumn, index) and onItemClick(item).",
  hints: { lanes: "Use columns (an array of {id, title, items}).", stages: "Use columns (an array of {id, title, items}).", data: "Use items with columnOf, or columns that hold their own items." },
};

const KANBAN_COLUMN: ItemSpec = {
  known: ["id", "key", "label", "name", "title", "tone", "items", "cards"],
  aliases: { color: "tone", colour: "tone", lane: "id", status: "id", stage: "id" },
  hint: "Use {id, title, tone?, items?}.",
};

export function KanbanBoard<T>(raw: KanbanBoardProps<T>): ReactElement {
  const {
    columns: columnsIn, items: itemsIn, columnOf: columnOfIn, renderCard, onMove: onMoveIn, onMoveItem,
    getId = (item: T) => (item as unknown as KanbanCardData).id, onItemClick: onItemClickIn, onCardClick, emptyLabel = "No cards", className,
  } = kitProps("KanbanBoard", raw, KANBAN);
  const onItemClick = onItemClickIn ?? (onCardClick ? (item: T) => onCardClick(getId(item)) : undefined);
  const columns = kitItems<KanbanColumnDef<T>>("KanbanBoard", columnsIn, KANBAN_COLUMN).map((c) => {
    const o = c as KanbanColumnDef<T>;
    const name = (o as { name?: string }).name;
    const id = String(o.id ?? o.key ?? o.label ?? o.title ?? name ?? "");
    return { ...o, id, title: o.title ?? o.label ?? name ?? id, items: o.items ?? o.cards };
  });
  const { items, columnOf } = boardCards(columns, itemsIn, columnOfIn);
  const onMove = onMoveIn ?? onMoveItem ?? (() => undefined);
  const keys = items.map((it) => String(getId(it)));
  const cols = items.map((it) => columnOf(it));
  const colIds = columns.map((c) => c.id);
  const byKey = new Map(items.map((it, i) => [keys[i], it]));
  const [hold, setHold] = useState<KanbanHold | null>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [live, setLive] = useState("");
  const laneRefs = useRef(new Map<string, HTMLElement>());
  const focusKey = useRef<string | null>(null);
  const suppressClick = useRef(false);
  const latest = useRef({ keys, cols, colIds, byKey, onMove, getId });
  latest.current = { keys, cols, colIds, byKey, onMove, getId };

  const sizeOf = (col: string, skip?: string) => columnIds(keys, cols, col, skip).length;
  const titleOf = (col: string) => columns.find((c) => c.id === col)?.title ?? col;
  const send = (drop: KanbanDrop) => {
    const it = byKey.get(drop.id);
    if (it === undefined) return;
    focusKey.current = drop.id;
    onMove(getId(it), drop.to, drop.index);
    setLive(`Moved to ${titleOf(drop.to)}, place ${drop.index + 1}`);
  };

  // After a move the card mounts anew in its lane. Give the focus back to it.
  useLayoutEffect(() => {
    const k = focusKey.current;
    if (k === null) return;
    focusKey.current = null;
    for (const el of laneRefs.current.values()) {
      const card = el.querySelector<HTMLElement>(`[data-kanban-card="${CSS.escape(k)}"] [role=button]`);
      if (card) {
        card.focus();
        return;
      }
    }
  });

  const onKey = (e: KeyboardEvent, id: string, col: string) => {
    if (e.target !== e.currentTarget.querySelector("[role=button]")) return;
    if (!hold && e.key === "Enter") {
      e.preventDefault();
      const it = byKey.get(id);
      if (it !== undefined) onItemClick?.(it);
      return;
    }
    const own = columnIds(keys, cols, col);
    const step = holdKey(
      hold,
      e.key,
      { id, col, index: own.indexOf(id) },
      colIds,
      (c) => sizeOf(c, hold?.id),
    );
    if (!step.handled) return;
    e.preventDefault();
    setHold(step.hold);
    if (step.hold && !hold) setLive(`Lifted ${byKey.has(id) ? "card" : ""}. Arrow keys move it. Space drops it. Escape cancels.`);
    else if (step.hold) setLive(`${titleOf(step.hold.col)}, place ${step.hold.index + 1} of ${sizeOf(step.hold.col, step.hold.id) + 1}`);
    if (step.cancelled) setLive("Move cancelled");
    if (step.drop) send(step.drop);
    else if (step.cancelled || (!step.hold && !step.drop)) focusKey.current = id;
  };

  // The pointer drag. A window listener follows the pointer, so it works out of the card.
  const startPointer = (e: PointerDown, id: string) => {
    if (e.button !== 0 || hold) return;
    const target = e.target as HTMLElement;
    if (target.closest("button, a, input, textarea, select, [data-no-drag]") && !target.matches("[role=button]")) return;
    const card = e.currentTarget;
    const rect = card.getBoundingClientRect();
    const start = { x: e.clientX, y: e.clientY };
    const touch = e.pointerType === "touch";
    let active = false;
    let armed = !touch;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let last: Drag | null = null;

    const place = (x: number, y: number): Drag => {
      const { colIds: ids, keys: ks, cols: cs } = latest.current;
      let col = ids[0];
      let best = Infinity;
      for (const c of ids) {
        const r = laneRefs.current.get(c)?.getBoundingClientRect();
        if (!r) continue;
        const gap = x < r.left ? r.left - x : x > r.right ? x - r.right : 0;
        if (gap < best) {
          best = gap;
          col = c;
        }
      }
      const rest = columnIds(ks, cs, col, id);
      const mids = rest.map((k) => {
        const el = laneRefs.current.get(col)?.querySelector<HTMLElement>(`[data-kanban-card="${CSS.escape(k)}"]`);
        const r = el?.getBoundingClientRect();
        return r ? r.top + r.height / 2 : 0;
      });
      return { id, col, index: indexAt(y, mids), x, y, dx: start.x - rect.left, dy: start.y - rect.top, width: rect.width };
    };
    const noScroll = (ev: TouchEvent) => {
      if (active) ev.preventDefault();
    };
    const cleanup = () => {
      if (timer) clearTimeout(timer);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("touchmove", noScroll);
    };
    const move = (ev: PointerEvent) => {
      const far = Math.hypot(ev.clientX - start.x, ev.clientY - start.y) > START_PX;
      if (!active) {
        if (!far) return;
        // A touch that moves before the hold is a scroll, not a drag.
        if (!armed) return cleanup();
        active = true;
      }
      last = place(ev.clientX, ev.clientY);
      setDrag(last);
    };
    const finish = (drop: boolean) => {
      cleanup();
      if (!active) return;
      suppressClick.current = true;
      setTimeout(() => (suppressClick.current = false), 0);
      setDrag(null);
      if (drop && last) {
        const from = latest.current.cols[latest.current.keys.indexOf(id)];
        const before = columnIds(latest.current.keys, latest.current.cols, from).indexOf(id);
        if (last.col !== from || last.index !== before) send({ id, to: last.col, index: last.index });
        else setLive("Card stays where it is");
      }
    };
    const up = () => finish(true);
    const cancel = () => finish(false);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", cancel);
    if (touch) {
      window.addEventListener("touchmove", noScroll, { passive: false });
      timer = setTimeout(() => {
        armed = true;
      }, TOUCH_HOLD_MS);
    }
  };

  useEffect(() => {
    if (!drag) return;
    const prev = document.body.style.userSelect;
    document.body.style.userSelect = "none";
    return () => {
      document.body.style.userSelect = prev;
    };
  }, [drag !== null]);

  const target = drag ?? hold;

  // Lanes share the width of the box. Past the least lane width the strip scrolls, and the edges say so.
  const strip = useRef<HTMLDivElement | null>(null);
  const [edge, setEdge] = useState({ left: 0, right: 0 });
  const laneCount = columns.length;
  useEffect(() => {
    const el = strip.current;
    if (!el) return;
    const read = () => {
      const view = el.scrollLeft + el.clientWidth;
      const lanes = Array.from(el.querySelectorAll<HTMLElement>("[data-kanban-lane]"));
      const left = el.scrollLeft > 1 ? lanes.filter((l) => l.offsetLeft + l.offsetWidth / 2 < el.scrollLeft).length : 0;
      const right = view < el.scrollWidth - 1 ? Math.max(1, lanes.filter((l) => l.offsetLeft + l.offsetWidth / 2 > view).length) : 0;
      setEdge((e) => (e.left === left && e.right === right ? e : { left, right }));
    };
    read();
    el.addEventListener("scroll", read, { passive: true });
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(read);
    ro?.observe(el);
    return () => {
      el.removeEventListener("scroll", read);
      ro?.disconnect();
    };
  }, [laneCount]);
  const scrollBy = (dir: 1 | -1) => {
    const el = strip.current;
    if (!el) return;
    const lane = el.querySelector<HTMLElement>("[data-kanban-lane]");
    el.scrollBy({ left: dir * ((lane?.offsetWidth ?? 256) + 12), behavior: "smooth" });
  };
  const word = (n: number) => `${n} more ${n === 1 ? "stage" : "stages"}`;

  const cueClass =
    "tech-transition inline-flex items-center gap-1 rounded-full border border-border bg-card px-2 py-0.5 text-xs text-muted-foreground shadow-sm hover:bg-secondary";
  return (
    <div className={cx("w-full min-w-0 max-w-full", className)}>
      {/* The cue has its own row above the lanes. It never sits on a lane title. */}
      {edge.left > 0 || edge.right > 0 ? (
        <div data-kanban-cue="" className="mb-1 flex min-h-6 items-center justify-between gap-2">
          {edge.left > 0 ? (
            <button type="button" onClick={() => scrollBy(-1)} aria-label={`Scroll back. ${word(edge.left)} on the left.`} className={cueClass}>
              <Icon name="ChevronLeft" size={12} />
              {edge.left}
            </button>
          ) : (
            <span />
          )}
          {edge.right > 0 ? (
            <button type="button" onClick={() => scrollBy(1)} aria-label={`Scroll on. ${word(edge.right)} on the right.`} className={cueClass}>
              {word(edge.right)}
              <Icon name="ChevronRight" size={12} />
            </button>
          ) : null}
        </div>
      ) : null}
      <div className="relative w-full min-w-0 max-w-full">
        {edge.left > 0 ? (
          <div aria-hidden className="pointer-events-none absolute inset-y-0 left-0 z-10 w-8 bg-gradient-to-r from-background to-transparent" />
        ) : null}
        {edge.right > 0 ? (
          <div aria-hidden className="pointer-events-none absolute inset-y-0 right-0 z-10 w-10 bg-gradient-to-l from-background to-transparent" />
        ) : null}
    <div ref={strip} className="relative flex w-full min-w-0 max-w-full items-start gap-3 overflow-x-auto pb-2" role="group" aria-label="Board">
      <p className="sr-only" aria-live="polite">
        {live}
      </p>
      {columns.map((col, ci) => {
        const ids = columnIds(keys, cols, col.id, target?.id);
        const here = target !== null && target.col === col.id;
        const accent = statusAccent({ color: col.tone, name: col.title, index: ci, total: columns.length });
        const total = columnIds(keys, cols, col.id).length;
        const line = <div key="drop" aria-hidden className="h-0.5 rounded-full bg-primary" />;
        const one = (k: string, lifted: boolean): ReactNode => {
          const it = byKey.get(k) as T;
          return (
            <div
              key={k}
              data-kanban-card={k}
              onKeyDown={(e) => onKey(e, k, col.id)}
              onPointerDown={(e) => startPointer(e, k)}
              onClickCapture={(e) => {
                if (suppressClick.current) e.stopPropagation();
              }}
              onClick={() => onItemClick?.(it)}
              // Task 6667: the end-of-build check opens one card that opens a record (viewWalk.ts).
              data-cc-open={onItemClick ? "card" : undefined}
              className={cx("tech-transition", lifted && "opacity-40")}
            >
              {/* A screen's card has no notion of done (the rows are the screen's own), and the board draws no
                  keyboard cursor ring: the focus ring of the card itself shows the place. So both literals are false. */}
              <TaskCardShell
                ariaLabel={`${(it as unknown as KanbanCardData).title ?? k}. Space lifts this card.`}
                completed={false}
                atCursor={false}
              >
                {renderCard ? renderCard(it) : <KanbanCardBody item={it as unknown as KanbanCardData} />}
              </TaskCardShell>
            </div>
          );
        };
        const cards: ReactNode[] = [];
        ids.forEach((k, i) => {
          if (here && target.index === i) cards.push(line);
          cards.push(one(k, false));
        });
        // The lifted card keeps its place in its own lane, dimmed, so the lane keeps its height and the focus.
        if (target && columnOf(byKey.get(target.id) as T) === col.id) {
          const at = columnIds(keys, cols, col.id).indexOf(target.id);
          const lineBefore = here && target.index <= at ? 1 : 0;
          cards.splice(at + lineBefore, 0, one(target.id, true));
        }
        if (here && target.index >= ids.length) cards.push(line);
        return (
          <section
            key={col.id}
            ref={(el) => {
              if (el) laneRefs.current.set(col.id, el);
              else laneRefs.current.delete(col.id);
            }}
            aria-label={col.title}
            data-kanban-lane=""
            className={cx(
              "tech-transition flex min-w-[12rem] max-w-[22rem] shrink-0 grow basis-0 flex-col rounded-lg border border-border bg-muted/30 p-2",
              here && "ring-2 ring-primary/40",
            )}
          >
            <header className="flex min-w-0 items-center pb-2">
              <StageChip accent={accent} title={col.title} count={total} />
            </header>
            <div className="flex min-h-12 flex-col gap-1.5">
              {cards}
              {total === 0 && !here ? (
                <div className="rounded-md border border-dashed border-border p-3 text-center text-xs text-muted-foreground">{emptyLabel}</div>
              ) : null}
            </div>
          </section>
        );
      })}
      {drag ? (
        <div
          aria-hidden
          className="pointer-events-none fixed z-50 rotate-1 rounded-lg bg-background shadow-lg"
          style={{ left: drag.x - drag.dx, top: drag.y - drag.dy, width: drag.width }}
        >
          {/* The copy that follows the pointer: no done state and no cursor ring, as each card of the board. */}
          <TaskCardShell completed={false} atCursor={false}>
            {renderCard ? renderCard(byKey.get(drag.id) as T) : <KanbanCardBody item={byKey.get(drag.id) as unknown as KanbanCardData} />}
          </TaskCardShell>
        </div>
      ) : null}
    </div>
    </div>
    </div>
  );
}
