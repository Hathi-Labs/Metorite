"use client";

/**
 * Settings → Group values (CRX rung 2b, task 6056, crm_complete.md §5 2b).
 *
 * One card for a CRM admin, while `CRM_VALUE_GROUPS_ORGS` holds the company.
 * A lead source is free text, so one source has many names. The admin puts the
 * names that mean the same into one group:
 *
 * - **Suggestions.** "Suggest groups" asks which names mean the same. A
 *   suggestion changes no count until the admin uses it.
 * - **Groups.** Each group with its names. The admin renames or deletes it, or
 *   takes a name out.
 * - **Not in a group.** Each other lead source, with a list that puts it into
 *   a group or starts a new one.
 *
 * Each write runs at once and offers Undo in the one `SaveMark` of the card
 * (M5, M7). Each write is also one row of the Change history.
 *
 * `lib/valueGroups.ts` holds the words, the calls and the Undo of each write.
 * `ValueGroupsView` takes props only, so a test reads its markup.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import SaveMark, { type SaveMarkProps } from "@/components/ui/SaveMark";
import SelectButton from "@/components/ui/SelectButton";
import { failureWords } from "@/lib/failureWords";
import { useAction, type ActionSpec } from "@/lib/useAction";

import { TRY_AGAIN } from "../lib/api";
import { useValueGroups } from "../lib/useValueGroups";
import {
  ADD_PROMPT,
  ALL_GROUPED,
  DELETE_LABEL,
  DISMISS_LABEL,
  GROUPS_HEADING,
  GROUP_NAME_MAX,
  NEW_GROUP,
  NO_GROUPS,
  NO_VALUES,
  RENAME_LABEL,
  SUGGESTIONS_HEADING,
  SUGGESTIONS_NOTE,
  SUGGEST_LABEL,
  USE_LABEL,
  VALUES_HEADING,
  VALUES_SHOWN,
  VALUE_GROUPS_NOTE,
  VALUE_GROUPS_TITLE,
  addSpec,
  approveSpec,
  approved,
  createGroup,
  deleteGroup,
  groupChoices,
  leadsText,
  makeSpec,
  patchGroup,
  restoreGroup,
  proposed,
  removeSpec,
  renameSpec,
  suggestGroups,
  suggestedText,
  takeOutSpec,
  type ValueGroup,
  type ValueGroupsBody,
} from "../lib/valueGroups";
import { Card, STATE_ROW } from "./SettingsCards";

/** What the card does with a click. Each one is one write. */
export type ValueGroupHandlers = {
  onUse: (group: ValueGroup) => void;
  onRemove: (group: ValueGroup) => void;
  onRename: (group: ValueGroup, label: string) => void;
  onTakeOut: (group: ValueGroup, value: string) => void;
  onAdd: (group: ValueGroup, value: string) => void;
  onNew: (value: string) => void;
};

/** The names of a group, each with its leads, and a way out of the group. */
function Names({
  group,
  disabled,
  onTakeOut,
}: {
  group: ValueGroup;
  disabled: boolean;
  onTakeOut?: (value: string) => void;
}) {
  return (
    <ul className="mt-1.5 flex flex-wrap gap-1.5" aria-label={`Lead sources in ${group.label}`}>
      {group.values.map(({ value, records }) => (
        <li
          key={value}
          className="inline-flex max-w-full items-center rounded-md bg-secondary py-0.5 pl-2 text-xs"
        >
          <span className="min-w-0 truncate text-foreground" title={value}>
            {value}
          </span>
          <span className="shrink-0 px-1.5 text-muted-foreground" title={leadsText(records)}>
            {records.toLocaleString("en-US")}
          </span>
          {onTakeOut && (
            <Button
              variant="ghost"
              size="icon-xs"
              icon="X"
              disabled={disabled}
              aria-label={`Take ${value} out of ${group.label}`}
              title="Take out of the group"
              onClick={() => onTakeOut(value)}
            />
          )}
        </li>
      ))}
    </ul>
  );
}

/** The name and the leads of one group. */
function GroupName({ group }: { group: ValueGroup }) {
  return (
    <p className="min-w-0 flex-1 basis-24 break-words text-sm text-foreground">
      {group.label}
      <span className="ml-2 whitespace-nowrap text-xs text-muted-foreground">{leadsText(group.records)}</span>
    </p>
  );
}

function SuggestionRow({
  group,
  disabled,
  handlers,
}: {
  group: ValueGroup;
  disabled: boolean;
  handlers: ValueGroupHandlers;
}) {
  return (
    <li className="px-4 py-3" data-value-group="proposed">
      <div className="flex flex-wrap items-center gap-2">
        <GroupName group={group} />
        <div className="ml-auto flex shrink-0 items-center gap-1">
          <Button variant="secondary" size="sm" disabled={disabled} onClick={() => handlers.onUse(group)}>
            {USE_LABEL}
          </Button>
          <Button variant="ghost" size="sm" disabled={disabled} onClick={() => handlers.onRemove(group)}>
            {DISMISS_LABEL}
          </Button>
        </div>
      </div>
      <Names group={group} disabled={disabled} />
    </li>
  );
}

function GroupRow({
  group,
  disabled,
  handlers,
}: {
  group: ValueGroup;
  disabled: boolean;
  handlers: ValueGroupHandlers;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const name = (draft ?? "").trim();
  const save = () => {
    if (name && name !== group.label) handlers.onRename(group, name);
    setDraft(null);
  };
  return (
    <li className="px-4 py-3" data-value-group="approved">
      <div className="flex flex-wrap items-center gap-2">
        {draft === null ? (
          <>
            <GroupName group={group} />
            <div className="ml-auto flex shrink-0 items-center gap-1">
              <Button variant="ghost" size="sm" disabled={disabled} onClick={() => setDraft(group.label)}>
                {RENAME_LABEL}
              </Button>
              <Button variant="ghost" size="sm" disabled={disabled} onClick={() => handlers.onRemove(group)}>
                {DELETE_LABEL}
              </Button>
            </div>
          </>
        ) : (
          <form
            className="flex min-w-0 flex-1 flex-wrap items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              save();
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") setDraft(null);
            }}
          >
            <Input
              autoFocus
              className="min-w-0 flex-1 basis-40"
              value={draft}
              maxLength={GROUP_NAME_MAX}
              aria-label={`New name of ${group.label}`}
              onChange={(e) => setDraft(e.target.value)}
            />
            <Button type="submit" size="sm" disabled={disabled || !name}>
              Save name
            </Button>
            <Button variant="ghost" size="sm" type="button" onClick={() => setDraft(null)}>
              Cancel
            </Button>
          </form>
        )}
      </div>
      <Names group={group} disabled={disabled} onTakeOut={(value) => handlers.onTakeOut(group, value)} />
    </li>
  );
}

/** The heading of a part. The first one also holds the result of the last write. */
function Heading({
  children,
  note,
  right,
}: {
  children: string;
  note?: string;
  right?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-x-3 px-4 pt-3">
      <div className="min-w-0">
        <h3 className="flex min-h-6 items-center text-[11px] font-medium text-muted-foreground">{children}</h3>
        {note && <p className="text-xs text-muted-foreground">{note}</p>}
      </div>
      {right}
    </div>
  );
}

/** The card, drawn from props only. */
export function ValueGroupsView({
  body,
  loading = false,
  error = null,
  onRetry,
  busy,
  asking = false,
  onSuggest,
  note = null,
  mark,
  handlers,
}: {
  body: ValueGroupsBody | null;
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  /** A write runs. */
  busy: boolean;
  /** "Suggest groups" runs. */
  asking?: boolean;
  onSuggest: () => void;
  /** What "Suggest groups" found, or why it did not. */
  note?: { text: string; failed: boolean } | null;
  /** The result of the last write. */
  mark: SaveMarkProps["action"];
  handlers: ValueGroupHandlers;
}) {
  const [all, setAll] = useState(false);
  if (!body) {
    return (
      <Card title={VALUE_GROUPS_TITLE} note={VALUE_GROUPS_NOTE}>
        {error && !loading ? (
          <div className={STATE_ROW} role="alert">
            <span className="text-destructive">{error || TRY_AGAIN}</span>
            <Button size="sm" variant="secondary" onClick={onRetry}>
              Retry
            </Button>
          </div>
        ) : (
          <p className={STATE_ROW} role="status">
            Loading…
          </p>
        )}
      </Card>
    );
  }
  const disabled = busy || asking;
  const suggestions = proposed(body);
  const groups = approved(body);
  const shown = all ? body.values : body.values.slice(0, VALUES_SHOWN);
  const none = body.values.length === 0;
  const result = <SaveMark action={mark} />;
  return (
    <Card
      title={VALUE_GROUPS_TITLE}
      note={
        <>
          {VALUE_GROUPS_NOTE}
          <span role="status" className={`block ${note?.failed ? "text-destructive" : "text-foreground"}`}>
            {note?.text}
          </span>
        </>
      }
      action={
        body.can_suggest ? (
          <Button
            variant="secondary"
            size="sm"
            icon="Sparkles"
            loading={asking}
            disabled={disabled || body.values.length < 2}
            onClick={onSuggest}
          >
            {SUGGEST_LABEL}
          </Button>
        ) : undefined
      }
    >
      <div className="divide-y divide-border/60">
        {suggestions.length > 0 && (
          <section aria-label={SUGGESTIONS_HEADING}>
            <Heading note={SUGGESTIONS_NOTE} right={result}>
              {SUGGESTIONS_HEADING}
            </Heading>
            <ul className="divide-y divide-border/60">
              {suggestions.map((group) => (
                <SuggestionRow key={group.id} group={group} disabled={disabled} handlers={handlers} />
              ))}
            </ul>
          </section>
        )}
        <section aria-label={GROUPS_HEADING}>
          <Heading right={suggestions.length === 0 ? result : undefined}>{GROUPS_HEADING}</Heading>
          {groups.length === 0 ? (
            <p className="px-4 py-3 text-xs text-muted-foreground">{NO_GROUPS}</p>
          ) : (
            <ul className="divide-y divide-border/60">
              {groups.map((group) => (
                <GroupRow key={group.id} group={group} disabled={disabled} handlers={handlers} />
              ))}
            </ul>
          )}
        </section>
        <section aria-label={VALUES_HEADING}>
          <Heading>{VALUES_HEADING}</Heading>
          {none ? (
            <p className="px-4 py-3 text-xs text-muted-foreground">
              {body.groups.length === 0 ? NO_VALUES : ALL_GROUPED}
            </p>
          ) : (
            <ul className="divide-y divide-border/60">
              {shown.map(({ value, records }) => (
                <li key={value} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2">
                  <p className="min-w-0 flex-1 basis-40 break-words text-sm text-foreground">{value}</p>
                  <span className="shrink-0 text-xs text-muted-foreground">{leadsText(records)}</span>
                  <SelectButton
                    label={`Add ${value} to a group`}
                    widthClass="w-40"
                    value=""
                    prompt={ADD_PROMPT}
                    disabled={disabled}
                    options={groupChoices(groups, value)}
                    onChange={(choice) => {
                      const group = groups.find((g) => g.id === choice);
                      if (group) handlers.onAdd(group, value);
                      else if (choice === NEW_GROUP) handlers.onNew(value);
                    }}
                  />
                </li>
              ))}
            </ul>
          )}
          {!all && body.values.length > shown.length && (
            <div className="border-t border-border/60 px-4 py-3">
              <Button size="sm" variant="secondary" onClick={() => setAll(true)}>
                {`Show all ${body.values.length}`}
              </Button>
            </div>
          )}
          {body.more > 0 && (all || body.values.length === shown.length) && (
            <p className="border-t border-border/60 px-4 py-3 text-xs text-muted-foreground">
              {`${body.more.toLocaleString("en-US")} more lead sources are not in this list.`}
            </p>
          )}
        </section>
      </div>
    </Card>
  );
}

const API = { createGroup, patchGroup, deleteGroup, restoreGroup };

/** Settings → Group values. Admin only: the page draws it for an admin. */
export default function ValueGroupsCard() {
  const groups = useValueGroups(true);
  const save = useAction();
  const [asking, setAsking] = useState(false);
  const [note, setNote] = useState<{ text: string; failed: boolean } | null>(null);

  const write = (spec: ActionSpec<void>) => {
    setNote(null);
    void save.run(spec);
  };

  const suggest = async () => {
    setAsking(true);
    setNote(null);
    try {
      const before = groups.body ?? undefined;
      setNote({ text: suggestedText(before, await suggestGroups()), failed: false });
    } catch (err) {
      setNote({ text: failureWords(err, TRY_AGAIN), failed: true });
    } finally {
      setAsking(false);
    }
  };

  return (
    <div className="flex-1 space-y-6 overflow-y-auto p-4 sm:p-6">
      <ValueGroupsView
        body={groups.body}
        loading={groups.loading}
        error={groups.error}
        onRetry={groups.refresh}
        busy={save.phase === "running"}
        asking={asking}
        onSuggest={() => void suggest()}
        note={note}
        mark={save}
        handlers={{
          onUse: (group) => write(approveSpec(API, group)),
          onRemove: (group) => write(removeSpec(API, group)),
          onRename: (group, label) => write(renameSpec(API, group, label)),
          onTakeOut: (group, value) => write(takeOutSpec(API, group, value)),
          onAdd: (group, value) => write(addSpec(API, group, value)),
          onNew: (value) => write(makeSpec(API, value.slice(0, GROUP_NAME_MAX), [value])),
        }}
      />
    </div>
  );
}
