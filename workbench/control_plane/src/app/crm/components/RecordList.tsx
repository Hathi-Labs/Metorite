"use client";

/**
 * The shared list — one component, four entities (specs/crm_app.md §5
 * surface 2, §4's list contract).
 *
 * Four list components is how a shared contract stops being shared: one grows
 * a different page cap, another a different sort key, and the endpoint's
 * single contract becomes four. The request is built once in ../lib/filters.ts.
 *
 * ⚠️ **The columns are declared in ../lib/columns.ts, not here** (WS-26i-export).
 * The CSV export writes the same set in the same order, and a file whose
 * columns differ from the screen's is a second opinion about the same rows —
 * so the vocabulary is one declaration, read by a Python fence
 * (`tests/unit/test_crm_export.py`). What stays here is RENDERING, which is
 * JSX and per-theme and could not live in a `.ts` file anyway.
 *
 * The fill rank (WS-53 CRM-Q17a-2, `crm_platform.md` section 18.9.6):
 *
 * - The list hides each standard column of `empty_columns` (`shownColumns`).
 * - With no saved choice, the custom columns are the fields with the highest
 *   fill (`effectiveColumns`). A saved view or a member's choice wins, and a
 *   saved empty list stays empty.
 * - A cell does not wrap. Long text ends in an ellipsis, and the cell's title
 *   holds the full text.
 * - An owner who is not a member shows by the Zoho name, with "Zoho only".
 *
 * At phone width each row is a two-line card (WS-53 CRM-Q17b item 7,
 * `RecordCards`): the name, then the next columns on one muted line. The
 * whole card is one button, so the keyboard opens the record too.
 *
 * The keys of a list (WS-53 CRM-X9, task 4601): `j` and `k` move a row cursor,
 * Enter opens the record under it, and `?` shows the shared shortcuts sheet.
 * `listKey` in ../lib/recordNav.ts holds every rule. The cursor moves the
 * focus to the row's open button, so a screen reader names the row. While a
 * record is open, the record sheet owns `j` and `k`, and this list listens for
 * nothing. Fence: `crmX9.test.ts`.
 */

import { EmptyState } from "@/components/EmptyState";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import Checkbox from "@/components/ui/Checkbox";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import SelectButton from "@/components/ui/SelectButton";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useViewMode } from "@/components/ViewModeProvider";
import { ShortcutsSheet } from "@/components/ShortcutsSheet";
import { relativeTime } from "@/lib/taskCard";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import { useEffect, useId, useRef, useState } from "react";
import {
  MAX_COLUMNS,
  chosenDefs,
  contactValue,
  columnGroups,
  effectiveColumns,
  fieldMatches,
  fieldText,
  fillLabel,
  listCell,
  pickable,
  readColumns,
  toggleColumn,
  writeColumns,
  ownerName,
  type FieldDef,
  type FieldGroup,
} from "../lib/fields";
import { useFieldLayout, useLeadPointsFlag, usePlacesFlag } from "../lib/useCrmMode";
import { PLACES_CREDIT, placeCell, placeOf } from "../lib/places";
import FieldValue from "./FieldValue";
import { stageAccent } from "../lib/board";
import type { CrmMode } from "../lib/connect";
import { useCrmModeValue } from "../lib/modeContext";
import { COLUMNS, shownColumns, type CrmColumn } from "../lib/columns";
import { POINTS_SORT, SORTS } from "../lib/filters";
import { money, shortDate } from "../lib/format";
import {
  LIST_OVERLAY,
  LIST_ROW_ATTR,
  keepCursor,
  listKey,
  listListens,
  listShortcuts,
  moveCursor,
} from "../lib/recordNav";
import { leadPipelineName } from "../lib/pipelines";
import type { DealPipeline, EntitySlug, Status } from "../lib/types";
import type { ModuleHelp } from "../lib/moduleHelp";
import { HelpLink } from "./ModuleHelpLine";

type Row = Record<string, unknown>;

/** The ticks of the rows (CRX 6c). Absent: the list has no checkbox. */
export type RowPick = {
  has: (id: string) => boolean;
  onToggle: (id: string) => void;
  /** Each row on screen, or none. */
  onAll: (on: boolean) => void;
};

/** The name of a row, for its checkbox. */
function rowName(row: Row, key: string | undefined): string {
  const name = key === "first_name" ? `${row.first_name ?? ""} ${row.last_name ?? ""}`.trim() : key ? row[key] : "";
  return name ? String(name) : "this record";
}

/** One checkbox with a place to press. The press does not open the record. */
function PickBox({ label, className = "", ...box }: { label: string; className?: string } & React.ComponentProps<typeof Checkbox>) {
  return (
    <label className={`flex cursor-pointer items-center justify-center ${className}`} onClick={(event) => event.stopPropagation()}>
      <Checkbox {...box} aria-label={label} />
    </label>
  );
}

/** What a renderer may read beside its row. */
type CellContext = {
  statuses: ReadonlyArray<Status>;
  mode: CrmMode;
  /** Task 6102: the lead pipelines, on the Leads list of all pipelines. */
  leadPipelines?: readonly DealPipeline[] | null;
};

function text(row: Row, key: string): string {
  const value = row[key];
  return value === null || value === undefined || value === ""
    ? "—"
    : String(value);
}

/**
 * How a cell draws, when it is not just its own text.
 *
 * Keyed by column key rather than by entity+key because every one of these is
 * the same decision wherever it appears: an owner is always an initial, an
 * amount is always money. A key with no entry falls through to `text`, which
 * is what most columns want — so adding a plain column to `columns.ts` needs
 * no edit here, and adding a formatted one fails visibly (raw value on screen)
 * rather than silently.
 */
function contactLink(kind: "email" | "phone", raw: unknown): React.ReactNode {
  const value = contactValue(kind, raw);
  if (value.kind === "empty") return "—";
  if (value.kind === "text") return value.text;
  if (value.kind !== "mailto" && value.kind !== "tel") return String(raw);
  // crm-link-external: a mailto or tel href leaves the app, so it skips pushView.
  return (
    <a
      href={value.href}
      onClick={(event) => event.stopPropagation()}
      className="cc-link rounded-sm"
    >
      {value.text}
    </a>
  );
}

const RENDERERS: Record<string, (row: Row, ctx: CellContext) => React.ReactNode> = {
  pipeline_id: (r, ctx) => leadPipelineName(r, ctx.leadPipelines) ?? "—",
  amount: (r) => money(r.amount as number | null, (r.currency as string) || "INR"),
  expected_close_date: (r) => shortDate(r.expected_close_date as string | null),
  // CRM-Q17a-2 item 4: an owner who is not a member, by the Zoho name.
  // The address is the tooltip, where two people could be confused.
  owner_email: (r) =>
    typeof r.owner_email === "string" && r.owner_email.trim() ? (
      <span title={r.owner_email}>{ownerName(r)}</span>
    ) : (
      ownerName(r)
    ),
  first_name: (r) => `${text(r, "first_name")} ${r.last_name ?? ""}`.trim(),
  // CRM-X1: the stage by name, with the dot of `stageAccent`, the one stage
  // colour of the CRM. A stage the vocabulary does not hold draws a muted dot.
  // The mode comes from the page (`lib/modeContext.ts`, CRM-C2), so a mirrored
  // won stage draws the same green dot here as on the board.
  status_name: (r, ctx) => {
    if (!r.status_name) return "—";
    const status = ctx.statuses.find((s) => s.id === r.status_id);
    return (
      <span className="inline-flex items-center gap-1.5">
        <span
          className={`h-1.5 w-1.5 shrink-0 rounded-full ${status ? stageAccent(status, ctx.mode).dot : "bg-muted-foreground"}`}
        />
        {String(r.status_name)}
      </span>
    );
  },
  // CRM-UX-2: an email or a phone opens the mail or dial app, by the guards of
  // `contactValue`. A value that fails a guard stays text. The click does not
  // reach the row, so it does not open the record.
  email: (r) => contactLink("email", r.email),
  phone: (r) => contactLink("phone", r.phone),
  last_activity_at: (r) => relativeTime(r.last_activity_at as string | null) || "—",
  // CRX 10c: the reason of the points. A lead with no fact has no points, and
  // no number is drawn for it (a dash, not 0).
  // CRX 11a: "Bengaluru, Karnataka", or a dash for no place.
  place: (r) => placeCell(placeOf(r)) || "—",
  lead_points: (r) => {
    const points = r.lead_points as { total: number; reason: string } | null | undefined;
    return points ? `${points.reason} · ${points.total}` : "—";
  },
  converted_deal_id: (r) =>
    r.converted_deal_id ? (
      <span className="rounded-full bg-success/10 px-2 py-0.5 text-[10px] text-success">
        converted
      </span>
    ) : null,
};

function cell(key: string, row: Row, ctx: CellContext): React.ReactNode {
  return (RENDERERS[key] ?? ((r: Row) => text(r, key)))(row, ctx);
}

/**
 * The full text of a cell, for its title (CRM-Q17a-2 item 3). A cell that
 * draws markup names its text here. An empty cell has no title.
 */
function cellTitle(key: string, row: Row, node: React.ReactNode): string | undefined {
  if (typeof node === "string") return node && node !== "—" ? node : undefined;
  if ((key === "email" || key === "phone") && row[key]) return String(row[key]);
  if (key === "status_name" && row.status_name) return String(row.status_name);
  if (key === "lead_points") {
    const points = row.lead_points as { parts: { label: string; points: number }[] } | null | undefined;
    return points?.parts.map((part) => `${part.label} ${part.points}`).join(", ");
  }
  return undefined;
}

/** A cell's content: one line, cut with an ellipsis (CRM-Q17a-2 item 3). */
export const ONE_LINE = "block max-w-xs truncate";

/**
 * The row under the key cursor (CRM-X9). The ring token is the one focus
 * colour, so it shows in light and dark and follows a changed accent. A board
 * card wears the same ring (`TaskCardShell`).
 */
const CURSOR_RING = "ring-2 ring-inset ring-ring";

/**
 * The same mark on a table row. A browser draws no box shadow or outline on a
 * `<tr>` of a collapsed table that it can be trusted with, so the row takes a
 * tint, and its first cell a bar of the ring token (`CursorBar`).
 */
const ROW_CURSOR = "bg-secondary/60";

/** The bar at the start of the cursor row. It takes no space and no click. */
function CursorBar() {
  return <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 left-0 w-0.5 bg-ring" />;
}

/** The Place column (CRX 11a). It reads `place`, which the gateway adds on the flag only. */
const PLACE_COLUMN: CrmColumn = { key: "place", label: "Place" };

/** The entities whose list draws the Place column. A deal shows its company's place. */
const PLACE_ENTITIES: ReadonlySet<string> = new Set(["leads", "contacts", "organizations", "deals"]);

/** The columns with the Place column before the owner, or last when there is no owner. */
export function withPlaceColumn(columns: CrmColumn[]): CrmColumn[] {
  const at = columns.findIndex((column) => column.key === "owner_email");
  const place = at < 0 ? columns.length : at;
  return [...columns.slice(0, place), PLACE_COLUMN, ...columns.slice(place)];
}

/** The column of the points of a lead (CRX 10c). Its header sorts by `best_first`. */
const POINTS_COLUMN: CrmColumn = { key: "lead_points", label: "Best first", sort: POINTS_SORT };

/**
 * The columns with the points column after the stage (CRX 10c). It sits near the front, so the
 * reason shows in the first two details of a phone card, and not behind a scroll on a laptop.
 */
export function withPointsColumn(columns: CrmColumn[]): CrmColumn[] {
  const at = columns.findIndex((column) => column.key === "status_name");
  const place = at < 0 ? Math.min(1, columns.length) : at + 1;
  return [...columns.slice(0, place), POINTS_COLUMN, ...columns.slice(place)];
}

/** The pipeline of a lead (task 6102). It has no sort key of its own. */
const PIPELINE_COLUMN: CrmColumn = { key: "pipeline_id", label: "Pipeline" };

/** The columns with the pipeline column after the stage. */
export function withPipelineColumn(columns: CrmColumn[]): CrmColumn[] {
  const at = columns.findIndex((column) => column.key === "status_name");
  const place = at < 0 ? Math.min(1, columns.length) : at + 1;
  return [...columns.slice(0, place), PIPELINE_COLUMN, ...columns.slice(place)];
}

export default function RecordList({
  entity,
  columns: columnsProp,
  sortKeys,
  rows,
  total,
  loading,
  sort,
  direction,
  onSort,
  selectedId = null,
  otherCardOpen = false,
  recordKeys = true,
  onOpen,
  fieldDefs = null,
  columnKeys,
  onColumnsChange,
  chooserOpen = false,
  onChooserClose,
  statuses = [],
  onLoadMore,
  loadingMore = false,
  hasMore = true,
  emptyNote,
  help,
  filtered = false,
  onClearFilters,
  onNew,
  pick,
  rankedCap = null,
  leadPipelines = null,
}: {
  /** Task 6102: set on the Leads list of all pipelines, and each row then names its own. */
  leadPipelines?: readonly DealPipeline[] | null;
  /** CRX 10c: "Best first" ranked the newest this many leads. Absent: it ranked all. */
  rankedCap?: number | null;
  /** The ticks of the rows, for the bulk edit (CRX 6c). Absent: no checkbox. */
  pick?: RowPick;
  /** The collection, or a generic module (`module:Products`, CRM-Q6b). */
  entity: EntitySlug | `module:${string}`;
  /** The columns of a generic module. The four entities read `COLUMNS`. */
  columns?: (typeof COLUMNS)[EntitySlug];
  /** The sort keys of a generic module. The four entities read `SORTS`. */
  sortKeys?: readonly string[];
  rows: Row[];
  total: number;
  loading: boolean;
  sort: string | null;
  direction: "asc" | "desc";
  onSort: (key: string) => void;
  /** The record that the card shows. Its row is marked (ORC-1, D181). */
  selectedId?: string | null;
  /** A record card of the other kind is open (core beside module). */
  otherCardOpen?: boolean;
  /** False when the open record of this list has no `j` and `k` keys. */
  recordKeys?: boolean;
  onOpen: (id: string) => void;
  /** What each custom field means (CRM-Q4). The member may show up to five as columns. */
  fieldDefs?: FieldDef[] | null;
  /**
   * The chosen custom columns of the saved view in effect (CRM-Q8). When it is
   * given, the view owns the choice and the browser's choice is left alone.
   * When it is absent, the choice is per entity and lives in this browser.
   * `null` is a view that saved no choice: the fill rank chooses (CRM-Q17a-2).
   */
  columnKeys?: string[] | null;
  onColumnsChange?: (keys: string[]) => void;
  /**
   * The Columns dialog is open. The toolbar owns the button (CRM-U8), so the
   * caller holds the state. `onColumnsChange` also runs for the browser's
   * choice, so the caller can tell that the default view has columns now.
   */
  chooserOpen?: boolean;
  onChooserClose?: () => void;
  /** The stages or statuses of this entity, for the dot of the Stage column. */
  statuses?: ReadonlyArray<Status>;
  /** CRM-X1: read the next page of the same view. */
  onLoadMore?: () => void;
  /** The next page is being read. */
  loadingMore?: boolean;
  /** False once a page came back short or empty: the list has ended. */
  hasMore?: boolean;
  /**
   * CRM-Q20-2 item 5: why the list is empty, with no filter on. A member
   * reads it in place of "Nothing matches this view.", which is for a filter.
   */
  emptyNote?: string;
  /** CRX-HELP: what this list is for. An empty list says it, and offers the link. */
  help?: ModuleHelp;
  /** A filter is in force, so an empty list is the filter's doing. */
  filtered?: boolean;
  /** Clears every filter. Offered on a filtered empty list. */
  onClearFilters?: () => void;
  /** Opens a new record. Absent in Mirror mode, where a record is made in Zoho. */
  onNew?: () => void;
}) {
  // CRM-C2: the Stage dot reads the mode, so it agrees with the board.
  const mode = useCrmModeValue();
  // CRM-Q17b item 7: at phone width each row is a two-line card.
  const { isMobile } = useViewMode();
  // The choice is per entity and lives in this browser. The state re-seats
  // while rendering when the entity changes, so no frame shows the old list's choice.
  // `null` is "nothing saved", and `[]` is "saved empty" (CRM-Q17a-2 item 2).
  const [picked, setPicked] = useState(() => ({ entity, keys: readColumns(entity) }));
  let saved = picked.keys;
  if (picked.entity !== entity) {
    saved = readColumns(entity);
    setPicked({ entity, keys: saved });
  }
  const owned = columnKeys !== undefined;
  if (owned) saved = columnKeys;
  // CRM-C4b: with the field studio on, the Columns control reads the layout
  // and draws a heading for each section. A generic module has no layout.
  const { layout } = useFieldLayout(entity.startsWith("module:") ? null : (entity as EntitySlug));
  const studio = layout?.studio === true ? layout : null;
  const defs = studio ? studio.fields : fieldDefs;
  // CRM-Q17a-2 item 1: a standard column that no record fills is not drawn.
  // CRX 10c: with the points on, the Leads list gets a "Best first" column, and its header sorts.
  const pointsOn = useLeadPointsFlag() && entity === "leads";
  const shown = shownColumns(columnsProp ?? COLUMNS[entity as EntitySlug], layout?.empty_columns);
  const pointed = pointsOn ? withPointsColumn(shown) : shown;
  // CRX 11a: with the places on, the four lists get a Place column. A module list does not.
  const placesOn = usePlacesFlag(!columnsProp) && PLACE_ENTITIES.has(String(entity));
  const placed = placesOn ? withPlaceColumn(pointed) : pointed;
  const columns =
    entity === "leads" && leadPipelines?.length ? withPipelineColumn(placed) : placed;
  // CRM-Q17a-2 item 2: with no saved choice, the fields with the highest fill.
  const chosen = effectiveColumns(saved, defs);
  const available = pickable(defs);
  const groups: FieldGroup[] = studio
    ? columnGroups(studio)
    : [{ section: null, fields: available }];
  const extra = chosenDefs(chosen, defs);
  function toggle(key: string) {
    const keys = toggleColumn(chosen, key);
    if (owned) {
      onColumnsChange?.(keys);
      return;
    }
    writeColumns(entity, keys);
    setPicked({ entity, keys });
    onColumnsChange?.(keys);
  }
  const sortable = new Set(sortKeys ?? SORTS[entity as EntitySlug].map((s) => s.key));
  if (pointsOn) sortable.add(POINTS_SORT);

  // CRM-X9: the row cursor. It follows the rows on screen: a filter, a sort,
  // a page or an empty list drops a cursor whose row left (`keepCursor`).
  // The state re-seats while rendering, as `picked` does above.
  const ids = rows.map((row) => String(row.id));
  const [cursorState, setCursor] = useState<string | null>(null);
  const cursor = keepCursor(ids, cursorState);
  if (cursor !== cursorState) setCursor(cursor);
  // The record that the sheet shows becomes the cursor, so after the sheet
  // closes, `j` goes on from the last record the member read.
  const [seenSelected, setSeenSelected] = useState(selectedId);
  if (selectedId !== seenSelected) {
    setSeenSelected(selectedId);
    if (selectedId !== null && ids.includes(selectedId)) setCursor(selectedId);
  }
  const [showingKeys, setShowingKeys] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);
  // The listener reads the newest rows and cursor through a ref, so it binds
  // once for each open or close of a record, not on each render.
  const latest = useRef({ ids, cursor, onOpen });
  useEffect(() => {
    latest.current = { ids, cursor, onOpen };
  });
  /** Moves the focus to a row's open button, and the row into view. */
  const focusRow = (id: string) => {
    const target = listRef.current?.querySelector<HTMLElement>(`[${LIST_ROW_ATTR}="${CSS.escape(id)}"]`);
    target?.focus({ preventScroll: true });
    target?.scrollIntoView({ block: "nearest" });
  };
  // A docked record card leaves the focus on its row (`CardPanel`). When `j`
  // or `k` in the card steps the record, the focus steps with it, so the
  // focus and the ring agree, and the card gives the focus back to this row.
  // A focus anywhere else stays where it is.
  useEffect(() => {
    if (selectedId === null) return;
    const active = document.activeElement;
    if (!(active instanceof HTMLElement) || !active.hasAttribute(LIST_ROW_ATTR)) return;
    if (!listRef.current?.contains(active) || active.getAttribute(LIST_ROW_ATTR) === selectedId) return;
    focusRow(selectedId);
  }, [selectedId]);
  useEffect(() => {
    // An open record: the record sheet owns `j` and `k` (CRM-X4), and no
    // list key may replace the card that is on screen.
    if (!listListens(selectedId, otherCardOpen)) return;
    const onKey = (event: KeyboardEvent) => {
      const overlayOpen = document.querySelector(LIST_OVERLAY) !== null;
      const action = listKey(event, overlayOpen);
      if (action === null) return;
      const now = latest.current;
      if (action === "help") {
        event.preventDefault();
        setShowingKeys(true);
        return;
      }
      if (action === "open") {
        if (now.cursor === null) return;
        event.preventDefault();
        now.onOpen(now.cursor);
        return;
      }
      const next = moveCursor(now.ids, now.cursor, action === "next" ? 1 : -1);
      if (next === null) return;
      event.preventDefault();
      setCursor(next);
      // The focus moves to the row's open button: a screen reader names the
      // row, and Enter there is the button's own click on the same row.
      focusRow(next);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selectedId, otherCardOpen]);

  return (
    <div className="flex flex-1 flex-col overflow-hidden" {...(DESIGN_REFRESH ? { "data-rf-crm-list": "" } : {})}>
      {showingKeys && (
        <ShortcutsSheet
          sections={listShortcuts(recordKeys)}
          intro="The keys work in a list when no field has focus. Anything without keys is one ⌘K away."
          onClose={() => setShowingKeys(false)}
        />
      )}
      {chooserOpen && (
        <ColumnChooser
          groups={groups}
          chosen={chosen}
          onToggle={toggle}
          onClose={() => onChooserClose?.()}
        />
      )}
      {/* `scroll-pt-9` keeps a row that a key scrolls to below the sticky
          header (DESIGN_SYSTEM §11 M4). */}
      <div
        ref={listRef}
        className="flex-1 overflow-auto scroll-pt-9"
        // The cursor follows the focus too: Tab to a row, or the focus that
        // the record card gives back when it closes. Then the ring, the focus
        // and the next `j` agree.
        onFocus={(event) => {
          const id = event.target.getAttribute(LIST_ROW_ATTR);
          if (id !== null) setCursor(id);
        }}
      >
        {loading && rows.length === 0 ? (
          // CRM-U15: the first read of a list shows rows to come, not blank space.
          <SkeletonRows className="p-4" />
        ) : isMobile ? (
          <>
            <PhoneSort
              columns={columns}
              sortable={sortable}
              sort={sort}
              direction={direction}
              onSort={onSort}
            />
            <RecordCards
              rows={rows}
              columns={columns}
              extra={extra}
              ctx={{ statuses, mode, leadPipelines }}
              onOpen={onOpen}
              cursorId={cursor}
              pick={pick}
            />
          </>
        ) : (
          <table className="w-full border-collapse text-xs">
            <thead className="sticky top-0 bg-background">
              <tr className="border-b border-border">
                {pick && (
                  <th className="w-10 p-0">
                    <PickBox
                      label="Select each record on screen"
                      className="h-8 w-10"
                      checked={rows.length > 0 && ids.every(pick.has)}
                      indeterminate={ids.some(pick.has) && !ids.every(pick.has)}
                      onChange={(event) => pick.onAll(event.target.checked)}
                    />
                  </th>
                )}
                {columns.map((column) => (
                  <th
                    key={column.key}
                    className="whitespace-nowrap px-4 py-2 text-left font-medium text-muted-foreground"
                    aria-sort={
                      column.sort && sort === column.sort
                        ? direction === "asc"
                          ? "ascending"
                          : "descending"
                        : undefined
                    }
                  >
                    {column.sort && sortable.has(column.sort) ? (
                      <button
                        onClick={() => onSort(column.sort!)}
                        className="inline-flex items-center gap-1 hover:text-foreground tech-transition"
                      >
                        {column.label}
                        {sort === column.sort &&
                          (direction === "asc" ? (
                            <Icon name="ArrowUp" className="w-3 h-3" />
                          ) : (
                            <Icon name="ArrowDown" className="w-3 h-3" />
                          ))}
                      </button>
                    ) : (
                      column.label
                    )}
                  </th>
                ))}
                {extra.map((def) => (
                  <th
                    key={`custom:${def.key}`}
                    className="whitespace-nowrap px-4 py-2 text-left font-medium text-muted-foreground"
                  >
                    {def.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr
                  key={String(row.id)}
                  onClick={() => onOpen(String(row.id))}
                  aria-current={String(row.id) === selectedId ? "true" : undefined}
                  {...(DESIGN_REFRESH ? { "data-rf-crm-row": String(row.id) === selectedId ? "selected" : "" } : {})}
                  className={`cursor-pointer border-b border-border/60 hover:bg-secondary/40 tech-transition ${
                    String(row.id) === selectedId ? "bg-primary/10" : String(row.id) === cursor ? ROW_CURSOR : ""
                  }`}
                >
                  {pick && (
                    <td className="w-10 p-0" onClick={(event) => event.stopPropagation()}>
                      <PickBox
                        label={`Select ${rowName(row, columns[0]?.key)}`}
                        className="h-8 w-10"
                        checked={pick.has(String(row.id))}
                        onChange={() => pick.onToggle(String(row.id))}
                      />
                    </td>
                  )}
                  {columns.map((column, index) => {
                    const content = cell(column.key, row, { statuses, mode, leadPipelines });
                    const title = cellTitle(column.key, row, content);
                    return (
                      <td
                        key={column.key}
                        className={`whitespace-nowrap px-4 py-2 text-muted-foreground ${index === 0 ? "relative " : ""}${column.className ?? ""}`}
                      >
                        {index === 0 && String(row.id) === cursor ? <CursorBar /> : null}
                        {index === 0 ? (
                          // The row opens on a click, and Tab cannot reach a row. So
                          // the first cell is a real button: the keyboard opens the
                          // record here (DESIGN_SYSTEM §9, fence `crmRowKeyboard.test.ts`).
                          <button
                            type="button"
                            {...{ [LIST_ROW_ATTR]: String(row.id) }}
                            title={title}
                            onClick={(event) => {
                              event.stopPropagation();
                              onOpen(String(row.id));
                            }}
                            className={`cc-link rounded-sm text-left ${ONE_LINE}`}
                          >
                            {content}
                          </button>
                        ) : (
                          <span className={ONE_LINE} title={title}>
                            {content}
                          </span>
                        )}
                      </td>
                    );
                  })}
                  {extra.map((def) => {
                    const value = listCell(row, def);
                    return (
                      <td
                        key={`custom:${def.key}`}
                        className="whitespace-nowrap px-4 py-2 text-muted-foreground"
                      >
                        <span
                          className={ONE_LINE}
                          title={value.kind === "empty" ? undefined : fieldText(value)}
                        >
                          <FieldValue value={value} compact />
                        </span>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {!loading && rows.length === 0 && (
          // CRM-UX-2: the shared empty state. A filtered list offers the way
          // out, and an empty Native list offers "New".
          <EmptyState
            icon="Search"
            message={emptyNote ?? "Nothing matches this view."}
            hint={!filtered && help ? help.empty : undefined}
            action={
              filtered && onClearFilters
                ? { label: "Clear filters", onClick: onClearFilters }
                : !filtered && onNew
                  ? { label: help ? `New ${help.noun}` : "New", icon: "Plus", onClick: onNew }
                  : undefined
            }
          >
            {!filtered && help ? <HelpLink help={help} /> : null}
          </EmptyState>
        )}
        {!loading && onLoadMore && hasMore && rows.length > 0 && rows.length < total && (
          <div className="flex justify-center p-3">
            <Button variant="secondary" size="sm" loading={loadingMore} onClick={onLoadMore}>
              Load more
            </Button>
          </div>
        )}
      </div>
      <footer className="shrink-0 border-t border-border px-4 py-2 text-[10px] text-muted-foreground">
        {loading ? "Loading…" : `${rows.length} of ${total}`}
        {!loading && rankedCap && sort === POINTS_SORT
          ? ` · Best first ranks the newest ${rankedCap.toLocaleString("en-US")} leads`
          : ""}
        {/* CRX 11a: the Place column shows GeoNames data, so the list gives the credit. */}
        {placesOn ? ` · ${PLACES_CREDIT}` : ""}
      </footer>
    </div>
  );
}

/** The choice of no sort key: the order of the gateway. */
export const DEFAULT_ORDER = "Default order";

/**
 * The sort of the list at phone width (fix round 1, item 3). The cards have
 * no header to click, so a `SelectButton` names the column, and one button
 * turns the direction. Both call `onSort`, as a header click does: a new
 * column starts descending, and the same column turns.
 */
export function PhoneSort({
  columns,
  sortable,
  sort,
  direction,
  onSort,
}: {
  columns: ReadonlyArray<{ key: string; label: string; sort?: string }>;
  sortable: ReadonlySet<string>;
  sort: string | null;
  direction: "asc" | "desc";
  onSort: (key: string) => void;
}) {
  const options = columns
    .filter((c): c is typeof c & { sort: string } => Boolean(c.sort && sortable.has(c.sort)))
    .map((c) => ({ value: c.sort, label: c.label }));
  if (options.length === 0) return null;
  return (
    <div className="flex items-center gap-2 border-b border-border px-4 py-2" role="group" aria-label="Sort">
      <SelectButton
        label="Sort by"
        widthClass="w-44"
        value={sort ?? ""}
        defaultValue=""
        onChange={(next) => {
          // "" is the default order: it clears the sort (CRM-UX-2).
          if (next !== (sort ?? "")) onSort(next);
        }}
        options={[{ value: "", label: DEFAULT_ORDER }, ...options]}
      />
      <Button
        variant="ghost"
        size="icon-sm"
        icon={direction === "asc" ? "ArrowUp" : "ArrowDown"}
        disabled={!sort}
        aria-label={direction === "asc" ? "Sort descending" : "Sort ascending"}
        onClick={() => sort && onSort(sort)}
      />
    </div>
  );
}

/** The most cells on the second line of a phone card, after the name. */
export const CARD_DETAILS = 3;

/** A cell that draws nothing: no value, or the dash of an empty value. */
function blank(node: React.ReactNode): boolean {
  return node === null || node === undefined || node === "" || node === "—";
}

/**
 * The rows at phone width (CRM-Q17b item 7): a two-line card for each row.
 * Line 1 is the first column, the name. Line 2 holds the next cells that
 * have a value, at most `CARD_DETAILS`, with the custom columns last. Each
 * line is cut with an ellipsis, so a card never grows past two lines.
 */
export function RecordCards({
  rows,
  columns,
  extra,
  ctx,
  onOpen,
  cursorId = null,
  pick,
}: {
  rows: Row[];
  columns: ReadonlyArray<{ key: string; label: string }>;
  extra: FieldDef[];
  ctx: CellContext;
  onOpen: (id: string) => void;
  /** The card under the key cursor (CRM-X9). */
  cursorId?: string | null;
  /** The ticks of the rows (CRX 6c). */
  pick?: RowPick;
}) {
  return (
    <ul className="divide-y divide-border/60" aria-label="Records">
      {rows.map((row) => {
        const [first, ...rest] = columns;
        const name = first ? cell(first.key, row, ctx) : String(row.id);
        const details: Array<{ key: string; label: string; node: React.ReactNode }> = [];
        for (const column of rest) {
          const node = cell(column.key, row, ctx);
          if (!blank(node)) details.push({ key: column.key, label: column.label, node });
        }
        for (const def of extra) {
          const value = listCell(row, def);
          if (value.kind !== "empty") {
            details.push({ key: `custom:${def.key}`, label: def.label, node: fieldText(value) });
          }
        }
        return (
          <li key={String(row.id)} className={pick ? "flex" : undefined}>
            {pick && (
              <PickBox
                label={`Select ${rowName(row, first?.key)}`}
                className="w-11 shrink-0"
                checked={pick.has(String(row.id))}
                onChange={() => pick.onToggle(String(row.id))}
              />
            )}
            <button
              type="button"
              {...{ [LIST_ROW_ATTR]: String(row.id) }}
              onClick={() => onOpen(String(row.id))}
              {...(DESIGN_REFRESH ? { "data-rf-crm-row": "" } : {})}
              className={`flex w-full min-w-0 flex-col gap-0.5 px-4 py-2.5 text-left hover:bg-secondary/40 tech-transition ${
                String(row.id) === cursorId ? CURSOR_RING : ""
              }`}
            >
              <span className="block w-full truncate text-sm font-medium text-foreground">{name}</span>
              <span className="flex w-full min-w-0 items-center gap-1.5 overflow-hidden whitespace-nowrap text-[11px] text-muted-foreground">
                {details.length === 0 ? (
                  <span>—</span>
                ) : (
                  details.slice(0, CARD_DETAILS).map((d, i) => (
                    // The status is one or two short words: it keeps its width,
                    // and the longer details give way (CRM-UX-0 P1, task 4593).
                    <span
                      key={d.key}
                      className={`inline-flex items-center gap-1.5 ${d.key === "status_name" ? "shrink-0" : "min-w-0 truncate"}`}
                      title={d.label}
                    >
                      {i > 0 ? <span aria-hidden="true">·</span> : null}
                      <span className="truncate">{d.node}</span>
                    </span>
                  ))
                )}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function ColumnChooser({
  groups,
  chosen,
  onToggle,
  onClose,
}: {
  groups: FieldGroup[];
  chosen: string[];
  onToggle: (key: string) => void;
  onClose: () => void;
}) {
  return (
    <Modal
      open
      onClose={onClose}
      title="Columns"
      description={`Pick up to ${MAX_COLUMNS} fields to show in this list. ${chosen.length} of ${MAX_COLUMNS} chosen.`}
      size="sm"
      closeLabel="Close columns"
      className="max-h-[85vh]"
    >
      <ColumnChoices groups={groups} chosen={chosen} onToggle={onToggle} />
    </Modal>
  );
}

/** The heading of the chosen fields at the top of the Columns control. */
export const CHOSEN_HEADING = "Shown in the list";

/** Why a box of the Columns control is disabled. */
export const FULL_TIP = `The list shows ${MAX_COLUMNS} fields at most. Clear one first.`;

/**
 * The list of the Columns control. A group with a section draws its label
 * as a heading (CRM-C4b). A group with no section draws no heading, so the
 * list of today, one group with no section, draws as before.
 *
 * CRM-Q17b item 6: a search box finds a field by its label. The chosen
 * fields come first, under their own heading. Each field shows "% filled"
 * when the gateway sent a fill number. A box that the limit disables looks
 * disabled: a muted label, the not-allowed cursor and a tip.
 */
export function ColumnChoices({
  groups,
  chosen,
  onToggle,
}: {
  groups: FieldGroup[];
  chosen: string[];
  onToggle: (key: string) => void;
}) {
  const full = chosen.length >= MAX_COLUMNS;
  const baseId = useId();
  const [query, setQuery] = useState("");
  const all = groups.flatMap((group) => group.fields);
  const picked = chosen
    .map((key) => all.find((def) => def.key === key))
    .filter((def): def is FieldDef => def !== undefined && fieldMatches(def, query));
  const rest = groups
    .map((group) => ({
      ...group,
      fields: group.fields.filter((def) => !chosen.includes(def.key) && fieldMatches(def, query)),
    }))
    .filter((group) => group.fields.length > 0);
  const item = (def: FieldDef) => {
    const on = chosen.includes(def.key);
    const off = full && !on;
    const filled = fillLabel(def);
    return (
      <li key={def.key}>
        <label
          className={`flex items-center gap-2 text-xs ${off ? "cursor-not-allowed text-muted-foreground" : "text-foreground"}`}
          title={off ? FULL_TIP : undefined}
        >
          <Checkbox
            checked={on}
            disabled={off}
            className="disabled:bg-muted"
            onChange={() => onToggle(def.key)}
            aria-label={def.label}
          />
          <span className="min-w-0 flex-1 truncate">{def.label}</span>
          {filled ? (
            <span className="shrink-0 text-[10px] tabular-nums text-muted-foreground">{filled}</span>
          ) : null}
        </label>
      </li>
    );
  };
  const chosenId = `${baseId}-chosen`;
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="shrink-0 px-4 pt-4">
        <Input
          icon="Search"
          inputSize="sm"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Find a field"
          aria-label="Find a field"
        />
      </div>
      <ul className="min-h-0 flex-1 space-y-1 overflow-y-auto p-4">
        {picked.length > 0 ? (
          <li key="chosen" role="group" aria-labelledby={chosenId} className="pb-2">
            <span
              id={chosenId}
              className="block text-[10px] font-medium uppercase tracking-wide text-muted-foreground"
            >
              {CHOSEN_HEADING}
            </span>
            <ul className="mt-1 space-y-1">{picked.map(item)}</ul>
          </li>
        ) : null}
        {picked.length === 0 && rest.length === 0 ? (
          <li className="py-4 text-center text-xs text-muted-foreground">No field matches.</li>
        ) : null}
        {rest.flatMap((group) => {
          if (!group.section) return group.fields.map(item);
          // A section is a group with its label as the name (review note).
          const headingId = `${baseId}-${group.section.id}`;
          return [
            <li
              key={`section:${group.section.id}`}
              role="group"
              aria-labelledby={headingId}
              className="pt-2 first:pt-0"
            >
              <span
                id={headingId}
                className="block text-[10px] font-medium uppercase tracking-wide text-muted-foreground"
              >
                {group.section.label}
              </span>
              <ul className="mt-1 space-y-1">{group.fields.map(item)}</ul>
            </li>,
          ];
        })}
      </ul>
    </div>
  );
}
