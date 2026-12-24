"use client";

/**
 * The ONE search picker of a record (REL-R3, lifted from the CRM picker of CRM-U16).
 *
 * It is one box. The member types, the hits open in a list right under the box, and a pick
 * closes it. It is the search `Input` with the shared `OptionList` that the box drives. Nothing
 * is hand-rolled. The CRM company and contact picker (`app/crm/components/RecordPicker.tsx`) and
 * the Studio relation field (`components/studio/StudioForm.tsx`) both use it.
 *
 * Keys, with the focus in the box: Down and Up move through the hits, Enter picks the hit that
 * is marked, and Escape closes the list. The focus stays in the box, so a second Escape belongs
 * to the dialog around it. A pointer pick keeps the focus in the box too.
 *
 * The search waits `wait` ms after the last key (M17), and an answer older than the last query
 * never shows. With `searchEmpty`, an empty box lists the first records at once. Without it, an
 * empty box asks nothing. When a value is held and `clearable` is set, the list ends with one
 * "Clear" row.
 *
 * With `openOnFocus` false, a focus alone does not open the list. A key, a click or Down opens it.
 * A caller that puts the focus back after a save uses it, so the list does not cover the answer.
 *
 * A hit may carry a `hint`, a muted second line under its name, such as the email of a person
 * (task 5540, the people-and-group picker of "Who can write code"). A hit with no hint draws as
 * before.
 *
 * It only reads. The caller's `search` holds the read, and the caller holds the write.
 * Fence: `SearchPicker.test.ts`.
 */
import { useEffect, useId, useRef, useState } from "react";

import { Input } from "@/components/ui/Input";
import OptionList, { optionId, stepActive, type OptionRow } from "@/components/ui/OptionList";

/** One hit: the id to keep and the name to show. */
export interface SearchHit {
  id: string;
  name: string;
  /** A muted line under the name, such as an email. */
  hint?: string;
}

/** The wait after the last key, in ms (DESIGN_SYSTEM.md M17). */
export const SEARCH_WAIT_MS = 200;

/** The words of a search that failed, when the caller gives none. */
export const SEARCH_FAILED_TEXT = "Search failed";

/** The words of a search with no hit. */
export const NO_MATCH_TEXT = "No match.";

/** The id of the "Clear" row. No record has it. */
export const CLEAR_ROW = "\u0000clear";

/** How tall the list may get. It stays small, so it opens below the box. */
export const LIST_HEIGHT = 208;

/** The rows of the list: the hits, then "Clear" when a value is held and the picker clears. */
export function searchRows(hits: readonly SearchHit[], value: SearchHit | null, icon?: string, clearable = false): OptionRow[] {
  const rows: OptionRow[] = hits.map((h) => ({
    id: h.id, label: h.name || h.id, ...(icon ? { icon } : {}), ...(h.hint ? { description: h.hint } : {}),
  }));
  if (value && clearable) rows.push({ id: CLEAR_ROW, label: "Clear", icon: "X" });
  return rows;
}

/** What a key in the box does. */
export type PickerKeyResult =
  | { kind: "none" }
  | { kind: "open" }
  | { kind: "move"; active: number }
  | { kind: "pick"; index: number };

/** The one key rule of the box: Down and Up move (and open a closed list), Enter picks. */
export function pickerKey(
  key: string,
  s: { open: boolean; listOpen: boolean; active: number; count: number },
): PickerKeyResult {
  if (key === "ArrowDown" || key === "ArrowUp") {
    if (s.count === 0) return { kind: "none" };
    if (!s.open) return { kind: "open" };
    const down = key === "ArrowDown";
    return { kind: "move", active: s.active < 0 ? (down ? 0 : s.count - 1) : stepActive(s.active, down ? 1 : -1, s.count) };
  }
  if (key === "Enter" && s.listOpen && s.active >= 0) return { kind: "pick", index: s.active };
  return { kind: "none" };
}

/** The answer of one search. */
export type SearchAnswer = { query: string; hits: SearchHit[]; error: null } | { query: string; hits: []; error: unknown };

/**
 * A search that waits for the last key. `ask` starts the wait again, and only the answer of the
 * newest `ask` reaches `onAnswer` (M17). `stop` drops the wait and each answer still to come.
 */
export function waitedSearch(
  search: (query: string) => Promise<SearchHit[]>,
  onAnswer: (a: SearchAnswer) => void,
) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let newest = 0;
  return {
    ask(query: string, wait: number) {
      clearTimeout(timer);
      const mine = ++newest;
      timer = setTimeout(() => {
        let pending: Promise<SearchHit[]>;
        try {
          pending = search(query);
        } catch (error) {
          pending = Promise.reject(error);
        }
        pending.then(
          (hits) => { if (mine === newest) onAnswer({ query, hits, error: null }); },
          (error: unknown) => { if (mine === newest) onAnswer({ query, hits: [], error }); },
        );
      }, wait);
    },
    stop() {
      clearTimeout(timer);
      newest++;
    },
  };
}

/** What the list shows, from the state of the box. */
export function pickerList(s: {
  query: string;
  hits: readonly SearchHit[];
  /** The query that `hits` answers, so "No match" never shows while a search runs. */
  settled: string | null;
  failed: string | null;
  searchEmpty: boolean;
  value: SearchHit | null;
  clearable: boolean;
  icon?: string;
}): { rows: OptionRow[]; status: string | null; hasList: boolean } {
  const typed = s.query.trim();
  // With no search and no list of the first records, nothing was asked, so no hit is shown.
  const shown = !typed && !s.searchEmpty ? [] : s.hits;
  const rows = searchRows(shown, s.value, s.icon, s.clearable);
  // "No match" answers a typed search only. An empty first list shows no list at all.
  const asked = Boolean(typed) && s.settled === typed;
  return { rows, status: s.failed, hasList: rows.length > 0 || Boolean(s.failed) || asked };
}

export interface SearchPickerProps {
  /** What a pick names, for a screen reader: "Company", "Customer". */
  label: string;
  /** The placeholder of the box. */
  placeholder: string;
  /** The hits of a query. An empty query reaches it only with `searchEmpty`. */
  search: (query: string) => Promise<SearchHit[]>;
  /** Change it when `search` asks something new, such as another company. */
  searchKey?: string;
  /** An empty box lists the first records at once. */
  searchEmpty?: boolean;
  value: SearchHit | null;
  onChange: (next: SearchHit | null) => void;
  /** A held value gets a "Clear" row. */
  clearable?: boolean;
  /** The Lucide name of each hit row. */
  icon?: string;
  /** The wait after the last key, in ms. */
  wait?: number;
  /** The words of a failed search. */
  errorText?: (error: unknown) => string;
  /** A muted line under the box while the list is closed. */
  note?: string | null;
  /** The aria-label of the box. Omit it when a `<label for>` names the box. */
  "aria-label"?: string;
  invalid?: boolean;
  describedBy?: string;
  required?: boolean;
  onBlur?: () => void;
  disabled?: boolean;
  /** Focus the box on mount, which opens the list. */
  autoFocus?: boolean;
  id?: string;
  /** The box takes the danger border (`data-refused`, `globals.css`). */
  refused?: boolean;
  /** More classes of the box, such as a touch height. */
  className?: string;
  /** A focus opens the list. False: only a key, a click or Down opens it. */
  openOnFocus?: boolean;
}

export default function SearchPicker({
  label,
  placeholder,
  search,
  searchKey = "",
  searchEmpty = false,
  value,
  onChange,
  clearable = false,
  icon,
  wait = SEARCH_WAIT_MS,
  errorText = () => SEARCH_FAILED_TEXT,
  note = null,
  "aria-label": ariaLabel,
  invalid = false,
  describedBy,
  required = false,
  onBlur,
  disabled = false,
  autoFocus = false,
  id,
  refused = false,
  className,
  openOnFocus = true,
}: SearchPickerProps) {
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SearchHit[]>([]);
  const [failed, setFailed] = useState<string | null>(null);
  const [settled, setSettled] = useState<string | null>(null);
  const [editing, setEditing] = useState(autoFocus);
  const [open, setOpen] = useState(autoFocus);
  const [active, setActive] = useState(-1);
  const listId = useId();
  // The box element, as state, so the list hangs from it once it mounts.
  const [box, setBox] = useState<HTMLDivElement | null>(null);
  // The newest `search` and `errorText`, so a new function each render starts no search.
  const latest = useRef({ search, errorText });
  useEffect(() => {
    latest.current = { search, errorText };
  });

  useEffect(() => {
    const q = query.trim();
    if (!q && !searchEmpty) return;
    // Each query gets its own run, and the cleanup stops it, so an older answer never shows.
    const run = waitedSearch(
      (text) => latest.current.search(text),
      (a) => {
        setHits(a.hits);
        setSettled(a.query);
        setActive(-1);
        setFailed(a.error === null ? null : latest.current.errorText(a.error));
      },
    );
    // Typing waits for the last key. The first list of an empty box does not.
    run.ask(q, q ? wait : 0);
    return () => run.stop();
  }, [query, searchKey, searchEmpty, wait]);

  const { rows, status, hasList } = pickerList({ query, hits, settled, failed, searchEmpty, value, clearable, icon });
  const listOpen = open && !disabled && hasList;

  // Escape closes the list and nothing else. The dialog listens on the document, so this
  // listener sits on the window in the capture phase, and only while the list is open.
  // A second Escape then belongs to the dialog.
  useEffect(() => {
    if (!listOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [listOpen]);

  function pick(index: number) {
    const row = rows[index];
    if (!row) return;
    setOpen(false);
    setEditing(false);
    setQuery("");
    setActive(-1);
    onChange(row.id === CLEAR_ROW ? null : { id: row.id, name: row.label });
  }

  return (
    <div className="flex min-w-0 flex-col gap-1">
      <div ref={setBox}>
        <Input
          id={id}
          inputSize="sm"
          icon="Search"
          role="combobox"
          autoComplete="off"
          aria-label={ariaLabel}
          aria-autocomplete="list"
          aria-expanded={listOpen}
          aria-controls={listOpen ? listId : undefined}
          aria-activedescendant={listOpen && active >= 0 ? optionId(listId, active) : undefined}
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
          aria-required={required || undefined}
          data-refused={refused ? "true" : undefined}
          className={className}
          placeholder={placeholder}
          disabled={disabled}
          autoFocus={autoFocus}
          value={editing ? query : (value?.name ?? "")}
          onFocus={() => {
            setEditing(true);
            if (openOnFocus) setOpen(true);
          }}
          onBlur={() => {
            setOpen(false);
            setEditing(false);
            setQuery("");
            setActive(-1);
            onBlur?.();
          }}
          onClick={() => {
            setEditing(true);
            setOpen(true);
          }}
          onChange={(e) => {
            setEditing(true);
            setOpen(true);
            setActive(-1);
            setQuery(e.target.value);
          }}
          onKeyDown={(e) => {
            const out = pickerKey(e.key, { open, listOpen, active, count: rows.length });
            if (out.kind === "none") return;
            e.preventDefault();
            if (out.kind === "open") {
              setEditing(true);
              setOpen(true);
            } else if (out.kind === "move") {
              setEditing(true);
              setActive(out.active);
            } else {
              e.stopPropagation();
              pick(out.index);
            }
          }}
        />
      </div>
      <OptionList
        anchor={box}
        open={listOpen}
        id={listId}
        label={label}
        rows={rows}
        active={active}
        onPick={pick}
        onHover={setActive}
        status={status}
        emptyText={NO_MATCH_TEXT}
        maxHeight={LIST_HEIGHT}
      />
      {note && !listOpen ? <p className="truncate text-[10px] text-muted-foreground">{note}</p> : null}
    </div>
  );
}
