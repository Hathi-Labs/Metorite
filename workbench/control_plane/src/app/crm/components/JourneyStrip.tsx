"use client";

/**
 * The journey strip on the page of a lead and of a deal (CRX 5a, task 6105). It
 * shows only for an org on `CRM_JOURNEY_STRIP_ORGS` (`GET /crm/mode` says
 * `journey`). ⚠️ It computes nothing: `../lib/journey.ts` holds the words, and the
 * route holds each time.
 *
 * Interaction: a member opens a deal and sees each stage that it went through,
 * from its first day as a lead, with the time in each one. A press on "Open the
 * lead" shows that lead. On a wide page, "9 earlier" scrolls back to the cells that
 * are out of view.
 *
 * A panel and a phone show the last cells, and fold the earlier ones. A wide page
 * shows each cell in one row that scrolls (container query, so no measuring).
 *
 * `JourneyStrip` reads. `JourneyView` draws from props, so a test needs no DOM.
 */

import { useEffect, useRef, useState } from "react";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import { useCachedResource } from "@/lib/useCachedResource";
import { getJourney } from "../lib/api";
import { shortDate } from "../lib/format";
import {
  cellLine,
  cellMarks,
  cellTitle,
  cellUsual,
  emptyLine,
  journeyNotes,
  journeyHidden,
  otherRecord,
  type Journey,
  type JourneyEntity,
  type JourneyItem,
} from "../lib/journey";
import type { EntitySlug } from "../lib/types";

type Open = (entity: EntitySlug, id: string) => void;

export default function JourneyStrip({
  entity,
  id,
  stageId,
  onOpen,
}: {
  entity: JourneyEntity;
  id: string;
  /** The stage of the record. It is in the key, so a move reads again. */
  stageId: string | null;
  onOpen?: Open;
}) {
  const res = useCachedResource<Journey>(`crm:journey:${entity}:${id}:${stageId ?? ""}`, () =>
    getJourney(entity, id),
  );
  return (
    <JourneyView
      journey={res.data ?? null}
      failed={!res.data && res.error !== null}
      entity={entity}
      onRetry={res.refresh}
      onOpen={onOpen}
    />
  );
}

export function JourneyView({
  journey,
  failed = false,
  entity,
  onRetry,
  onOpen,
  all = false,
}: {
  journey: Journey | null;
  failed?: boolean;
  entity: JourneyEntity;
  onRetry?: () => void;
  onOpen?: Open;
  /** Start with each stage on show. */
  all?: boolean;
}) {
  const [open, setOpen] = useState(all);
  const items = journey?.items ?? [];
  const hidden = journeyHidden(items, open);
  const folds = journeyHidden(items, false);
  // A wide page shows one row that scrolls. It opens at the end, at "Now", also
  // when the panel grows into the wide page.
  const row = useRef<HTMLOListElement>(null);
  // The cells that are out of view in that row, so its header can say so.
  const [out, setOut] = useState({ before: 0, after: 0 });
  useEffect(() => {
    const el = row.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const count = () => {
      const box = el.getBoundingClientRect();
      const cells = [...el.children].map((c) => c.getBoundingClientRect());
      setOut({
        before: cells.filter((c) => c.right <= box.left + 1).length,
        after: cells.filter((c) => c.left >= box.right - 1).length,
      });
    };
    const seen = new ResizeObserver(() => {
      el.scrollLeft = el.scrollWidth;
      count();
    });
    seen.observe(el);
    el.addEventListener("scroll", count, { passive: true });
    return () => {
      seen.disconnect();
      el.removeEventListener("scroll", count);
    };
  }, [items.length]);
  const page = (by: number) => row.current?.scrollBy({ left: by * row.current.clientWidth });
  const other = journey ? otherRecord(journey, entity) : null;
  const notes = journeyNotes(items);
  const empty = notes.length === 0 ? emptyLine(items, entity) : null;
  return (
    <section
      aria-label="Journey"
      data-journey-strip=""
      className="@container border-b border-border px-4 py-3"
    >
      <div className="mb-2 flex min-h-6 items-center justify-between gap-2">
        <h3 className="min-w-0 flex-1 text-xs font-medium text-muted-foreground">Journey</h3>
        {folds > 0 && (
          <Button variant="ghost" size="sm" className="@lg:hidden" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? "Show fewer" : `Show ${folds} earlier`}
          </Button>
        )}
        {out.before + out.after > 0 && (
          <span className="hidden @lg:inline-flex">
            <Button
              variant="ghost"
              size="sm"
              icon={out.before ? "ChevronLeft" : "ChevronRight"}
              onClick={() => page(out.before ? -1 : 1)}
            >
              {out.before ? `${out.before} earlier` : `${out.after} later`}
            </Button>
          </span>
        )}
        {other && onOpen && (
          <Button variant="ghost" size="sm" onClick={() => onOpen(other.entity, other.id)}>
            {other.label}
          </Button>
        )}
      </div>
      {failed ? (
        <p role="alert" className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <Icon name="AlertTriangle" className="h-3.5 w-3.5 text-warning" />
          The journey did not load.
          <Button variant="secondary" size="sm" onClick={onRetry}>
            Try again
          </Button>
        </p>
      ) : !journey ? (
        <div role="status" aria-busy="true" aria-label="Reading the journey" className="grid grid-cols-1 gap-x-2 gap-y-1.5 @xs:grid-cols-2 @lg:grid-cols-5">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-10" />
          ))}
        </div>
      ) : (
        <>
          <ol
            ref={row}
            aria-label="Stages, the oldest first"
            // The row scrolls on a wide page, so the arrow keys have to reach it.
            tabIndex={items.length > WIDE_FIT ? 0 : undefined}
            className="grid grid-cols-1 gap-x-2 gap-y-1.5 @xs:grid-cols-2 @lg:flex @lg:snap-x @lg:overflow-x-auto @lg:pb-1.5"
          >
            {journey.first_touch && <TouchCell touch={journey.first_touch} folded={hidden > 0} />}
            {items.map((item, i) => (
              <Cell key={`${item.kind}-${i}`} item={item} folded={i < hidden} />
            ))}
          </ol>
          {empty && <p className="mt-2 text-xs text-muted-foreground">{empty}</p>}
          {notes.map((note) => (
            <p key={note} className="mt-2 text-xs text-muted-foreground">
              {note}
            </p>
          ))}
        </>
      )}
    </section>
  );
}

/** The look of one mark. The icon carries the colour, and the words stay readable. */
const MARK = {
  neutral: { icon: "RotateCcw", tint: "text-muted-foreground" },
  warning: { icon: "AlertTriangle", tint: "text-warning" },
  success: { icon: "CheckCircle2", tint: "text-success" },
  destructive: { icon: "XCircle", tint: "text-destructive" },
} as const;

/** The fewest cells that can need a scroll. The row holds 3, 4 or 6 whole cells. */
const WIDE_FIT = 3;

/** Where the record came from (CRX 5d). The words are outside text, drawn as text. */
function TouchCell({ touch, folded }: { touch: NonNullable<Journey["first_touch"]>; folded: boolean }) {
  return (
    <li
      data-journey-touch=""
      className={`${folded ? "hidden @lg:block " : ""}min-w-0 rounded-md border-l-2 border-dashed border-border px-2.5 py-1 @lg:min-w-36 @lg:flex-1`}
    >
      <p className="text-xs font-medium text-foreground">First touch</p>
      <p className="break-words text-xs text-foreground">{touch.words}</p>
      {touch.at && <p className="text-xs text-muted-foreground">{shortDate(touch.at)}</p>}
    </li>
  );
}

/** *folded*: the cell shows on a wide page only. */
function Cell({ item, folded }: { item: JourneyItem; folded: boolean }) {
  const line = cellLine(item);
  const usual = cellUsual(item);
  return (
    <li
      aria-current={item.now ? "step" : undefined}
      className={`${folded ? "hidden @lg:block " : ""}min-w-0 rounded-md border-l-2 px-2.5 py-1 @lg:min-w-[calc((100%-1rem)/3)] @lg:flex-1 @lg:snap-start @2xl:min-w-[calc((100%-1.5rem)/4)] @4xl:min-w-[calc((100%-2.5rem)/6)] ${
        item.now
          ? "border-primary bg-primary/10"
          : item.kind === "converted"
            ? "border-foreground/40 bg-muted/60"
            : "border-border"
      }`}
    >
      <p className="break-words text-xs font-medium text-foreground">
        {cellTitle(item)}
        {item.now && (
          <span className="whitespace-nowrap font-normal text-muted-foreground">
            {" · "}
            <Icon name="MapPin" className="mr-0.5 inline-block h-3 w-3 align-[-1px] text-primary" />
            <span className="font-medium text-foreground">Now</span>
          </span>
        )}
      </p>
      {cellMarks(item).map((mark) => (
        <p key={mark.text} className="flex min-w-0 items-start gap-1 text-xs text-foreground">
          <Icon name={MARK[mark.tone].icon} className={`mt-0.5 h-3 w-3 shrink-0 ${MARK[mark.tone].tint}`} />
          <span className="min-w-0 break-words">{mark.text}</span>
        </p>
      ))}
      {line && <p className="text-xs text-muted-foreground">{line}</p>}
      {usual && (
        // A narrow cell has no place for the count. It is on hover, and read aloud.
        <p className="text-xs text-muted-foreground" title={`From ${usual.visits} that ended`}>
          {usual.median}
          <span className="sr-only @lg:not-sr-only"> · {usual.visits}</span>
        </p>
      )}
    </li>
  );
}
