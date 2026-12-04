"use client";

/**
 * The recordPdf block (STU-D13d, `project-docs/specs/ai_studio_rows/D13d.md`).
 *
 * The owner picks a record on the page and clicks "Make PDF". The door runs
 * `object:<name>.render`, and the block reads the record again, so the file field names the
 * new PDF. "Open PDF" opens the file in a new tab through the serve route. A viewer gets the
 * link only. The block shows no value of a field: the PDF is the preview.
 *
 * Every state and every sentence come from `lib/studio/recordPdfModel.ts`. The block adds no
 * colour and no control of its own. It uses `Button`, `EmptyState` and `StudioBlockState`.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { EmptyState } from "@/components/EmptyState";
import Icon from "@/components/Icon";
import StudioBlockState from "@/components/studio/StudioBlockState";
import Button from "@/components/ui/Button";
import { sourceKey, type ActionResult, type Row, type StudioDataDoor } from "@/lib/studio/dataDoor";
import { GONE_SENTENCE, refusalOf, SIGN_IN_SENTENCE } from "@/lib/studio/realDoor";
import {
  NO_PDF_SENTENCE, OPEN_LABEL, PICK_SENTENCE, recordPdfView, renderedFile, type RenderedFile,
} from "@/lib/studio/recordPdfModel";
import type { ViewRecordPdf } from "@/lib/studio/viewBlocks";
import { ACTION_FAILED } from "@/lib/studio/TypedActionButton";
import { useCachedResource } from "@/lib/useCachedResource";

export interface StudioRecordPdfProps {
  model: ViewRecordPdf;
  door: StudioDataDoor;
  /** The picked record of the page (`selected`), or null. */
  selected: string | null;
  /** The link of one stored file, or null for no link. */
  fileHref: (record: string, file: string) => string | null;
}

export default function StudioRecordPdf({ model, door, selected, fileHref }: StudioRecordPdfProps) {
  const source = selected ? { action: model.get, args: { id: selected } } : null;
  const read = useCachedResource<Row[]>(source ? sourceKey(door, source) : null,
    () => (source ? door.read(source) : Promise.resolve([])));
  const [working, setWorking] = useState(false);
  const [refusal, setRefusal] = useState<{ record: string; message: string } | null>(null);
  const [rendered, setRendered] = useState<RenderedFile | null>(null);
  // One call at a time: a second click while the call runs does nothing (M3).
  const running = useRef(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);

  const view = recordPdfView({
    selected, owner: model.owner, render: model.render, field: model.field,
    read: { loading: read.loading, refreshing: read.refreshing, record: read.data?.[0], error: read.error },
    working, refusal: refusal && refusal.record === selected ? refusal.message : null, rendered,
  });

  const make = useCallback(async () => {
    if (!selected || !model.render || running.current) return;
    running.current = true;
    setWorking(true);
    setRefusal(null);
    const record = selected;
    const out = await door.run(model.render, { id: record, field: model.field })
      .catch((): ActionResult => ({ ok: false, message: ACTION_FAILED }));
    running.current = false;
    if (!alive.current) return;
    setWorking(false);
    if (out.ok) setRendered(renderedFile(out.data, record));
    else setRefusal({ record, message: out.message || ACTION_FAILED });
    // A render that worked wrote the field. A refusal can say that the record changed. Both read again.
    read.refresh();
  }, [door, model.render, model.field, selected, read]);

  const noun = model.title.toLowerCase();
  let body: React.ReactNode;
  if (view.kind === "empty") {
    body = <EmptyState icon="FileText" message={PICK_SENTENCE} />;
  } else if (view.kind === "loading" || view.kind === "readError") {
    const error = read.error;
    body = (
      <StudioBlockState shape="tile" noun={noun} loading={view.kind === "loading"} rows={0} filtersActive={false}
        error={error === GONE_SENTENCE ? null : error} missing={error === GONE_SENTENCE}
        forbidden={refusalOf(error) === "forbidden"} signedOut={error === SIGN_IN_SENTENCE} onRetry={read.refresh} />
    );
  } else {
    const href = view.fileId && selected ? fileHref(selected, view.fileId) : null;
    body = (
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {/* On a phone the name takes the whole first line, and the buttons wrap below it. From `sm`
              up, the name shares the line. `break-words` breaks only a name that has no break. */}
          <div className="flex min-w-0 basis-full items-center gap-2 sm:basis-0 sm:flex-1">
            <Icon name="FileText" className="shrink-0 text-muted-foreground" />
            <span className="min-w-0 break-words text-sm text-foreground" data-record-pdf-file>
              {view.fileWords ?? NO_PDF_SENTENCE}
            </span>
          </div>
          {href ? (
            <Button variant="secondary" size="sm" icon="ExternalLink" href={href} target="_blank" rel="noopener noreferrer"
              data-record-pdf-open>{OPEN_LABEL}</Button>
          ) : null}
          {view.button ? (
            <Button variant="primary" size="sm" icon="FileText" loading={view.button.busy} onClick={make}
              data-record-pdf-make>{view.button.label}</Button>
          ) : null}
        </div>
        {/* One line under the row keeps its height, so the block never moves when a sentence comes (M1). */}
        <p role={view.kind === "failed" ? "alert" : "status"}
          className={`min-h-5 text-xs ${view.kind === "failed" ? "text-destructive" : "text-muted-foreground"}`}>
          {view.kind === "failed" || view.kind === "notOpen" ? view.message
            : view.kind === "working" ? "Making the PDF…" : ""}
        </p>
      </div>
    );
  }
  return (
    <section aria-label={model.title} data-record-pdf>
      <h2 className="mb-2 text-sm font-semibold text-foreground">{model.title}</h2>
      {body}
    </section>
  );
}
