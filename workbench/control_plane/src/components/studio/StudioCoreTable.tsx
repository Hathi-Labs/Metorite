"use client";

/**
 * BRAIN-8b-2. A table view of CRM records or project tasks (`ai_studio_rows/BRAIN-8b-2.md`).
 *
 * It reads one page at a time through the door of the app, with the access of the member who looks. It is read only: no
 * edit, no link, no row button and no tick. The grid has no search box and no sort, because each would act on the loaded
 * page and look like the whole list.
 */
import { useState } from "react";

import { EmptyState } from "@/components/EmptyState";
import { BoundStatus } from "@/components/GenerativeUINode";
import { DataGrid } from "@/components/genui/DataGrid";
import Button from "@/components/ui/Button";
import { CORE_LIST_WORDS, CORE_TABLE_PAGE, coreCell, coreCellKind, corePageFacts } from "@/lib/studio/coreColumns";
import { rowsMeta, sourceKey, type Row, type StudioDataDoor } from "@/lib/studio/dataDoor";
import { CORE_BIG_SENTENCE } from "@/lib/studio/realDoor";
import type { ViewCoreTable } from "@/lib/studio/viewBlocks";
import { useCachedResource } from "@/lib/useCachedResource";

/** What a preview says. Its door gives no row, and an empty table would look like an empty CRM. */
export const CORE_PREVIEW_SENTENCE = "A preview shows no CRM records or project tasks. They show in the live app.";

/** What a page over the size limit of the door says. The door asks for fewer rows, and no app can set that here. */
export const CORE_TOO_BIG_SENTENCE = "A record on this page is too large to show here. Go to the next page, or open the records in their own app.";

/** True for each door of sample rows. */
const isPreview = (door: StudioDataDoor): boolean => door.sample === true || door.scope.startsWith("sample");

interface CoreTableProps {
  model: ViewCoreTable;
  door: StudioDataDoor;
}

export default function StudioCoreTable(props: CoreTableProps) {
  const [page, setPage] = useState(1);
  return <CoreTablePage {...props} page={page} onPage={setPage} />;
}

/** One page of the table. The page number comes from outside, so a test can draw each page. */
export function CoreTablePage({ model, door, page, onPage }: CoreTableProps & { page: number; onPage: (page: number) => void }) {
  const preview = isPreview(door);
  const source = { action: model.action, args: { page, page_size: CORE_TABLE_PAGE } };
  const { data, loading, error, refresh } = useCachedResource<Row[]>(
    preview ? null : sourceKey(door, source), () => door.read(source));

  if (preview) return <EmptyState icon="Table" message={model.title} hint={CORE_PREVIEW_SENTENCE} />;

  const rows = data ?? [];
  // One very large record can stop a page. The next page can still read, so Next stays on.
  const tooBig = data === undefined && error === CORE_BIG_SENTENCE;
  const facts = tooBig ? { words: null, hasNext: true } : corePageFacts(page, rows.length, rowsMeta(data)?.total);
  const words = CORE_LIST_WORDS[model.action] ?? "records";
  let body: React.ReactNode;
  if (tooBig) {
    body = <EmptyState icon="Table" message={CORE_TOO_BIG_SENTENCE} />;
  } else if (data === undefined) {
    body = <BoundStatus view={error ? "error" : "loading"} onRetry={refresh} error={error} />;
  } else if (rows.length === 0) {
    body = <EmptyState icon="Inbox" message={page > 1 ? "This page has no rows." : `There are no ${words} that you can see.`} />;
  } else {
    body = (
      <DataGrid data={{
        title: model.title, openBase: "", sortable: false,
        columns: model.columns.map((c) => c[1]),
        kinds: model.columns.map((c) => coreCellKind(c[2])),
        rows: rows.map((r) => ({ id: r.id, cells: model.columns.map((c) => coreCell(c, r)) })),
      }} />
    );
  }
  return (
    <section aria-label={model.title} aria-busy={loading || undefined} data-core-table={model.action} className="flex min-w-0 flex-col gap-2">
      {body}
      {/* At the start of the line: a table workspace is wider than a phone, and its end is out of sight there. */}
      {page > 1 || facts.hasNext || facts.words ? (
        <div className="flex flex-wrap items-center gap-2">
          {facts.words ? <span role="status" className="text-xs text-muted-foreground">{facts.words}</span> : null}
          {page > 1 || facts.hasNext ? (
            <>
              <Button size="sm" variant="secondary" disabled={page === 1} onClick={() => onPage(page - 1)}>Previous</Button>
              <Button size="sm" variant="secondary" disabled={!facts.hasNext} onClick={() => onPage(page + 1)}>Next</Button>
            </>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
