"use client";

/**
 * The body of the publish card of a Studio app (`ai_studio.md` §6.3, the code-first flow; owner report of
 * 2026-12-10: the plan card came back before each publish). It draws the groups of `PublishCard`: what
 * changed since the version that the member approved before, then what changed since the live version, then
 * what the publish does. The title and the buttons (Publish, Not yet) belong to `ConfirmationCard`.
 *
 * No « » mark, no id and no hash reaches it: `publishFromEvent` strips the marks, and the server sends words.
 * Fence: `StudioPublishBody.test.tsx`.
 */

import { More, Section } from "@/components/studio/StudioPlanBody";
import { type PublishCard, type PublishRow, rowNote, rowSize } from "@/lib/studio/publishCard";

/** A row of code: the name and what it is, then the lines that changed at the right end. It wraps in a narrow chat. */
function CodeRow({ row }: { row: PublishRow }) {
  const note = rowNote(row);
  const size = rowSize(row);
  return (
    <li className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-3">
      <span className="min-w-0 break-words">
        <span className="font-medium">{row.text}</span>
        {note && <span className="text-muted-foreground"> · {note}</span>}
      </span>
      {size && <span className="text-[11px] tabular-nums text-muted-foreground">{size}</span>}
    </li>
  );
}

export function StudioPublishBody({ publish }: { publish: PublishCard }) {
  return (
    <div data-publish-card="" className="min-w-0 space-y-2.5 text-xs text-foreground">
      {publish.since.length > 0 && (
        <div data-publish-since="" className="rounded-md border border-border bg-secondary/40 px-2 py-1.5">
          <p className="mb-0.5 font-medium">You approved an earlier version. Since then:</p>
          <ul className="list-inside list-disc space-y-0.5 marker:text-muted-foreground">
            {publish.since.map((s, i) => <li key={i} className="break-words">{s}</li>)}
            <More n={publish.sinceMore} />
          </ul>
        </div>
      )}

      {publish.groups.map((g) => (
        <Section key={g.id} id={g.id} title={g.title}>
          {g.rows.some((r) => r.kind !== null) ? (
            <ul className="space-y-0.5">
              {g.rows.map((r, i) => <CodeRow key={i} row={r} />)}
              <More n={g.more} />
            </ul>
          ) : (
            <ul className="list-inside list-disc space-y-0.5 marker:text-muted-foreground">
              {g.rows.map((r, i) => <li key={i} className="break-words">{r.text}</li>)}
              <More n={g.more} />
            </ul>
          )}
        </Section>
      ))}

      {publish.notes && (
        <Section id="notes" title="Release notes">
          <p className="break-words">{publish.notes}</p>
        </Section>
      )}
      {publish.effect && (
        <p data-publish-effect="" className="break-words rounded-md border border-border bg-secondary/40 px-2 py-1.5">
          {publish.effect}
        </p>
      )}
    </div>
  );
}
