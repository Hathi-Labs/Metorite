/**
 * The app parts of the studio kit (STU-CF-R1): AppShell, PageHeader, StatTile, EmptyState and
 * FileDrop. They give a small app its frame: a left list of pages, a header, number tiles, an
 * empty page and a place to drop files. Each draws with the parts and tokens of the app.
 *
 * STU-FILE Q10 (task 5776): FileField and FileView, the parts of a `file` field of a record. Each takes the
 * door as a prop, as StudioForm does. FileDrop stays a picker of files that the screen reads itself.
 */
import { useEffect, useRef, useState } from "react";
import type { DragEvent, ReactElement, ReactNode } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import RailRow from "@/components/ui/RailRow";

import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import type { FileBytes } from "@/lib/studio/fileRef";
import { HEAD_BYTES, imageSize, webpSize } from "@/lib/studio/fileThumb";

import { cx, useControllable } from "./cx";
import "./utilities";
import { filesFrom } from "./fileDropModel";
import {
  NO_PICK_LINE, NO_READ_LINE, PREVIEW_FILE_LINE, canPick, pickInto, placeOf, refOf, sizeText, stateAfter, typeText, viewKind,
  type FileFieldState,
} from "./fileFieldModel";
import { linkId } from "./links";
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
  /**
   * The types that the box takes, as on an input: ".csv,image/*". FileDrop gives `File` objects to the
   * screen and uploads nothing. For a file of a record, use FileField.
   */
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

/** A `blob:` URL of `bytes` while the part is mounted, freed when the bytes change or the part goes. */
function useBlobUrl(bytes: ArrayBuffer | null | undefined, type: string): string | null {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!bytes || typeof URL === "undefined" || typeof URL.createObjectURL !== "function") {
      setUrl(null);
      return;
    }
    const made = URL.createObjectURL(new Blob([bytes], { type }));
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [bytes, type]);
  return url;
}

export interface AppImageProps {
  /** The door of the screen. With none, no picture can be read. */
  door: StudioDataDoor;
  /** The name of the graphic in the manifest key `assets`. */
  name: string;
  /** The words for a screen reader. Empty marks the picture as decoration. */
  alt?: string;
  /** Drawn when the app has no graphic of this name, or while it loads. */
  fallback?: ReactNode;
  className?: string;
}

const APP_IMAGE: PartSpec = {
  known: ["door", "name", "alt", "fallback", "className"],
  aliases: { src: "name", asset: "name" },
  hint: "Use door, name (of a graphic of the app), alt, fallback and className.",
};

/**
 * STU-ART. One graphic of the app. It reads the bytes through the door and draws a `blob:` URL, as
 * FileView does. A screen must look right without it, so a missing name draws the fallback.
 */
export function AppImage(raw: AppImageProps): ReactElement | null {
  const { door, name, alt = "", fallback = null, className } = kitProps("AppImage", raw, APP_IMAGE);
  const [got, setGot] = useState<{ name: string; bytes: ArrayBuffer; mime: string } | null>(null);
  const noDoor = !door;
  useEffect(() => {
    if (noDoor) console.error("AppImage: give it the door of the screen, as <AppImage door={door} name=\"...\" />.");
  }, [noDoor]);
  useEffect(() => {
    let live = true;
    setGot(null);
    if (typeof name !== "string" || typeof door?.asset !== "function") return;
    door.asset(name).then(
      (a) => { if (live && a) setGot({ name, bytes: a.bytes, mime: a.mime }); },
      () => undefined,
    );
    return () => { live = false; };
  }, [door, name]);
  const url = useBlobUrl(got?.bytes ?? null, got?.mime ?? "image/webp");
  if (!url || got?.name !== name) return <>{fallback}</>;
  // The size from the header, so the room of the picture is right before the decode (UI gate G8).
  const dims = webpSize(new Uint8Array(got.bytes, 0, Math.min(got.bytes.byteLength, HEAD_BYTES)));
  // `:where` gives `h-auto` no weight, so a height class of the screen wins over it.
  return <img src={url} alt={alt} width={dims?.width} height={dims?.height} className={cx("[:where(&)]:h-auto max-w-full", className)} />;
}

export interface FileFieldProps {
  /** The door of the screen: `door` of `export default function Screen({ door })`. */
  door: StudioDataDoor;
  /** The object of the record, as `expense`. */
  object: string;
  /** The key of the file field, as `receipt`. */
  field: string;
  /** The id of the record that the form edits. Another record clears the file that the member picked. */
  record?: string;
  /** The value of the field: `{ id }`, or null. */
  value?: { id: string } | null;
  /** Gets `{ id }` of the uploaded file, or null when the member clears it. Save it with door.run. */
  onChange?: (value: { id: string } | null) => void;
  /** The types that the picker offers, as ".pdf,image/*". */
  accept?: string;
  label?: string;
  disabled?: boolean;
  className?: string;
}

const FILE_FIELD: PartSpec = {
  known: ["door", "object", "field", "record", "value", "onChange", "accept", "label", "disabled", "className"],
  aliases: { fieldKey: "field", name: "field", objectName: "object", recordId: "record", title: "label", onValueChange: "onChange" },
  hint: "Use door, object, field, record (the record id), value ({id}), onChange({id}), accept and label.",
};

/**
 * The input of a `file` field. Its button asks the door to pick a file: the PARENT opens its picker, reads the
 * file and uploads it. Then the part shows the thumbnail and the name, and calls `onChange({id})`. The screen
 * saves that value with door.run. In the draft preview the file stays in memory only, and the part says so.
 */
export function FileField(raw: FileFieldProps): ReactElement {
  const { door, object, field, record, value, onChange, accept, label, disabled, className } = kitProps("FileField", raw, FILE_FIELD);
  const [state, setState] = useState<FileFieldState>({ kind: "idle" });
  // Review P2-3: the picked file belongs to one place and one value. The part resets in the render that gets the new
  // props, so the old file never shows for the new record.
  const now = placeOf(object, field, record, linkId(value));
  const [was, setWas] = useState(now);
  if (was.at !== now.at || was.given !== now.given) {
    setWas(now);
    setState(stateAfter(state, was, now));
  }
  // The place that shows now, or null once the part is gone. A pick that ends later for another place gives nothing.
  const showing = useRef<string | null>(now.at);
  useEffect(() => {
    showing.current = now.at;
    return () => { showing.current = null; };
  }, [now.at]);
  const picked = state.kind === "picked" ? state.file : null;
  const thumb = useBlobUrl(picked?.preview ?? null, "image/jpeg");
  const can = canPick(door);
  const busy = state.kind === "busy";
  const has = !!picked || !!linkId(value);
  const choose = () => {
    if (!can || busy || disabled) return;
    setState({ kind: "busy" });
    const at = now.at;
    // No wait before the door call: the click of the member must reach the parent at once.
    void pickInto(door, { object, field, ...(accept ? { accept } : {}) }).then((next) => {
      if (showing.current !== at) return;
      setState(next);
      if (next.kind === "picked" && next.file.id) onChange?.({ id: next.file.id });
    });
  };
  const clear = () => {
    setState({ kind: "idle" });
    onChange?.(null);
  };
  return (
    <FileFieldView state={state} thumb={thumb} label={label} has={has} can={can} disabled={!!disabled}
      onChoose={choose} onClear={onChange ? clear : undefined} className={className} />
  );
}

/** What {@link FileFieldView} draws. */
export interface FileFieldViewProps {
  state: FileFieldState;
  /** The `blob:` URL of the thumbnail, or null. */
  thumb: string | null;
  label?: string;
  /** The field holds a file: a pick of now, or a saved value. */
  has: boolean;
  /** The door can pick a file. */
  can: boolean;
  disabled: boolean;
  onChoose: () => void;
  onClear?: () => void;
  className?: string;
}

/** The look of {@link FileField} for one state. Pure, so a test draws each state. */
export function FileFieldView({ state, thumb, label, has, can, disabled, onChoose, onClear, className }: FileFieldViewProps): ReactElement {
  const picked = state.kind === "picked" ? state.file : null;
  const busy = state.kind === "busy";
  const name = picked?.name ?? (has ? "A file is attached." : "No file yet.");
  const meta = picked ? [typeText(picked.mime), sizeText(picked.size)].filter(Boolean).join(" · ") : null;
  return (
    <div data-kit-file-field="" className={cx("flex min-w-0 flex-col gap-2 rounded-xl border border-border bg-card p-3", className)}>
      {label ? <div className="text-sm font-medium text-foreground">{label}</div> : null}
      {/* At a narrow width the buttons wrap under the file, so the name keeps its room. */}
      <div className="flex min-w-0 flex-wrap items-center gap-3">
        {thumb ? (
          <img src={thumb} alt={picked?.name ?? ""} className="h-14 w-14 shrink-0 rounded-lg border border-border object-cover" />
        ) : (
          <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-lg bg-secondary text-muted-foreground">
            <Icon name={picked && viewKind(picked.mime) === "document" ? "FileText" : "Paperclip"} size={18} />
          </div>
        )}
        <div className="min-w-32 flex-1">
          <div className={cx("truncate text-sm", picked ? "text-foreground" : "text-muted-foreground")}>{name}</div>
          {meta ? <div className="truncate text-xs text-muted-foreground">{meta}</div> : null}
        </div>
        <div className="ml-auto flex shrink-0 items-center gap-1">
          {has && onClear ? (
            <Button variant="ghost" size="sm" disabled={busy || disabled} onClick={onClear}>Remove</Button>
          ) : null}
          <Button variant="secondary" size="sm" icon="Paperclip" loading={busy} disabled={!can || busy || disabled} onClick={onChoose}>
            {has ? "Replace" : "Choose a file"}
          </Button>
        </div>
      </div>
      {picked && picked.id === null ? <p data-kit-file-preview="" className="text-xs text-muted-foreground">{PREVIEW_FILE_LINE}</p> : null}
      {state.kind === "error" ? <p role="alert" className="text-xs text-destructive">{state.message}</p> : null}
      {!can ? <p className="text-xs text-muted-foreground">{NO_PICK_LINE}</p> : null}
    </div>
  );
}

export interface FileViewProps {
  door: StudioDataDoor;
  object: string;
  /** The id of the record that holds the file. */
  record: string;
  field: string;
  /** The value of the field: `{ id }`, or null. */
  value?: { id: string } | null;
  className?: string;
}

const FILE_VIEW: PartSpec = {
  known: ["door", "object", "record", "field", "value", "className"],
  aliases: { recordId: "record", fieldKey: "field", name: "field", objectName: "object" },
  hint: "Use door, object, record (the record id), field and value ({id}).",
};

export type FileViewState = { kind: "none" } | { kind: "loading" } | { kind: "ready"; file: FileBytes } | { kind: "error"; message: string };

/**
 * One file of a record. It reads the bytes through the door, which passes the door order of the serve route.
 * An image draws from a `blob:` URL, freed when the part goes. A PDF shows its name and a Download button:
 * the parent saves the file, because the frame cannot.
 */
export function FileView(raw: FileViewProps): ReactElement {
  const { door, object, record, field, value, className } = kitProps("FileView", raw, FILE_VIEW);
  const id = linkId(value);
  const [state, setState] = useState<FileViewState>({ kind: id && record ? "loading" : "none" });
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    const ref = refOf(object, record, field, id);
    if (!ref) {
      setState({ kind: "none" });
      return;
    }
    if (typeof door?.file !== "function") {
      setState({ kind: "error", message: NO_READ_LINE });
      return;
    }
    let live = true;
    setState({ kind: "loading" });
    door.file(ref).then(
      (file) => { if (live) setState({ kind: "ready", file }); },
      (err: unknown) => {
        const m = err && typeof err === "object" ? (err as { message?: unknown }).message : undefined;
        if (live) setState({ kind: "error", message: typeof m === "string" && m ? m : "The file did not open. Try again." });
      },
    );
    return () => { live = false; };
  }, [door, object, record, field, id]);
  const ready = state.kind === "ready" ? state.file : null;
  const image = ready && viewKind(ready.mime) === "image" ? ready : null;
  const url = useBlobUrl(image?.bytes ?? null, image?.mime ?? "image/jpeg");
  const save = () => {
    const ref = refOf(object, record, field, id);
    if (!ref || typeof door?.download !== "function" || saving) return;
    setSaving(true);
    door.download(ref).catch(() => undefined).finally(() => setSaving(false));
  };
  return <FileViewBody state={state} url={url} canSave={typeof door?.download === "function"} saving={saving} onSave={save} className={className} />;
}

/** What {@link FileViewBody} draws. */
export interface FileViewBodyProps {
  state: FileViewState;
  /** The `blob:` URL of an image, or null. */
  url: string | null;
  canSave: boolean;
  saving: boolean;
  onSave: () => void;
  className?: string;
}

/** The look of {@link FileView} for one state. Pure, so a test draws each state. */
export function FileViewBody({ state, url, canSave, saving, onSave, className }: FileViewBodyProps): ReactElement {
  const file = state.kind === "ready" ? state.file : null;
  const image = file && viewKind(file.mime) === "image" ? file : null;
  // The size in pixels from the header, with no decode: the width and the height keep the room of the image.
  const dims = image ? imageSize(new Uint8Array(image.bytes, 0, Math.min(image.bytes.byteLength, HEAD_BYTES))) : null;
  return (
    <div data-kit-file-view="" className={cx("flex min-w-0 flex-col gap-2", className)}>
      {state.kind === "none" ? <p className="text-sm text-muted-foreground">No file.</p> : null}
      {state.kind === "loading" ? <div className="h-24 w-full motion-safe:animate-pulse rounded-lg bg-secondary" aria-label="Loading the file" /> : null}
      {state.kind === "error" ? <p role="alert" className="text-xs text-destructive">{state.message}</p> : null}
      {/* The width and the height keep the room of the image, so nothing moves when it draws (UI gate G8). */}
      {image && url ? (
        <img src={url} alt={image.name} width={dims?.width} height={dims?.height}
          className="h-auto max-h-72 w-auto max-w-full self-start rounded-lg border border-border object-contain" />
      ) : null}
      {file ? (
        <div className="flex min-w-0 items-center gap-3 rounded-lg border border-border bg-card px-3 py-2">
          <Icon name={image ? "Image" : "FileText"} size={16} className="shrink-0 text-muted-foreground" />
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm text-foreground">{file.name}</div>
            <div className="text-xs text-muted-foreground">{[typeText(file.mime), sizeText(file.size)].filter(Boolean).join(" · ")}</div>
          </div>
          {canSave ? (
            <Button variant="secondary" size="sm" icon="Download" loading={saving} onClick={onSave}>Download</Button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
