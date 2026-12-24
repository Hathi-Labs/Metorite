"use client";

/**
 * `DataGrid`: the `dataGrid` template, and the grid of the Table and the Sheet
 * of Studio. It moved here from `genUITemplates.tsx` (task 4883) with no copy
 * left there, so the kit of a custom screen can hold the Table.
 *
 * ⚠️ This file imports no chat renderer, no router and nothing that fetches.
 * A cell draws through `ValueChip`, not through `ValueElement`. Fence:
 * `lib/studio/studioKitClosure.test.ts`.
 */

import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState } from "react";

import {
  CARD_BOX,
  CELL,
  G_FRAME,
  G_NESTED,
  MUTED,
  T_BLUE,
  TIcon,
  TemplateBody,
  TemplateHead,
  arr,
  str,
  taskHref,
} from "@/components/genui/templateFrame";
import Icon from "@/components/Icon";
import ValueChip from "@/components/ValueChip";
import Button from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import EntityPill from "@/components/ui/EntityPill";
import { Input } from "@/components/ui/Input";
import {
  type CellKind,
  type GridColumn,
  type GridLayout,
  cellText,
  gridColumns,
  gridLabels,
  gridLayout,
  isEmptyCell,
  splitMany,
} from "@/lib/dataGridLayout";
import { useFloor } from "@/lib/floorContext";
import { hasMoreToTheRight } from "@/lib/scrollCue";
import { statusAccent } from "@/lib/statusAccent";

type Data = Record<string, unknown>;

/**
 * A date cell (`2026-09-30`, or a date and a time) never wraps (WS-27bm S9).
 * In the 26rem rail the column was narrow enough that the browser broke the
 * date at a hyphen, and "2026-09-" sat above "30". Exported for its test.
 */
export function isDateCell(cell: unknown): boolean {
  return /^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?$/.test(str(cell).trim());
}

/**
 * A person as a chip, through the one value chip (`ValueChip`). It
 * owns the `agent:` rule and `personOf`, so the board, the grid and a card
 * draw a person the same way (review round 1, AGENTS.md rule 4).
 */
export function PersonChip({ text }: { text: string }) {
  return <ValueChip item={{ text, named: true }} kind="person" />;
}

/**
 * One cell, drawn by its kind (`lib/dataGridLayout.ts` rule 1). A status
 * draws here, because its colour can come from a hidden category cell. Every
 * other kind draws through `ValueChip`, the one value chip.
 */
function GridCell({ kind, cell, category, muted, linked }: { kind: CellKind; cell: unknown; category?: unknown; muted?: boolean; linked?: boolean }) {
  // SHARE-2c-2: a value that the server kept back is a muted word in each kind of column. In the link of a row it
  // takes the colour of the link, so the member sees that the record opens.
  if (muted) return <span style={linked ? undefined : { color: "var(--muted-foreground)" }}>{cellText(cell)}</span>;
  if (isEmptyCell(cell)) {
    return <span style={{ color: "var(--muted-foreground)" }}>{kind === "text" ? cellText(cell) : ""}</span>;
  }
  const text = cellText(cell).trim();
  if (kind === "status") {
    return (
      <EntityPill fit kind="status" label={text}
        accent={statusAccent({ category: category == null ? undefined : cellText(category), name: text })} />
    );
  }
  if (kind === "tag" || kind === "person") {
    return (
      <span style={{ display: "inline-flex", flexWrap: "wrap", gap: 4, maxWidth: "100%" }}>
        {splitMany(cell).map((v, i) => <ValueChip key={i} item={{ text: v, named: true }} kind={kind} />)}
      </span>
    );
  }
  if (kind === "text") return <>{text}</>;
  return <ValueChip item={{ text, named: true }} kind={kind} />;
}

/** The kinds whose cell never wraps: a short value or one chip. */
const NOWRAP: ReadonlySet<CellKind> = new Set(["status", "category", "date"]);

/** The root font size in px, so the stack threshold follows the density. */
function rootRemPx(): number {
  if (typeof window === "undefined") return 16;
  const px = parseFloat(window.getComputedStyle(document.documentElement).fontSize);
  return Number.isFinite(px) && px > 0 ? px : 16;
}

const useIsoLayoutEffect = typeof window === "undefined" ? useEffect : useLayoutEffect;

/**
 * The touch height of the cell edit button, in the floor view of a Studio app
 * only (STU-D23a-2, `lib/floorContext.ts`). A chat card and every other grid
 * draw the button with the classes it always had, also on a phone.
 */
export const CELL_EDIT_FLOOR = " pointer-coarse:min-h-10";

/**
 * The cell editing of a Studio Table (STU-D2b). A grid with no `edit` draws as
 * it always did. `components/studio/StudioTable.tsx` supplies one, and the
 * store behind it is `lib/studio/inlineEdit.ts`. A row with no `id` never edits.
 */
export interface GridEdit {
  /** Can the cells of column `index` edit? */
  can(index: number): boolean;
  /** The editor that replaces the cell, or null to draw the cell with an edit button. */
  editor(rowId: string, index: number): React.ReactNode | null;
  /** The member asked to edit this cell. */
  open(rowId: string, index: number): void;
  /** Is a save of this cell in flight? */
  pending(rowId: string, index: number): boolean;
}

/**
 * The end of a row of a Studio Table (STU task 4849): the row action buttons. A grid with no
 * `rowEnd` draws as it always did. `label` names the column for a screen reader.
 */
export interface GridRowEnd {
  label: string;
  /** The controls of the row, or null to draw nothing. */
  render(rowId: string): React.ReactNode | null;
}

/**
 * The row selection of a Studio Table with a bulk bar (STU-LY-2b). A grid with no `select`
 * draws as it always did. A row with no `id` takes no checkbox. The "Filter rows" box hides rows
 * and keeps their ticks, so `bar` gets the ids that the rows show now and can count the hidden ones.
 */
export interface GridSelect {
  selected(rowId: string): boolean;
  toggle(rowId: string): void;
  /** No tick may change now, because a run is in flight. */
  disabled?: boolean;
  /** The words of the checkbox of a row. */
  label(rowId: string): string;
  /** The part above the rows. */
  bar(shown: ReadonlySet<string>): React.ReactNode;
}

/**
 * The `dataGrid` template. It draws a table where the box is wide enough,
 * and stacked rows where it is not (`lib/dataGridLayout.ts`). `layout` fixes
 * one of the two, for a test. The data may also carry `kinds`, one card kind
 * per column (`task_dataset` sends them). Without them, each column takes
 * the kind of its card label.
 */
/**
 * The row of a grid whose item is open beside it (STU-LY-6c, the list of a queue). The grid marks that
 * row. `null`, the default, marks no row, so every other grid draws as it did.
 */
export const GridCurrentRow = createContext<string | null>(null);

/** The mark of the current row: a tint and a bar at its start, so colour is not the one sign. */
const CURRENT_ROW = {
  background: "color-mix(in srgb, var(--primary) 10%, transparent)",
  boxShadow: "inset 3px 0 0 var(--primary)",
} as const;

export function DataGrid({ data, layout, edit, nested, rowEnd, select }: { data: Data; layout?: GridLayout; edit?: GridEdit; nested?: boolean; rowEnd?: GridRowEnd; select?: GridSelect }) {
  const kinds = Array.isArray(data.kinds)
    ? data.kinds.map((k) => (typeof k === "string" ? k : undefined))
    : undefined;
  const rows = arr(data.rows).map((r) => (r ?? {}) as Data);
  // A cell past the last label gets a "Column N" label, and never drops.
  const labels = gridLabels(arr(data.columns).map((c) => str(c)), rows);
  const { shown, categoryAt, primaryAt } = gridColumns(labels, kinds);
  const base = str(data.openBase, "/projects?task=");
  const currentId = useContext(GridCurrentRow);
  const isCurrent = (r: Data) => currentId !== null && str(r.id) === currentId;
  const [sort, setSort] = useState<{ col: number; dir: 1 | -1 } | null>(null);
  // `data.sortable: false` draws no header that sorts the rows in the browser. The list of a queue keeps
  // the order of its read, so Previous and Next of the item follow the list (STU-LY-6b).
  const sortable = data.sortable !== false;
  // A Studio table (`data.filterable`) shows a box that keeps the rows whose
  // cells hold the typed words (STU-D2a). Other grids draw as they did.
  const filterable = data.filterable === true;
  const [filter, setFilter] = useState("");
  const query = filterable ? filter.trim().toLowerCase() : "";
  const kept = query
    ? rows.filter((r) => arr(r.cells).some((c) => cellText(c).toLowerCase().includes(query)))
    : rows;
  const boxRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [more, setMore] = useState(false);
  const floor = useFloor();
  const mode = layout ?? gridLayout(width, shown, rootRemPx());
  useIsoLayoutEffect(() => {
    const el = boxRef.current;
    if (!el || layout) return;
    const measure = () => setWidth(el.clientWidth);
    measure();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    observer?.observe(el);
    return () => observer?.disconnect();
  }, [layout]);
  // The cue while columns sit off to the right (`lib/scrollCue.ts`): a
  // column is never cut at the edge with nothing to say the table scrolls.
  useEffect(() => {
    const el = scrollRef.current;
    if (!el || mode !== "table") return;
    const check = () => setMore(hasMoreToTheRight(el.scrollWidth, el.clientWidth, el.scrollLeft));
    check();
    el.addEventListener("scroll", check, { passive: true });
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(check);
    observer?.observe(el);
    return () => {
      el.removeEventListener("scroll", check);
      observer?.disconnect();
    };
  }, [mode, kept.length]);
  const sorted = sort && sortable
    ? [...kept].sort((a, b) => {
      const av = arr(a.cells)[sort.col];
      const bv = arr(b.cells)[sort.col];
      const an = typeof av === "number" ? av : parseFloat(cellText(av));
      const bn = typeof bv === "number" ? bv : parseFloat(cellText(bv));
      if (Number.isFinite(an) && Number.isFinite(bn)) return (an - bn) * sort.dir;
      return cellText(av).localeCompare(cellText(bv)) * sort.dir;
    })
    : kept;
  // A cell that edits shows its editor, or a button that opens it (STU-D2b). In the floor view
  // of a Studio app the button takes the touch height (STU-D23a-2). Elsewhere its classes stay.
  const cellEditClass = `min-h-5 w-full min-w-8 cursor-text text-left${floor ? CELL_EDIT_FLOOR : ""}`;
  const withEdit = (r: Data, c: GridColumn, plain: React.ReactNode): React.ReactNode => {
    const id = str(r.id);
    if (!edit || !id || !edit.can(c.index)) return plain;
    const editor = edit.editor(id, c.index);
    if (editor !== null) return editor;
    const busy = edit.pending(id, c.index);
    return (
      <Button type="button" variant="text" size="none" radius="keep" layout="block" data-cell-edit=""
        aria-label={`Edit ${c.label}`} aria-busy={busy || undefined} disabled={busy}
        onClick={() => edit.open(id, c.index)} style={{ color: "inherit" }}
        className={cellEditClass}>
        {isEmptyCell(arr(r.cells)[c.index]) ? <span style={{ color: "var(--muted-foreground)" }}>—</span> : plain}
        {/* A quiet pencil says the cell edits. It needs no hover, so touch sees it too. */}
        <span data-edit-mark="" aria-hidden="true"
          style={{ display: "inline-block", marginLeft: 4, verticalAlign: "middle", opacity: 0.45 }}>
          <Icon name="Pencil" size={10} />
        </span>
      </Button>
    );
  };
  const cellOf = (r: Data, c: GridColumn) => withEdit(r, c, (
    <GridCell kind={c.kind} cell={arr(r.cells)[c.index]} muted={arr(r.muted).includes(c.index)}
      category={categoryAt >= 0 ? arr(r.cells)[categoryAt] : undefined} />
  ));
  const titleOf = (r: Data) => {
    // An empty `openBase` means "no link": a Studio record id is a UUID, and `base + id` would be a bad relative link.
    const href = base ? taskHref(r.id, base) : null;
    // The title draws by its column's kind: a groups table by stage puts the
    // stage first, and it reads as its label, never the key (review round 1).
    const kind = shown.find((c) => c.index === primaryAt)?.kind ?? "text";
    const cell = <GridCell kind={kind} cell={arr(r.cells)[primaryAt]} muted={arr(r.muted).includes(primaryAt)} linked={href !== null}
      category={categoryAt >= 0 ? arr(r.cells)[categoryAt] : undefined} />;
    const plain = href ? <a href={href} style={{ color: "var(--primary)", textDecoration: "none" }}>{cell}</a> : cell;
    const primary = shown.find((c) => c.index === primaryAt);
    return primary ? withEdit(r, primary, plain) : plain;
  };
  const lead = shown.find((c) => c.role === "lead");
  // STU-LY-2b: the tick of one row. It sits outside the title link and the cell edit button, so a
  // press selects only. On touch the label is a target of 44 px.
  const tick = (r: Data) => {
    const id = str(r.id);
    if (!select || !id) return null;
    return (
      <label data-row-select="" className="inline-flex cursor-pointer items-center justify-center pointer-coarse:min-h-11 pointer-coarse:min-w-11">
        <Checkbox checked={select.selected(id)} disabled={select.disabled}
          onChange={() => select.toggle(id)} aria-label={select.label(id)} />
      </label>
    );
  };
  const extraCols = (rowEnd ? 1 : 0) + (select ? 1 : 0);
  return (
    <div ref={boxRef} data-grid-layout={mode} className={`${nested ? G_NESTED : G_FRAME} ${T_BLUE}`} style={CARD_BOX}>
      <TemplateHead icon="table-2" title={data.title != null ? str(data.title) : null} />
      <TemplateBody>
      {filterable && (
        <div style={{ marginBottom: 6 }}>
          <Input inputSize="sm" icon="Search" value={filter} placeholder="Filter rows"
            aria-label="Filter rows" onChange={(e) => setFilter(e.target.value)} />
        </div>
      )}
      {select ? select.bar(new Set(kept.map((r) => str(r.id)).filter(Boolean))) : null}
      {mode === "stacked" ? (
        <div style={{ maxHeight: 420, overflowY: "auto" }}>
          {kept.map((r, i) => {
            const facts = shown.filter((c) => c.role === "secondary" && !isEmptyCell(arr(r.cells)[c.index]));
            const body = (
              <>
                <div style={{ ...CELL, overflowWrap: "anywhere" }}>
                  {lead && <span style={{ ...MUTED, marginRight: 4 }}>{cellText(arr(r.cells)[lead.index])}</span>}
                  {titleOf(r)}
                </div>
                {facts.length > 0 && (
                  <div style={{ ...CELL, display: "flex", flexWrap: "wrap", alignItems: "center", gap: "4px 10px", marginTop: 3 }}>
                    {facts.map((c) => (
                      c.kind === "text" || c.kind === "date" ? (
                        <span key={c.index} data-grid-fact="" style={{ overflowWrap: "anywhere" }}>
                          <span style={MUTED}>{c.label} </span>{cellOf(r, c)}
                        </span>
                      ) : (
                        <span key={c.index} title={c.label} style={{ display: "inline-flex", maxWidth: "100%" }}>
                          {cellOf(r, c)}
                        </span>
                      )
                    ))}
                  </div>
                )}
                {rowEnd && str(r.id) ? (
                  <div data-row-end="" style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 4 }}>
                    {rowEnd.render(str(r.id))}
                  </div>
                ) : null}
              </>
            );
            return (
              <div key={str(r.id) || i} data-grid-row="" aria-current={isCurrent(r) ? "true" : undefined}
                style={{ padding: "6px 0", borderBottom: i < kept.length - 1 ? "1px solid var(--border)" : "none",
                  ...(isCurrent(r) ? { ...CURRENT_ROW, paddingLeft: 8 } : {}),
                  ...(select ? { display: "flex", gap: 8, alignItems: "flex-start" } : {}) }}>
                {select ? <>{tick(r)}<div style={{ flex: 1, minWidth: 0 }}>{body}</div></> : body}
              </div>
            );
          })}
          {kept.length === 0 && <div style={{ ...MUTED, padding: 8 }}>{query ? "No rows match." : "No rows."}</div>}
        </div>
      ) : (
        <>
          <div ref={scrollRef} className="glass:rounded-[10px] glass:ring-1 glass:ring-border" style={{ overflowX: "auto", maxHeight: 420, overflowY: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse" }}>
              <thead>
                <tr>
                  {select && (
                    <th style={{ ...MUTED, width: 1, padding: "4px 6px", borderBottom: "1px solid var(--border)", position: "sticky",
                      top: 0, zIndex: 1, background: "var(--card)" }}>
                      <span className="sr-only">Select</span>
                    </th>
                  )}
                  {shown.map((c) => (
                    <th key={c.index} onClick={sortable ? () => setSort((s) =>
                      s && s.col === c.index ? { col: c.index, dir: s.dir === 1 ? -1 : 1 } : { col: c.index, dir: 1 }) : undefined}
                      style={{ ...MUTED, textAlign: "left", padding: "4px 6px", cursor: sortable ? "pointer" : "default",
                        borderBottom: "1px solid var(--border)", position: "sticky", top: 0, zIndex: 1,
                        background: "var(--card)", userSelect: "none", whiteSpace: "nowrap" }}>
                      {c.label}{sort && sortable && sort.col === c.index ? (sort.dir === 1 ? " ↑" : " ↓") : ""}
                    </th>
                  ))}
                  {rowEnd && (
                    <th style={{ ...MUTED, padding: "4px 6px", borderBottom: "1px solid var(--border)", position: "sticky",
                      top: 0, zIndex: 1, background: "var(--card)" }}>
                      <span className="sr-only">{rowEnd.label}</span>
                    </th>
                  )}
                </tr>
              </thead>
              <tbody>
                {sorted.map((r, i) => (
                  <tr key={str(r.id) || i} aria-current={isCurrent(r) ? "true" : undefined}
                    style={{ borderBottom: "1px solid var(--border)", ...(isCurrent(r) ? CURRENT_ROW : {}) }}>
                    {select && (
                      <td data-row-select-cell="" style={{ ...CELL, padding: "5px 6px", verticalAlign: "top" }}>{tick(r)}</td>
                    )}
                    {shown.map((c) => {
                      const cell = arr(r.cells)[c.index];
                      const nowrap = c.role === "lead" || NOWRAP.has(c.kind) || isDateCell(cell);
                      return (
                        <td key={c.index} style={{ ...CELL, padding: "5px 6px", verticalAlign: "top",
                          ...(c.role === "primary" ? { minWidth: "10rem", overflowWrap: "anywhere" as const } : {}),
                          ...(nowrap ? { whiteSpace: "nowrap" as const } : {}) }}>
                          {c.role === "primary" ? titleOf(r) : cellOf(r, c)}
                        </td>
                      );
                    })}
                    {rowEnd && (
                      <td data-row-end="" style={{ ...CELL, padding: "5px 6px", verticalAlign: "top", whiteSpace: "nowrap", textAlign: "right" }}>
                        {str(r.id) ? rowEnd.render(str(r.id)) : null}
                      </td>
                    )}
                  </tr>
                ))}
                {sorted.length === 0 && (
                  <tr><td colSpan={Math.max(1, shown.length + extraCols)} style={{ ...MUTED, padding: 8 }}>{query ? "No rows match." : "No rows."}</td></tr>
                )}
              </tbody>
            </table>
          </div>
          {more && (
            <div data-grid-more="" style={{ ...MUTED, display: "flex", justifyContent: "flex-end", alignItems: "center", gap: 4, marginTop: 4 }}>
              More columns to the right <TIcon name="arrow-right" size={12} color="var(--muted-foreground)" />
            </div>
          )}
        </>
      )}
      </TemplateBody>
    </div>
  );
}
