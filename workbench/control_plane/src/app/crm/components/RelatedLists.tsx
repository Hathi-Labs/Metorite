"use client";

/**
 * The related lists of a record page (WS-53 CRM-Q3, spec section 18.4).
 *
 * A company shows its contacts and its deals. A contact shows its deals. A
 * deal shows its contacts with their roles, and that section stays in
 * `FieldsPanel` because it also holds the primary star and the detach verb.
 *
 * Each row opens that record. The rows come from the existing list routes
 * with a filter (`?company_id=`, `?contact_id=`), so a related row is the same
 * row the list shows.
 *
 * "View all" (CRM-UI-4) opens that list in the CRM, with the same filter in
 * the address. It is a real link, so a modified click opens a new tab.
 */

import { ControlLink } from "@/components/ControlLink";

import { lastTouchedLine, relatedListView, relatedSections, showingLine } from "../lib/related";
import type { RelatedLists as Related } from "../lib/related";
import type { EntitySlug } from "../lib/types";
import { viewHref, type CrmView } from "../lib/urlState";

type Row = Record<string, unknown>;

export default function RelatedLists({
  entity,
  recordId,
  related,
  onOpen,
  onViewAll,
  onRetry,
}: {
  entity: EntitySlug;
  /** The open record, for the "View all" links. */
  recordId?: string;
  related: Related;
  onOpen: (entity: EntitySlug, id: string) => void;
  /** Show a CRM list. With none, no "View all" draws. */
  onViewAll?: (view: CrmView) => void;
  onRetry?: () => void;
}) {
  const sections = relatedSections(entity, related);
  if (sections.length === 0) return null;
  return (
    <div className="border-t border-border" aria-label="Related lists">
      {sections.map((section) => {
        const all =
          onViewAll && recordId && !related.failed && section.rows.length > 0
            ? relatedListView(entity, recordId, section.entity)
            : null;
        const touched = related.failed ? null : lastTouchedLine(section.rows);
        const showing = related.failed ? null : showingLine(section);
        return (
          <section key={section.title} className="border-b border-border px-4 py-3 last:border-b-0">
            <div className="mb-2 flex items-baseline justify-between gap-2">
              <h3 className="text-[10px] uppercase tracking-wide text-muted-foreground">
                {section.title}
                <span className="ml-1.5 normal-case text-muted-foreground/80">
                  {related.failed ? "" : section.total || section.rows.length}
                </span>
              </h3>
              {all && onViewAll ? (
                <ControlLink
                  href={viewHref(all)}
                  onActivate={() => onViewAll(all)}
                  aria-label={`View all ${section.title.toLowerCase()}`}
                  className="shrink-0 rounded-md px-1 text-[11px] text-primary underline-offset-2 hover:underline"
                >
                  View all
                </ControlLink>
              ) : null}
            </div>
            {related.failed ? (
              <p className="text-xs text-muted-foreground">
                Could not load this list.{" "}
                {onRetry && (
                  <button
                    type="button"
                    onClick={onRetry}
                    className="text-primary underline underline-offset-2"
                  >
                    Retry
                  </button>
                )}
              </p>
            ) : section.rows.length === 0 ? (
              <p className="text-xs text-muted-foreground">{section.empty}</p>
            ) : (
              <ul className="space-y-1">
                {section.rows.map((row: Row) => (
                  <li key={String(row.id)}>
                    <button
                      type="button"
                      onClick={() => onOpen(section.entity, String(row.id))}
                      className="flex w-full min-w-0 items-baseline gap-2 rounded-md px-1 py-1 text-left tech-transition hover:bg-secondary/50"
                    >
                      <span className="min-w-0 flex-1 truncate text-xs text-foreground">
                        {section.name(row)}
                      </span>
                      <span className="max-w-[45%] shrink-0 truncate text-[10px] text-muted-foreground">
                        {section.detail(row)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {showing || touched ? (
              <p className="mt-1.5 text-[10px] text-muted-foreground">
                {[showing, touched].filter(Boolean).join(" · ")}
              </p>
            ) : null}
          </section>
        );
      })}
    </div>
  );
}
