/**
 * The record parts of the studio kit (STU-CF-R1, task 5547): RecordPanel, ViewSwitcher and
 * FilterBar. They give an app the shape of Projects: a list with Table, Board and Calendar views, a
 * bar to search, filter and sort it, and a side panel for one record. Each is a frame with slots,
 * so a screen can put any UI inside it.
 */
import { isValidElement, useEffect, useState } from "react";
import type { ReactElement, ReactNode } from "react";

import { StageChip } from "@/components/board/StageChip";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { statusAccent } from "@/lib/statusAccent";

import { cx, useControllable } from "./cx";
import { Sheet, SheetContent, SheetFooter, SheetHeader, SheetTitle } from "./dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "./menu";
import { itemOf, kitItems, kitProps } from "./kitProps";
import type { ItemSpec, PartSpec } from "./kitProps";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "./select";
import { Tabs } from "./tabs";
import { TabsContent, TabsList, TabsTrigger } from "./tabsParts";
import "./utilities";

export interface RecordField {
  label: string;
  /** The value, as a node: words, a chip, a person. */
  value: ReactNode;
  /** The editor. A pencil appears, and a click swaps the value for this node. */
  edit?: ReactNode;
}

export interface RecordPanelProps {
  open: boolean;
  /** Runs with false when the member closes the panel: Escape, the Close button, a click outside. Leave both this and `onClose` out and the panel closes itself. */
  onOpenChange?: (open: boolean) => void;
  /** The same as `onOpenChange`, but it runs with no argument and only on a close. */
  onClose?: () => void;
  title: string;
  /** A line under the title, such as the id of the record. */
  subtitle?: string;
  /** The status chip. `tone` is a hue by name, as in the KanbanBoard. */
  status?: { label: string; tone?: string };
  fields?: RecordField[];
  /** More content for the Details tab, under the fields. */
  children?: ReactNode;
  /** The Activity tab, such as a `Timeline`. Leave it out for a panel with no tabs. */
  activity?: ReactNode;
  /** The tab now shown. Leave it out to let the panel keep it. */
  tab?: "details" | "activity";
  onTabChange?: (tab: "details" | "activity") => void;
  /** Buttons in the foot. */
  footer?: ReactNode;
  /** The same as `footer`. */
  actions?: ReactNode;
}

function FieldRow({ field }: { field: RecordField }): ReactElement {
  const [editing, setEditing] = useState(false);
  return (
    <div className="grid grid-cols-3 items-start gap-3 py-2 text-sm">
      <dt className="col-span-1 pt-0.5 text-xs text-muted-foreground">{field.label}</dt>
      <dd className="col-span-2 flex min-w-0 items-start justify-between gap-2 text-foreground">
        <div className="min-w-0 flex-1 break-words">{editing && field.edit ? field.edit : field.value}</div>
        {field.edit ? (
          <Button
            variant="ghost"
            size="icon-xs"
            icon={editing ? "Check" : "Pencil"}
            aria-label={editing ? `Done editing ${field.label}` : `Edit ${field.label}`}
            onClick={() => setEditing(!editing)}
          />
        ) : null}
      </dd>
    </div>
  );
}

/** A panel at the side with the details of one record, like the task drawer of Projects. */
const RECORD_PANEL: PartSpec = {
  known: ["open", "onOpenChange", "onClose", "title", "subtitle", "status", "fields", "children", "activity", "tab", "onTabChange", "footer"],
  aliases: { actions: "footer", description: "subtitle" },
  hint: "Use open, onOpenChange, title, subtitle, status, fields, activity, footer and children.",
};

/** True for a value that React can draw: text, a number, an element, nothing, or a list of these. */
export function isDrawable(v: unknown): boolean {
  if (v === null || v === undefined || typeof v === "boolean" || typeof v === "string" || typeof v === "number") return true;
  if (isValidElement(v)) return true;
  return Array.isArray(v) && v.every(isDrawable);
}

/**
 * A slot of the panel, or nothing when the screen put data in it (task 6681). Round 5: a screen gave `activity` the
 * rows of a history read, `[{history, next}]`. React threw "Objects are not valid as a React child", and the whole
 * screen showed "The screen did not load", so Approve and Pay were out of reach. Now the panel draws the rest and
 * logs one line that names the slot. The end-of-build check sees that line only when its walk opens the panel; it
 * opens no record today (task 6667 takes that).
 */
export function slotOf(prop: string, v: unknown): ReactNode {
  if (isDrawable(v)) return v as ReactNode;
  console.error(`RecordPanel: \`${prop}\` holds data, not something to draw. Draw the rows first, such as a list or a Timeline; the panel shows the rest.`);
  return null;
}

export function RecordPanel(raw: RecordPanelProps): ReactElement {
  const { open, onOpenChange, onClose, title, subtitle, status, fields = [], children, activity, tab, onTabChange, footer } = kitProps("RecordPanel", raw, RECORD_PANEL);
  // A screen may give no handler. The panel then closes itself (Escape, the Close button, a click outside) until `open` goes false or the title changes.
  const [dismissed, setDismissed] = useState(false);
  useEffect(() => {
    if (!open) setDismissed(false);
  }, [open]);
  useEffect(() => setDismissed(false), [title]);
  const change = (next: boolean) => {
    onOpenChange?.(next);
    if (!next) onClose?.();
    if (!next && !onOpenChange && !onClose) setDismissed(true);
  };
  const [current, setCurrent] = useControllable<string>(tab, "details", onTabChange as ((t: string) => void) | undefined);
  const accent = status ? statusAccent({ color: status.tone, name: status.label }) : null;
  const details = (
    <>
      {fields.length > 0 ? (
        <dl className="divide-y divide-border">
          {fields.map((f) => (
            <FieldRow key={f.label} field={f} />
          ))}
        </dl>
      ) : null}
      {slotOf("children", children)}
    </>
  );
  return (
    <Sheet open={open && !dismissed} onOpenChange={change}>
      <SheetContent>
        <SheetHeader>
          <div className="flex flex-wrap items-center gap-2 pr-8">
            {accent && status ? <StageChip accent={accent} title={status.label} /> : null}
            {subtitle ? <span className="text-xs text-muted-foreground">{subtitle}</span> : null}
          </div>
          <SheetTitle>{title}</SheetTitle>
        </SheetHeader>
        {activity !== undefined ? (
          <Tabs value={current} onValueChange={setCurrent}>
            <TabsList>
              <TabsTrigger value="details">Details</TabsTrigger>
              <TabsTrigger value="activity">Activity</TabsTrigger>
            </TabsList>
            <TabsContent value="details">{details}</TabsContent>
            <TabsContent value="activity">{slotOf("activity", activity)}</TabsContent>
          </Tabs>
        ) : (
          details
        )}
        {footer ? <SheetFooter className="mt-auto border-t border-border pt-3">{slotOf("footer", footer)}</SheetFooter> : null}
      </SheetContent>
    </Sheet>
  );
}

export interface ViewDef {
  id: string;
  label: string;
  /** The name of an icon. */
  icon?: string;
  count?: number;
}

export const DEFAULT_VIEWS: readonly ViewDef[] = [
  { id: "table", label: "Table", icon: "Table2" },
  { id: "board", label: "Board", icon: "Columns3" },
  { id: "calendar", label: "Calendar", icon: "Calendar" },
];

export interface ViewSwitcherProps {
  /** The views. Default: Table, Board and Calendar. */
  views?: readonly ViewDef[];
  value?: string;
  defaultValue?: string;
  onValueChange?: (id: string) => void;
  /** At the right: the "New" button, or any control. */
  actions?: ReactNode;
  className?: string;
  /** The same as `views`. A view is `{ id, label }`, and `value` works for `id`. */
  options?: readonly ViewDef[];
  /** The same as `onValueChange`. */
  onChange?: (id: string) => void;
}

const VIEW_SWITCHER: PartSpec = {
  known: ["views", "value", "defaultValue", "onValueChange", "actions", "className"],
  aliases: {
    options: "views", tabs: "views", items: "views",
    onChange: "onValueChange", onSelect: "onValueChange", onTabChange: "onValueChange",
    active: "value", selected: "value", current: "value",
  },
  hint: "Use views (an array of {id, label, icon?}), value, onValueChange(id) and actions.",
};

const VIEW_ITEM: ItemSpec = {
  known: ["id", "value", "key", "label", "title", "name", "icon", "count"],
  aliases: {},
  hint: "Use {id, label, icon?, count?}.",
};

/** The view tabs of a list, with a slot at the right for the "New" button. */
export function ViewSwitcher(raw: ViewSwitcherProps): ReactElement {
  const { views: given = DEFAULT_VIEWS, value, defaultValue, onValueChange, actions, className } = kitProps("ViewSwitcher", raw, VIEW_SWITCHER);
  const views = kitItems("ViewSwitcher", given, VIEW_ITEM).map((v) => itemOf<ViewDef>(v, ["id", "value", "key"], ["label", "title", "name"]) as ViewDef);
  const [current, setCurrent] = useControllable<string>(value, defaultValue ?? views[0]?.id ?? "", onValueChange);
  return (
    <div className={cx("flex flex-wrap items-center justify-between gap-2 border-b border-border", className)}>
      <div className="min-w-0 overflow-x-auto">
        <Tabs tabs={views.map((v) => ({ id: v.id, label: v.label, icon: v.icon, count: v.count }))} activeTab={current} onTabChange={setCurrent} variant="underline" />
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-2 pb-1">{actions}</div> : null}
    </div>
  );
}

export interface FilterChipDef {
  id: string;
  label: string;
  /** On when the filter is applied. */
  active?: boolean;
  count?: number;
  /**
   * With `options`, the filter is a pick list, not a chip: `value` is the pick and `onChange(value)` runs on a pick.
   * An option is a text, or `{ value, label }`.
   */
  options?: readonly (string | { value: string; label?: string })[];
  value?: string;
  onChange?: (value: string) => void;
}

export interface SortOption {
  id: string;
  label: string;
}

export interface FilterBarProps {
  search?: string;
  onSearchChange?: (value: string) => void;
  searchPlaceholder?: string;
  filters?: FilterChipDef[];
  onFilterToggle?: (id: string) => void;
  sort?: { options: SortOption[]; value: string; onChange: (id: string) => void };
  /** At the right: the "New" button, or any control. */
  actions?: ReactNode;
  /** Any control, such as a `Select`, drawn after the filters. */
  children?: ReactNode;
  className?: string;
  /** The same as `onSearchChange`. */
  onSearch?: (value: string) => void;
}

const FILTER_BAR: PartSpec = {
  known: ["search", "onSearchChange", "searchPlaceholder", "filters", "onFilterToggle", "sort", "actions", "children", "className"],
  aliases: {
    onSearch: "onSearchChange", onQueryChange: "onSearchChange", query: "search", value: "search", placeholder: "searchPlaceholder",
    onFilter: "onFilterToggle",
  },
  hint: "Use search, onSearchChange(text), searchPlaceholder, filters (chips {id, label, active} or pick lists {id, label, value, options, onChange}), sort, actions and children.",
};

/** A search box, filter chips, a sort menu and a slot for "New". */
export function FilterBar(raw: FilterBarProps): ReactElement {
  const { search, onSearchChange, searchPlaceholder = "Search", filters = [], onFilterToggle, sort, actions, children, className } = kitProps("FilterBar", raw, FILTER_BAR);
  const sortLabel = sort?.options.find((o) => o.id === sort.value)?.label;
  return (
    <div data-cc-chrome="" className={cx("flex flex-wrap items-center gap-2", className)}>
      {onSearchChange ? (
        <div className="w-full sm:w-64">
          <Input icon="Search" data-cc-search="" value={search ?? ""} placeholder={searchPlaceholder} aria-label={searchPlaceholder} onChange={(e) => onSearchChange(e.target.value)} />
        </div>
      ) : null}
      {filters.filter((f) => f.options).map((f) => (
        <Select key={f.id} value={f.value} onValueChange={(v) => f.onChange?.(v)}>
          <SelectTrigger aria-label={f.label} className="w-40">
            <SelectValue placeholder={f.label} />
          </SelectTrigger>
          <SelectContent>
            {(f.options ?? []).map((o) => {
              const opt = typeof o === "string" ? { value: o, label: o } : { value: o.value, label: o.label ?? o.value };
              return <SelectItem key={opt.value} value={opt.value}>{opt.label}</SelectItem>;
            })}
          </SelectContent>
        </Select>
      ))}
      {children}
      {filters.filter((f) => !f.options).map((f) => (
        <button
          key={f.id}
          type="button"
          aria-pressed={!!f.active}
          onClick={() => onFilterToggle?.(f.id)}
          className={cx(
            "tech-transition inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium",
            f.active ? "border-primary/40 bg-primary/10 text-primary" : "border-border bg-card text-muted-foreground hover:text-foreground",
          )}
        >
          {f.label}
          {f.count !== undefined ? <span className="tabular-nums opacity-70">{f.count}</span> : null}
        </button>
      ))}
      <div className="ml-auto flex items-center gap-2">
        {sort ? (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="secondary" size="sm" icon="ArrowUpDown">
                Sort{sortLabel ? `: ${sortLabel}` : ""}
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuLabel>Sort by</DropdownMenuLabel>
              {sort.options.map((o) => (
                <DropdownMenuItem key={o.id} onSelect={() => sort.onChange(o.id)}>
                  <span className="flex w-full items-center justify-between gap-3">
                    {o.label}
                    {o.id === sort.value ? <Icon name="Check" size={12} /> : null}
                  </span>
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        ) : null}
        {actions}
      </div>
    </div>
  );
}
