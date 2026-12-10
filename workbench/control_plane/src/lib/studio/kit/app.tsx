/**
 * The app parts of the studio kit (STU-CF-R1): AppShell, PageHeader, StatTile, EmptyState and
 * FileDrop. They give a small app its frame: a left list of pages, a header, number tiles, an
 * empty page and a place to drop files. Each draws with the parts and tokens of the app.
 */
import { useRef, useState } from "react";
import type { DragEvent, ReactElement, ReactNode } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import RailRow from "@/components/ui/RailRow";

import { cx, useControllable } from "./cx";
import "./utilities";
import { filesFrom } from "./fileDropModel";
import { formatMoney, isMoney } from "./format";
import type { MoneyValue } from "./format";
import { itemOf, kitItems, kitProps } from "./kitProps";
import type { ItemSpec, PartSpec } from "./kitProps";

export interface AppNavItem {
  id: string;
  label: string;
  /** The name of an icon. */
  icon?: string;
  /** A count or a word at the right of the row. */
  meta?: ReactNode;
}

export interface AppShellProps {
  /** The pages of the app, as a list at the left. Each is `{ id, label, icon?, meta? }`. `value` for `id`, and `badge` for `meta`, work too. */
  nav?: AppNavItem[];
  /** The same as `nav`. */
  items?: AppNavItem[];
  /** The label of the top bar. Default: the label of the active page. */
  pageTitle?: string;
  /** The NAME OF THE APP, above the list. Never the page label: the header draws the page label once. */
  title?: string;
  /** Buttons at the right of the top bar. */
  actions?: ReactNode;
  /** The page now shown. Leave it out to let the shell keep it. */
  active?: string;
  onNavigate?: (id: string) => void;
  /** The same as `active`. */
  activeNav?: string;
  /** The same as `onNavigate`. */
  onNav?: (id: string) => void;
  /** The same as `onNavigate`. */
  onNavChange?: (id: string) => void;
  /** The page. A function gets the id of the active page. */
  children?: ReactNode | ((active: string) => ReactNode);
  className?: string;
}

const APP_SHELL: PartSpec = {
  known: ["nav", "title", "pageTitle", "actions", "active", "onNavigate", "children", "className"],
  aliases: {
    items: "nav", navItems: "nav",
    activeNav: "active", value: "active", selected: "active",
    onNav: "onNavigate", onNavChange: "onNavigate", onSelect: "onNavigate", onChange: "onNavigate", onValueChange: "onNavigate",
  },
  hint: "Use nav (an array of {id, label, icon?, meta?}), title, actions, active and onNavigate(id).",
};

const NAV_ITEM: ItemSpec = {
  known: ["id", "value", "key", "label", "title", "name", "icon", "meta", "badge", "count"],
  aliases: {},
  hint: "Use {id, label, icon?, meta?}.",
};

export function AppShell(raw: AppShellProps): ReactElement {
  const { nav: given, items, title, pageTitle, actions, active, onNavigate, children, className } = kitProps("AppShell", raw, APP_SHELL);
  const nav = kitItems("AppShell", given ?? items ?? [], NAV_ITEM).map((n) => {
    const item = itemOf<AppNavItem>(n, ["id", "value", "key"], ["label", "title", "name"]);
    const o = n as unknown as Record<string, unknown>;
    return { ...item, id: item.id ?? "", label: item.label ?? "", meta: item.meta ?? (o?.badge as ReactNode) ?? (o?.count as ReactNode) };
  });
  const [current, setCurrent] = useControllable<string>(active, nav[0]?.id ?? "", onNavigate);
  const page = nav.find((n) => n.id === current);
  const headerText = pageTitle ?? page?.label ?? title;
  // `title` is the NAME OF THE APP and the header holds the page label, once. A `title` that repeats the label of ANY
  // page would draw the same words twice on that page, so the sidebar leaves it out on each page (task 5761). Leaving
  // it out on that page only would move the list under the pointer of the member.
  const sameWords = (a?: string, b?: ReactNode) => typeof a === "string" && typeof b === "string" && a.trim().toLowerCase() === b.trim().toLowerCase();
  const repeats = sameWords(title, headerText) || nav.some((n) => sameWords(title, n.label));
  const appName = title !== undefined && !repeats ? title : undefined;
  return (
    // The shell answers the width of its own box, not of the screen: a container query. The Studio
    // frame, a phone and a split pane all give the box a width of their own. Side by side from 40rem.
    <div className={cx("@container w-full", className)}>
      <div className="flex min-h-dvh w-full flex-col bg-background text-foreground @[40rem]:flex-row">
      <nav data-cc-chrome="" aria-label={title ?? "Pages"} className="flex shrink-0 flex-col gap-1 border-b border-border bg-card/50 p-2 @[40rem]:w-56 @[40rem]:border-b-0 @[40rem]:border-r">
        {appName ? <div data-cc-title="" className="truncate px-2 py-1.5 text-sm font-semibold text-foreground">{appName}</div> : null}
        <div className="flex gap-0.5 overflow-x-auto @[40rem]:flex-col @[40rem]:overflow-visible">
          {nav.map((n) => (
            <div key={n.id} className="shrink-0 @[40rem]:shrink">
              <RailRow
                label={n.label}
                icon={n.icon ? <Icon name={n.icon} size={14} /> : undefined}
                meta={n.meta}
                selected={n.id === current}
                onSelect={() => setCurrent(n.id)}
                // The author check opens each page by this mark (task 5761). A nav item only switches the page.
                buttonProps={{ ["data-cc-view" as string]: n.label, ["data-cc-selected" as string]: String(n.id === current) } as never}
              />
            </div>
          ))}
        </div>
      </nav>
      <div className="flex min-w-0 flex-1 flex-col">
        <header data-cc-chrome="" className="flex min-h-12 items-center justify-between gap-2 border-b border-border px-4 py-2">
          <h2 data-cc-title="" className="truncate text-sm font-medium text-foreground">{headerText}</h2>
          <div className="flex shrink-0 items-center gap-2">{actions}</div>
        </header>
        <main className="min-w-0 flex-1 p-4 @[40rem]:p-6">{typeof children === "function" ? children(current) : children}</main>
      </div>
      </div>
    </div>
  );
}

export interface PageHeaderProps {
  title: string;
  description?: string;
  /** The same as `description`. */
  subtitle?: string;
  actions?: ReactNode;
  className?: string;
}

const PAGE_HEADER: PartSpec = {
  known: ["title", "description", "actions", "className"],
  aliases: { subtitle: "description", message: "description" },
  hint: "Use title, description, actions and className.",
};

export function PageHeader(raw: PageHeaderProps): ReactElement {
  const { title, description, actions, className } = kitProps("PageHeader", raw, PAGE_HEADER);
  return (
    <div data-cc-chrome="" className={cx("mb-4 flex flex-wrap items-start justify-between gap-3", className)}>
      <div className="min-w-0">
        {/* An h2, as each page heading of the app: the screen sits under the bar of the app (pageHeading.test.ts). */}
        <h2 data-cc-title="" className="text-xl font-semibold text-foreground">{title}</h2>
        {description ? <p className="mt-1 text-sm text-muted-foreground">{description}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
    </div>
  );
}

export interface KitStatTileProps {
  label: string;
  /** A text, a number, or money: the `{ minor, currency }` of the store shows as ₹1.25 L. */
  value: string | number | MoneyValue;
  /** A change: a number, or text such as "+12%". */
  delta?: string | number;
  /** The words after the change, such as "vs last week". */
  deltaLabel?: string;
  unit?: string;
  /** The name of an icon. */
  icon?: string;
  /** False when a rise is bad, such as a cost. Default: a rise is good. */
  good?: boolean;
  /** A quiet line under the value, such as "of 12 parts". */
  hint?: string;
  className?: string;
}

/** The sign of a change: a number as it is, text such as "+12%" or "-3%" by its first mark. Null for none. */
export function deltaSign(delta: string | number | undefined): 1 | -1 | 0 | null {
  if (delta === undefined || delta === null || delta === "") return null;
  const n = typeof delta === "number" ? delta : Number.parseFloat(String(delta).replace(/^[−▼]/, "-").replace(/^[▲+]/, ""));
  if (!Number.isFinite(n) || n === 0) return 0;
  return n > 0 ? 1 : -1;
}

const STAT_TILE: PartSpec = {
  known: ["label", "value", "delta", "deltaLabel", "unit", "icon", "good", "hint", "className"],
  aliases: { description: "hint", helper: "hint", subtitle: "hint", change: "delta" },
  hint: "Use label, value (text, number or money), delta, deltaLabel, unit, icon, good and hint.",
};

export function StatTile(raw: KitStatTileProps): ReactElement {
  const { label, value, delta, deltaLabel, unit, icon, good = true, hint, className } = kitProps("StatTile", raw, STAT_TILE);
  const sign = deltaSign(delta);
  const tone = sign === 0 || sign === null ? "text-muted-foreground" : (sign > 0) === good ? "text-success" : "text-destructive";
  const text = typeof delta === "number" ? String(Math.abs(delta)) : String(delta ?? "").replace(/^[+\-−▲▼\s]+/, "");
  return (
    <div className={cx("min-w-0 rounded-xl border border-border bg-card p-3", className)}>
      <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
        {icon ? <Icon name={icon} size={13} /> : null}
        <span className="truncate">{label}</span>
      </div>
      <div className="mt-1 text-2xl font-semibold tabular-nums text-foreground">
        {isMoney(value) ? formatMoney(value) : (value as string | number)}
        {unit ? <span className="ml-1 text-sm font-normal text-muted-foreground">{unit}</span> : null}
      </div>
      {hint ? <div className="mt-0.5 truncate text-xs text-muted-foreground">{hint}</div> : null}
      {sign !== null ? (
        <div className={cx("mt-0.5 flex items-center gap-1 text-xs", tone)}>
          {sign === 1 ? <Icon name="ArrowUp" size={12} /> : sign === -1 ? <Icon name="ArrowDown" size={12} /> : null}
          <span>{text}</span>
          {deltaLabel ? <span className="text-muted-foreground">{deltaLabel}</span> : null}
        </div>
      ) : null}
    </div>
  );
}

export interface KitEmptyStateProps {
  icon?: string;
  title: string;
  description?: string;
  /** A button that fixes the cause. */
  action?: ReactNode;
  /** The words of a button, with `onAction`: the short form of `action`. */
  actionLabel?: string;
  onAction?: () => void;
  className?: string;
}

const EMPTY_STATE: PartSpec = {
  known: ["icon", "title", "description", "action", "actionLabel", "onAction", "className"],
  aliases: { subtitle: "description", message: "description", body: "description" },
  hint: "Use icon, title, description, action (a node) or actionLabel with onAction.",
};

export function EmptyState(raw: KitEmptyStateProps): ReactElement {
  const { icon = "Inbox", title, description, action: node, actionLabel, onAction, className } = kitProps("EmptyState", raw, EMPTY_STATE);
  const action = node ?? (actionLabel ? <Button variant="secondary" size="sm" onClick={onAction}>{actionLabel}</Button> : null);
  return (
    <div className={cx("flex flex-col items-center gap-2 rounded-xl border border-dashed border-border px-6 py-10 text-center", className)}>
      <div className="flex h-10 w-10 items-center justify-center rounded-full bg-secondary text-muted-foreground">
        <Icon name={icon} size={18} />
      </div>
      <div className="text-sm font-medium text-foreground">{title}</div>
      {description ? <p className="max-w-sm text-xs text-muted-foreground">{description}</p> : null}
      {action ? <div className="mt-1">{action}</div> : null}
    </div>
  );
}

export interface FileDropProps {
  /** The types that the box takes, as on an input: ".csv,image/*". */
  accept?: string;
  /** More than one file. On by default. */
  multiple?: boolean;
  /** The File objects that the member chose or dropped. Nothing is uploaded. */
  onFiles: (files: File[]) => void;
  label?: string;
  description?: string;
  disabled?: boolean;
  className?: string;
}

export function FileDrop({
  accept,
  multiple = true,
  onFiles,
  label = "Drop files here",
  description,
  disabled,
  className,
}: FileDropProps): ReactElement {
  const input = useRef<HTMLInputElement | null>(null);
  const [over, setOver] = useState(false);
  const [names, setNames] = useState<string[]>([]);

  const take = (list: ArrayLike<File> | null | undefined) => {
    const files = filesFrom(list, accept, multiple);
    if (files.length === 0) return;
    setNames(files.map((f) => f.name));
    onFiles(files);
  };
  const stop = (e: DragEvent) => e.preventDefault();

  return (
    <div
      onDragOver={(e) => {
        stop(e);
        if (!disabled) setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        stop(e);
        setOver(false);
        if (!disabled) take(e.dataTransfer.files);
      }}
      className={cx(
        "flex flex-col items-center gap-2 rounded-xl border border-dashed px-6 py-8 text-center tech-transition",
        over ? "border-primary bg-primary/5" : "border-border bg-card",
        className,
      )}
    >
      <div className="flex h-10 w-10 items-center justify-center rounded-full bg-secondary text-muted-foreground">
        <Icon name="Upload" size={18} />
      </div>
      <div className="text-sm font-medium text-foreground">{label}</div>
      {description ? <p className="text-xs text-muted-foreground">{description}</p> : null}
      <Button variant="secondary" size="sm" disabled={disabled} onClick={() => input.current?.click()}>
        Choose {multiple ? "files" : "a file"}
      </Button>
      <input
        ref={input}
        type="file"
        className="hidden"
        accept={accept}
        multiple={multiple}
        disabled={disabled}
        aria-label={label}
        onChange={(e) => {
          take(e.target.files);
          e.target.value = "";
        }}
      />
      {names.length > 0 ? (
        <ul className="mt-1 flex flex-col gap-0.5 text-xs text-muted-foreground">
          {names.map((n, i) => (
            <li key={`${n}-${i}`} className="truncate">
              {n}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
