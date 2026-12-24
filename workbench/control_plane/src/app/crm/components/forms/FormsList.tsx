"use client";

/**
 * The list of forms (CRM-M10, tasks 4934 and 4942): a table on a desktop and a
 * card on a phone. Each row has a name, a status pill, where submissions go,
 * the submissions of the last 7 days, the last change and a menu. With no form it shows
 * the shared empty state with one primary button.
 */

import { ControlLink } from "@/components/ControlLink";
import { StatusChip } from "@/components/StatusChip";
import { EmptyState } from "@/components/EmptyState";
import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import {
  rowActions,
  rowOpensOnClick,
  seenText,
  STATUS_WORDS,
  statusAccentOf,
  submissionsText,
  targetText,
  updatedText,
  type RowAction,
} from "../../lib/forms/listModel";
import type { FormSummary, FormTargetDef } from "../../lib/forms/types";
import { DEFAULT_VIEW, openForm, viewHref } from "../../lib/urlState";
import RowMenu from "./RowMenu";
import StartBox from "./StartBox";
import type { TemplateId } from "../../lib/forms/templates";

export const FORMS_EMPTY = "No forms yet.";
export const PENDING_LINE = "With changes not published";
export const FORMS_EMPTY_HINT = "A form lets visitors on your website send you a lead.";

const GRID = "@3xl:grid-cols-[minmax(0,2fr)_5.5rem_minmax(0,2fr)_6rem_7rem_2.25rem]";

const ICONS: Record<RowAction, string> = {
  edit: "Pencil",
  duplicate: "Copy",
  embed: "Code",
  pause: "CirclePause",
  close: "CircleX",
  publish: "Radio",
  delete: "Trash2",
};

export default function FormsList({
  forms,
  targets,
  hasMore = false,
  onMore,
  loading,
  error,
  onRetry,
  onNew,
  onAction,
  start,
}: {
  forms: readonly FormSummary[] | null;
  targets: readonly FormTargetDef[];
  /** The server has more rows than the list shows. */
  hasMore?: boolean;
  onMore?: () => void;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  onNew: () => void;
  onAction: (id: string, action: RowAction) => void;
  /**
   * The start box (WF-3a, `CRM_FORM_STUDIO_ORGS`). Absent: the list is as it was. Present: the box shows
   * over the list, or in place of the empty state, and each row can be copied.
   */
  start?: { onSentence: (words: string) => void; onTemplate: (id: TemplateId) => void; busy: TemplateId | null; sentence?: boolean };
}) {
  const startBox = (compact: boolean) =>
    start ? <StartBox {...start} onBlank={onNew} compact={compact} /> : null;
  const header = (
    <div className="flex items-center justify-between gap-3 border-b border-border px-4 py-2.5">
      <h2 className="text-sm font-semibold text-foreground">
        Forms{forms ? <span className="ml-2 text-xs font-normal text-muted-foreground">{forms.length}</span> : null}
      </h2>
      <Button variant={start ? "secondary" : "primary"} size="sm" icon="Plus" data-guide="crm.new-form" onClick={onNew}>
        New form
      </Button>
    </div>
  );
  if (error) {
    return (
      <div className="flex min-h-0 flex-1 flex-col">
        {header}
        <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center" role="alert">
          <p className="text-sm text-muted-foreground">{error}</p>
          <Button variant="secondary" size="sm" onClick={onRetry}>
            Try again
          </Button>
        </div>
      </div>
    );
  }
  if (!forms || (loading && forms.length === 0)) {
    return (
      <div className="flex min-h-0 flex-1 flex-col">
        {header}
        <div className="space-y-2 p-4" role="status" aria-label="Loading forms">
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      </div>
    );
  }
  if (forms.length === 0) {
    return (
      <div className="flex min-h-0 flex-1 flex-col">
        {header}
        {start ? (
          <div className="min-h-0 flex-1 overflow-y-auto">
            {startBox(false)}
            <p className="px-4 py-6 text-center text-sm text-muted-foreground">
              {FORMS_EMPTY} {FORMS_EMPTY_HINT}
            </p>
          </div>
        ) : (
          <EmptyState
            icon="ClipboardList"
            message={FORMS_EMPTY}
            hint={FORMS_EMPTY_HINT}
            action={{ label: "Create form", icon: "Plus", onClick: onNew }}
          />
        )}
      </div>
    );
  }
  return (
    <div className="@container flex min-h-0 flex-1 flex-col" data-forms-list="">
      {header}
      <div className="min-h-0 flex-1 overflow-y-auto">
        {startBox(true)}
        <div
          className={`hidden gap-3 border-b border-border px-4 py-2 text-[11px] font-medium uppercase tracking-wide text-muted-foreground @3xl:grid ${GRID}`}
          aria-hidden
        >
          <span>Name</span>
          <span>Status</span>
          <span>Goes to</span>
          <span className="text-right">Last 7 days</span>
          <span>Updated</span>
          <span />
        </div>
        <ul>
          {forms.map((f) => (
            <li
              key={f.id}
              className={`grid cursor-pointer items-center gap-x-3 gap-y-1 border-b border-border px-4 py-2.5 hover:bg-secondary/40 ${GRID}`}
              data-forms-row={f.id}
              // The whole row opens the form. The name stays a real link for the keyboard.
              onClick={(e) => {
                if (rowOpensOnClick(e.target as Element | null)) onAction(f.id, "edit");
              }}
            >
              <div className="min-w-0">
                <div className="flex min-w-0 items-center gap-2">
                  <ControlLink
                    href={viewHref(openForm(DEFAULT_VIEW, f.id))}
                    onActivate={() => onAction(f.id, "edit")}
                    className="block min-w-0 truncate text-sm font-medium text-foreground hover:underline"
                  >
                    {f.name}
                  </ControlLink>
                  <span className="@3xl:hidden">
                    <StatusChip accent={statusAccentOf(f.status)} label={STATUS_WORDS[f.status]} />
                  </span>
                </div>
                {f.has_pending ? (
                  <p className="text-xs text-muted-foreground" data-forms-pending="">{PENDING_LINE}</p>
                ) : null}
                {seenText(f) ? (
                  <p className="truncate text-[11px] text-muted-foreground" data-forms-seen="">
                    {seenText(f)}
                  </p>
                ) : null}
              </div>
              <span className="hidden @3xl:block">
                <StatusChip accent={statusAccentOf(f.status)} label={STATUS_WORDS[f.status]} />
              </span>
              <span className="min-w-0 truncate text-xs text-muted-foreground @3xl:text-sm">{targetText(f, targets)}</span>
              <span className="text-xs tabular-nums text-muted-foreground @3xl:text-right @3xl:text-sm">
                {submissionsText(f.submissions_7d)}
                <span className="@3xl:hidden"> in 7 days</span>
              </span>
              <span className="text-xs text-muted-foreground @3xl:text-sm">{updatedText(f.updated_at)}</span>
              <span className="justify-self-end @3xl:justify-self-auto">
                <RowMenu
                  label={f.name}
                  items={rowActions(f.status, !!start).map((a) => ({ id: a.id, label: a.label, icon: ICONS[a.id] }))}
                  onPick={(id) => onAction(f.id, id as RowAction)}
                />
              </span>
            </li>
          ))}
        </ul>
        {hasMore ? (
          <div className="flex justify-center p-3">
            <Button variant="secondary" size="sm" onClick={onMore}>
              Show more
            </Button>
          </div>
        ) : null}
      </div>
    </div>
  );
}
