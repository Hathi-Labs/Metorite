"use client";

/**
 * Projects · the section "Deleted work" of Projects settings (WS-39 LOG-7, task 7219).
 *
 * Spec: `project-docs/specs/project_management_app.md` §3.8a.10. An admin finds a
 * deleted project or task by name, person and date, and opens it as it was. It
 * restores nothing. A member who is no admin reads one sentence.
 *
 * `DeletedListView` and `DeletedItemView` draw one state from props and call
 * nothing, so a test draws each state. The words are in `lib/deletedWork.ts`. The
 * changes are the list of `ProjectHistory.tsx`, so both screens draw one row.
 */

import { type ReactNode, useEffect, useRef, useState } from "react";

import { MarkdownBody } from "@/components/MarkdownMessage";
import { useViewMode } from "@/components/ViewModeProvider";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import SearchPicker, { type SearchHit } from "@/components/ui/SearchPicker";
import SelectButton from "@/components/ui/SelectButton";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { fetchDirectory } from "@/lib/rooms";
import { useCachedResource } from "@/lib/useCachedResource";

import { projectsApi, ProjectsApiError, projectsKey } from "../lib/api";
import {
  asHistoryRows,
  DELETED_ADMIN_ONLY,
  DELETED_EMPTY,
  DELETED_FAILED,
  DELETED_NO_MATCH,
  deletedLine,
  deletedName,
  type DeletedFilters,
  type DeletedItem,
  type DeletedPage,
  deletedQuery,
  type DeletedRow,
  filterCount,
  NO_FILTERS,
  valueWords,
} from "../lib/deletedWork";
import { keepLineBreaks } from "../lib/inlineUploads";
import { useOlderFocus } from "../lib/useOlderFocus";
import { HistoryView } from "./ProjectHistory";
import SheetButton from "./SheetButton";

/** The wait after the last key in the search box, in ms. */
const SEARCH_WAIT_MS = 250;

/** The first page, or `refused` for a member who may not read it. */
type Answer = DeletedPage | { refused: true };

/** The members of the company. A person who left is not in it, and the rows name them. */
async function searchMembers(query: string): Promise<SearchHit[]> {
  const found = await fetchDirectory(query);
  return found
    .filter((d) => d.kind !== "group")
    .slice(0, 8)
    .map((d) => ({ id: d.subject, name: d.displayName || d.subject, hint: d.subject }));
}

/** The pages after the first one. They belong to one query and one first page. */
interface More<T> {
  of: string;
  rows: T[];
  next: string | null;
}

/** "Show more" of a list: the older pages, and the state of the button. */
function useOlder<T>(of: string, first: string | null, read: (before: string) => Promise<{ rows: T[]; next: string | null }>) {
  const [more, setMore] = useState<More<T> | null>(null);
  // The state of the button names its query, so a slow or failed read of an old
  // query shows nothing on the new one.
  const [state, setState] = useState<{ of: string; is: "busy" | "failed" } | null>(null);
  const latest = useRef(0);
  const is = state?.of === of ? state.is : null;
  // A new query or a new first page drops the older pages, so no row is missing.
  const held = more && more.of === of ? more : null;
  const next = held ? held.next : first;
  const load = async () => {
    if (!next || is === "busy") return;
    const mine = ++latest.current;
    setState({ of, is: "busy" });
    try {
      const page = await read(next);
      if (mine !== latest.current) return;
      setMore({ of, rows: [...(held?.rows ?? []), ...page.rows], next: page.next });
      setState(null);
    } catch {
      if (mine === latest.current) setState({ of, is: "failed" });
    }
  };
  return {
    rows: held?.rows ?? [],
    onMore: next ? () => void load() : undefined,
    busy: is === "busy",
    failed: is === "failed",
  };
}

function Failed({ onRetry, old = false }: { onRetry: () => void; old?: boolean }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-2 px-4 py-3 text-sm text-foreground">
      <span>{old ? "This list may be old. The new one did not load." : DELETED_FAILED}</span>
      <Button size="sm" variant="secondary" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}

export function DeletedListView({
  rows,
  refused = false,
  filtered,
  error,
  onRetry,
  onOpen,
  onMore,
  loadingMore = false,
  moreFailed = false,
}: {
  /** Undefined until the first answer. */
  rows?: readonly DeletedRow[];
  /** The member is no admin. */
  refused?: boolean;
  /** A filter or a search word is on, so an empty list says "nothing matches". */
  filtered: boolean;
  error: string | null;
  onRetry: () => void;
  onOpen: (row: DeletedRow) => void;
  /** Absent on the last page. */
  onMore?: () => void;
  loadingMore?: boolean;
  moreFailed?: boolean;
}) {
  const { list, bar } = useOlderFocus<HTMLUListElement>(loadingMore, rows?.length ?? 0, "button");
  if (refused) {
    return (
      <p data-deleted-refused className="rounded-lg border border-border bg-card p-4 text-sm text-muted-foreground">
        {DELETED_ADMIN_ONLY}
      </p>
    );
  }
  return (
    <div className="overflow-hidden rounded-lg border border-border bg-card">
      {error ? <Failed onRetry={onRetry} old={Boolean(rows)} /> : null}
      {!rows && !error ? <SkeletonRows count={4} className="p-4" label="Loading the deleted work" /> : null}
      {rows && rows.length === 0 ? (
        <p className="px-4 py-6 text-center text-sm text-muted-foreground">
          {filtered ? DELETED_NO_MATCH : DELETED_EMPTY}
        </p>
      ) : null}
      {rows && rows.length > 0 ? (
        <ul ref={list} className="divide-y divide-border/60" aria-label="Deleted work, newest first">
          {rows.map((row) => (
            <li key={`${row.kind}:${row.id}:${row.deleted_at}`}>
              <button
                type="button"
                onClick={() => onOpen(row)}
                className="flex min-h-11 w-full min-w-0 flex-col gap-0.5 px-4 py-2.5 text-left tech-transition hover:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary"
              >
                <span className="flex w-full min-w-0 items-baseline gap-2">
                  <Badge className="shrink-0">{row.kind === "project" ? "Project" : "Task"}</Badge>
                  {row.ref ? <span className="shrink-0 text-xs text-muted-foreground">{row.ref}</span> : null}
                  <span className="min-w-0 break-words text-sm font-medium text-foreground">{deletedName(row)}</span>
                </span>
                <span className="w-full break-words text-xs text-muted-foreground">
                  {deletedLine(row)}
                  {row.project_name ? ` · in ${row.project_name}` : null}
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {onMore ? (
        <div ref={bar} className="flex flex-wrap items-center gap-2 border-t border-border/60 px-4 py-3">
          <Button size="sm" variant="secondary" loading={loadingMore} onClick={onMore}>
            {moreFailed ? "Try again" : "Show more"}
          </Button>
          {moreFailed ? (
            <span role="alert" className="text-xs text-destructive">
              The older rows did not load.
            </span>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/** The item as it was. The changes follow in the list of the project history. */
export function DeletedItemView({ item }: { item: DeletedItem }) {
  return (
    <section aria-label="As it was" className="border-b border-border/60 px-4 py-3">
      <p className="break-words text-xs text-muted-foreground">{deletedLine(item)}</p>
      <dl className="mt-3 grid grid-cols-1 gap-x-4 gap-y-2 text-sm sm:grid-cols-[8rem_minmax(0,1fr)]">
        {item.fields.map((field) => (
          <div key={field.label} className="contents">
            <dt className="text-xs text-muted-foreground sm:pt-0.5">{field.label}</dt>
            {field.label === "Description" ? (
              // The task draws its description as Markdown, so this does too.
              <dd className="min-w-0 break-words text-foreground">
                <MarkdownBody content={keepLineBreaks(field.value)} plainEmails />
              </dd>
            ) : (
              <dd className="min-w-0 whitespace-pre-wrap break-words text-foreground">
                {valueWords(field.label, field.value)}
              </dd>
            )}
          </div>
        ))}
      </dl>
    </section>
  );
}

function DeletedItemDialog({ row, onClose }: { row: DeletedRow; onClose: () => void }) {
  const res = useCachedResource<DeletedItem>(projectsKey(`deleted/${row.kind}/${row.id}`), () =>
    projectsApi.deletedItem(row.kind, row.id),
  );
  const item = res.data;
  const older = useOlder(item?.next ?? "", item?.next ?? null, async (before) => {
    const page = await projectsApi.deletedItem(row.kind, row.id, before);
    return { rows: page.changes, next: page.next };
  });
  return (
    <Modal
      open
      onClose={onClose}
      title={deletedName(row)}
      closeLabel="Close the deleted item"
      className="max-h-[80dvh]"
    >
      <div className="min-h-0 flex-1 overflow-y-auto">
        {item ? <DeletedItemView item={item} /> : null}
        {!item && res.error ? <Failed onRetry={res.refresh} /> : null}
        {item || !res.error ? (
          <HistoryView
            rows={item ? asHistoryRows([...item.changes, ...older.rows]) : undefined}
            error={res.error}
            onRetry={res.refresh}
            onMore={older.onMore}
            loadingMore={older.busy}
            moreFailed={older.failed}
          />
        ) : null}
      </div>
    </Modal>
  );
}

/** The words above a filter. The control has its own name for a screen reader. */
function Labelled({ words, wide = false, children }: { words: string; wide?: boolean; children: ReactNode }) {
  return (
    <div className={`min-w-0 ${wide ? "col-span-2 sm:col-span-1" : ""}`}>
      <p aria-hidden className="mb-1 text-xs text-muted-foreground">
        {words}
      </p>
      {children}
    </div>
  );
}

/** The kind, the person and the days. One set of controls for both screens. */
function Filters({
  filters,
  person,
  onChange,
  onPerson,
}: {
  filters: DeletedFilters;
  person: SearchHit | null;
  onChange: (next: Partial<DeletedFilters>) => void;
  onPerson: (next: SearchHit | null) => void;
}) {
  return (
    <div className="grid grid-cols-2 gap-x-2 gap-y-3 min-[1400px]:grid-cols-4">
      <Labelled words="Show" wide>
        <SelectButton
          label="Show"
          value={filters.kind}
          onChange={(kind) => onChange({ kind: kind as DeletedFilters["kind"] })}
          options={[
            { value: "", label: "All" },
            { value: "project", label: "Projects" },
            { value: "task", label: "Tasks" },
          ]}
          widthClass="w-full"
        />
      </Labelled>
      <Labelled words="Deleted by" wide>
        <SearchPicker
          label="Deleted by"
          aria-label="Deleted by"
          placeholder="Anyone"
          search={searchMembers}
          searchEmpty
          value={person}
          onChange={onPerson}
          clearable
          icon="User"
        />
      </Labelled>
      <Labelled words="From">
        <Input
          type="date"
          inputSize="sm"
          aria-label="Deleted from this day"
          value={filters.from}
          max={filters.to || undefined}
          onChange={(e) => onChange({ from: e.target.value })}
        />
      </Labelled>
      <Labelled words="To">
        <Input
          type="date"
          inputSize="sm"
          aria-label="Deleted up to this day"
          value={filters.to}
          min={filters.from || undefined}
          onChange={(e) => onChange({ to: e.target.value })}
        />
      </Labelled>
    </div>
  );
}

export default function DeletedWork() {
  const { isMobile } = useViewMode();
  const [filters, setFilters] = useState<DeletedFilters>(NO_FILTERS);
  const [person, setPerson] = useState<SearchHit | null>(null);
  const [words, setWords] = useState("");
  const [open, setOpen] = useState<DeletedRow | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => setFilters((f) => (f.q === words ? f : { ...f, q: words })), SEARCH_WAIT_MS);
    return () => clearTimeout(timer);
  }, [words]);

  const query = deletedQuery(filters);
  const res = useCachedResource<Answer>(projectsKey(`deleted${query}`), async () => {
    try {
      return await projectsApi.deleted(query);
    } catch (err) {
      if (err instanceof ProjectsApiError && err.status === 403) return { refused: true };
      throw err;
    }
  });
  const refused = Boolean(res.data && "refused" in res.data);
  const page = res.data && !("refused" in res.data) ? res.data : undefined;
  const older = useOlder(`${query}:${page?.next ?? ""}`, page?.next ?? null, (before) =>
    projectsApi.deleted(deletedQuery(filters, before)),
  );
  const count = filterCount(filters);
  const controls = (
    <Filters
      filters={filters}
      person={person}
      onChange={(next) => setFilters((f) => ({ ...f, ...next }))}
      onPerson={(next) => {
        setPerson(next);
        setFilters((f) => ({ ...f, by: next?.id ?? "" }));
      }}
    />
  );

  return (
    <div data-deleted-work className="flex flex-col gap-3">
      {refused ? null : (
        <>
          <div className="flex items-center gap-2">
            <Input
              type="search"
              icon="Search"
              className="min-w-0 flex-1"
              aria-label="Search deleted work"
              placeholder="Search by name or number"
              value={words}
              maxLength={200}
              onChange={(e) => setWords(e.target.value)}
            />
            {isMobile ? (
              <SheetButton
                label={count ? `Filters (${count})` : "Filters"}
                title="Filters"
                icon="SlidersHorizontal"
                phone
                highlighted={count > 0}
              >
                {() => controls}
              </SheetButton>
            ) : null}
          </div>
          {isMobile ? null : controls}
        </>
      )}
      <DeletedListView
        rows={page ? [...page.rows, ...older.rows] : undefined}
        refused={refused}
        filtered={count > 0 || filters.q.trim() !== ""}
        error={res.error}
        onRetry={res.refresh}
        onOpen={setOpen}
        onMore={older.onMore}
        loadingMore={older.busy}
        moreFailed={older.failed}
      />
      {open ? <DeletedItemDialog key={`${open.kind}:${open.id}`} row={open} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}
