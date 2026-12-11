"use client";

/**
 * What a live form with changes that are not published says (CRM-M10 WF-3c, task 6092): that visitors still
 * see the old page, who saved the changes and when, what changes, and Discard. The Update button stands in the
 * header of the editor. `ClashList` shows when the live form changed under the draft.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import { accentForHue } from "@/lib/statusAccent";
import { draftChanges, savedWords, type Change, type Clash } from "../../lib/forms/drafts";
import type { Form, FormsLists } from "../../lib/forms/types";

const AMBER = accentForHue("amber");

export const WAITING = "Visitors do not see your changes until you press Update.";
export const stateWords = (status: Form["status"]): string => `${status === "paused" ? "Paused" : "Live"}, with changes not published`;

/** Each part that changes, with a line for each change. The words come from the form, so they are text only. */
export function ChangeList({ changes, label }: { changes: Change[]; label: string }) {
  return (
    <dl aria-label={label} className="space-y-2 text-xs" data-forms-changes="">
      {changes.map((c) => (
        <div key={c.label}>
          <dt className="font-medium text-foreground">{c.label}</dt>
          {c.lines.map((line, n) => (
            <dd key={n} className="break-words text-muted-foreground [overflow-wrap:anywhere]">{line}</dd>
          ))}
        </div>
      ))}
    </dl>
  );
}

export const EDITS_FIRST = "Save or undo your edits before you pause, resume or close the form.";
export const ASK_TO_UPDATE = "Ask a CRM admin to update the form.";

export default function DraftBar({ form, lists, dirty, busy, notice, onDiscard, canUpdate = true }: { form: Form; lists: FormsLists; /** The member has edits that are not saved. */ dirty: boolean; busy: boolean; /** What a "Go back" did. */ notice: readonly string[]; onDiscard: () => void; /** A CRM admin. Each other member reads who to ask. */ canUpdate?: boolean }) {
  const [open, setOpen] = useState(false);
  const changes = form.pending ? draftChanges(form, lists) : [];
  const saved = form.pending ? savedWords(form, lists) : "";
  return (
    <section aria-label={stateWords(form.status)} className="border-b border-border bg-card px-4 py-2" data-forms-draft="">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <p className="min-w-0 flex-1 basis-64 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1.5 text-sm font-medium text-foreground">
            <span aria-hidden="true" className={`size-2 shrink-0 rounded-full ${AMBER.dot}`} />
            {stateWords(form.status)}
          </span>
          <span className="block">
            {WAITING} {canUpdate ? "" : `${ASK_TO_UPDATE} `}
            {saved} {dirty && canUpdate ? EDITS_FIRST : ""}
          </span>
        </p>
        {form.pending ? (
          <span className="flex flex-wrap items-center gap-1">
            <Button variant="ghost" size="sm" icon={open ? "ChevronUp" : "ChevronDown"} aria-expanded={open} onClick={() => setOpen((v) => !v)}>
              What changes
            </Button>
            {canUpdate ? (
              <Button variant="ghost" size="sm" icon="Undo2" disabled={busy} onClick={onDiscard}>
                Discard changes
              </Button>
            ) : null}
          </span>
        ) : null}
      </div>
      {notice.length > 0 ? (
        <div role="status" className="mt-1.5 space-y-0.5 text-xs text-foreground" data-forms-restored="">
          {notice.map((line) => (
            <p key={line}>{line}</p>
          ))}
        </div>
      ) : null}
      {open && changes.length > 0 ? (
        <div className="mt-2 max-h-48 max-w-3xl overflow-y-auto border-t border-border pt-2">
          <ChangeList changes={changes} label="What Update changes" />
          {dirty ? <p className="mt-2 text-xs text-muted-foreground">The edits that you did not save are not in this list.</p> : null}
        </div>
      ) : null}
    </section>
  );
}

/** The live form changed after the draft began. The member picks for each part. Nothing is lost until then. */
export function ClashList({ changes, busy, onKeepLive, onUseMine }: { changes: Clash[]; busy: boolean; onKeepLive: (keys: string[]) => void; onUseMine: (keys: string[]) => void }) {
  return (
    <section aria-label="Parts that changed on the live form" className="space-y-2 border-b border-border bg-card px-4 py-2.5" data-forms-clash="">
      <p role="alert" className="text-xs font-medium text-foreground">
        Someone changed the live form after you began. Choose what to keep, then press Update.
      </p>
      <ul className="space-y-2">
        {changes.map((c) => (
          <li key={c.label} className="flex flex-wrap items-center gap-x-3 gap-y-1.5" data-forms-clash-part={c.label}>
            <div className="min-w-0 flex-1 basis-56 text-xs">
              <p className="font-medium text-foreground">{c.label}</p>
              {c.live?.length ? <p className="break-words text-muted-foreground [overflow-wrap:anywhere]">Live now: {c.live.join(" ")}</p> : null}
              <p className="break-words text-muted-foreground [overflow-wrap:anywhere]">Your change: {c.lines.join(" ")}</p>
            </div>
            <span className="flex flex-wrap gap-1">
              <Button variant="secondary" size="sm" disabled={busy} onClick={() => onKeepLive(c.keys)} aria-label={`Keep the live value of ${c.label}`}>
                Keep the live value
              </Button>
              <Button variant="ghost" size="sm" disabled={busy} onClick={() => onUseMine(c.keys)} aria-label={`Use my change of ${c.label}`}>
                Use my change
              </Button>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
