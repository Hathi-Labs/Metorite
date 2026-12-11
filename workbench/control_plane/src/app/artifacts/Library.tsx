"use client";

/**
 * The Artifacts library (WS-60 AM-2a): every file the member kept, in one list.
 * The member types a word, picks a kind or who made it, and taps a row. The row
 * opens at `/artifacts/<id>`, also when the chat that made it is gone.
 *
 * The list reads `GET /api/artifacts`, which the gateway scopes to the member
 * and the tenant. `session` narrows it to one chat: the Files panel of a chat
 * links here with `?session=`. Fence: `artifactLibrary.test.ts`.
 */

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Icon from "@/components/Icon";
import Input from "@/components/ui/Input";
import SelectButton from "@/components/ui/SelectButton";
import { SkeletonRows } from "@/components/ui/Skeleton";
import {
  EMPTY_FILTERS,
  KIND_CHOICES,
  PAGE,
  WHO_CHOICES,
  agoLabel,
  artifactHref,
  fromChatLabel,
  kindIcon,
  listQuery,
  madeByLabel,
  sizeLabel,
  type LibraryFilters,
  type LibraryRow,
  type WhoMade,
} from "@/lib/artifactLibrary";

type Load = "loading" | "ready" | "error";

export default function Library({ initial }: { initial?: Partial<LibraryFilters> }) {
  const [filters, setFilters] = useState<LibraryFilters>({ ...EMPTY_FILTERS, ...initial });
  const [typed, setTyped] = useState(filters.q);
  const [rows, setRows] = useState<LibraryRow[]>([]);
  const [more, setMore] = useState(false);
  const [load, setLoad] = useState<Load>("loading");
  const [paging, setPaging] = useState(false);
  const turn = useRef(0);

  // The word waits a moment, so each key does not send a read.
  useEffect(() => {
    const t = setTimeout(() => setFilters((f) => (f.q === typed ? f : { ...f, q: typed })), 250);
    return () => clearTimeout(t);
  }, [typed]);

  const read = useCallback(async (f: LibraryFilters, offset: number) => {
    const mine = ++turn.current;
    try {
      const res = await fetch(`/api/artifacts?${listQuery(f, offset, PAGE + 1)}`, { cache: "no-store" });
      if (!res.ok) throw new Error(String(res.status));
      const body = (await res.json()) as { rows?: LibraryRow[] };
      if (mine !== turn.current) return;
      const got = body.rows ?? [];
      setMore(got.length > PAGE);
      const page = got.slice(0, PAGE);
      setRows((old) => (offset > 0 ? [...old, ...page] : page));
      setLoad("ready");
    } catch {
      if (mine === turn.current) setLoad("error");
    } finally {
      if (mine === turn.current) setPaging(false);
    }
  }, []);

  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    setLoad("loading");
    void read(filters, 0);
  }, [filters, read]);
  /* eslint-enable react-hooks/set-state-in-effect */

  const filtered = Boolean(filters.q.trim() || filters.kind || filters.who !== "all" || filters.session);
  // The title comes from a row of that chat. While the rows load, or when none matches, the chip names no title.
  const found = rows.find((r) => r.session_id === filters.session)?.source_title?.trim();
  const seen = useRef<string | null>(null);
  if (found) seen.current = found;
  if (!filters.session) seen.current = null;
  const chatTitle = found || seen.current;

  return (
    <div className="flex h-full min-h-0 flex-col" data-library="">
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-2" role="search">
        <Input
          icon="Search"
          inputSize="md"
          type="search"
          aria-label="Search files"
          placeholder="Search your files"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          className="min-w-0 flex-1 basis-48"
        />
        <SelectButton
          label="Kind of file"
          value={filters.kind}
          defaultValue=""
          options={KIND_CHOICES.map(([value, label]) => ({ value, label }))}
          onChange={(v) => setFilters((f) => ({ ...f, kind: v }))}
          widthClass="w-36"
        />
        <SelectButton
          label="Who made it"
          value={filters.who}
          defaultValue="all"
          options={WHO_CHOICES.map(([value, label]) => ({ value, label }))}
          onChange={(v) => setFilters((f) => ({ ...f, who: v as WhoMade }))}
          widthClass="w-40"
        />
        {filters.session ? (
          <Button
            variant="secondary"
            size="sm"
            icon="X"
            aria-label="Show files of every chat"
            onClick={() => setFilters((f) => ({ ...f, session: "" }))}
          >
            {chatTitle ? `From chat: ${chatTitle}` : "From one chat"}
          </Button>
        ) : null}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto" aria-busy={load === "loading"}>
        {load === "loading" ? (
          <div className="p-3" data-library-state="loading"><SkeletonRows count={6} /></div>
        ) : load === "error" ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center" role="alert" data-library-state="error">
            <Icon name="AlertTriangle" size={24} className="text-muted-foreground/60" />
            <p className="text-sm font-medium text-foreground">The files did not load</p>
            <p className="max-w-xs text-xs text-muted-foreground">Check your connection, then try again.</p>
            <Button variant="secondary" size="sm" icon="RefreshCw" onClick={() => { setLoad("loading"); void read(filters, 0); }}>
              Try again
            </Button>
          </div>
        ) : rows.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center" data-library-state="empty">
            <Icon name={filtered ? "SearchX" : "FolderOpen"} size={24} className="text-muted-foreground/60" />
            <p className="text-sm font-medium text-foreground">{filtered ? "No file matches" : "No files yet"}</p>
            <p className="max-w-xs text-xs text-muted-foreground">
              {filtered
                ? "Change the words or the filters to see more."
                : "Files that the assistant makes, and files that you upload, appear here."}
            </p>
            {filtered ? (
              <Button variant="secondary" size="sm" onClick={() => { setTyped(""); setFilters(EMPTY_FILTERS); }}>
                Clear the filters
              </Button>
            ) : null}
          </div>
        ) : (
          <ul className="divide-y divide-border" data-library-state="ready">
            {rows.map((row) => (
              <LibraryItem key={row.id} row={row} />
            ))}
            {more ? (
              <li className="flex justify-center p-3">
                <Button
                  variant="secondary"
                  size="sm"
                  loading={paging}
                  onClick={() => { setPaging(true); void read(filters, rows.length); }}
                >
                  Show more
                </Button>
              </li>
            ) : null}
          </ul>
        )}
      </div>
    </div>
  );
}

function LibraryItem({ row }: { row: LibraryRow }) {
  const chat = fromChatLabel(row);
  return (
    <li>
      <Link
        href={artifactHref(row.id)}
        className="flex min-h-11 items-center gap-3 px-3 py-2 hover:bg-secondary focus-visible:bg-secondary"
      >
        <Icon name={kindIcon(row.kind)} size={18} className="shrink-0 text-muted-foreground" />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium text-foreground">{row.title}</span>
          <span className="block truncate text-xs text-muted-foreground">
            {[madeByLabel(row), chat, agoLabel(row.last_activity_at), sizeLabel(row.size)].filter(Boolean).join(" · ")}
          </span>
        </span>
        <Badge>{row.kind}</Badge>
      </Link>
    </li>
  );
}
