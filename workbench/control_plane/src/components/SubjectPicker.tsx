"use client";

/**
 * The one picker of teams and people (KB-2r1, task 836).
 *
 * Integrations "Who can use" (ACC-2) built it, and Knowledge "Who can see"
 * uses the same control. Each row is a checkbox with a name and a hint. A
 * caller may put one control at the end of a ticked row with `trailing`, for
 * example the level of a grant. Without `trailing`, each row draws as it did
 * in ACC-2. The pure rules are in `lib/subjectPicker.ts`.
 *
 * Do not add a second picker of teams and people. Extend this one.
 */

import type { ReactNode } from "react";

import Button from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import Input from "@/components/ui/Input";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { filterChoices, type PickOption } from "@/lib/subjectPicker";

/** The state of one picker list. */
export interface PickList {
  options: PickOption[];
  loading: boolean;
  /** The read failed, and there is nothing to show from before. */
  error: string | null;
  onRetry: () => void;
}

export default function SubjectPicker({
  title,
  list,
  picked,
  query,
  onQuery,
  onToggle,
  empty,
  disabled,
  trailing,
}: {
  title: string;
  list: PickList;
  picked: readonly string[];
  /** Present on a list with a search box. */
  query?: string;
  onQuery?: (value: string) => void;
  onToggle: (value: string) => void;
  /** What an empty list says. */
  empty: string;
  disabled: boolean;
  /** One control at the end of a ticked row, outside its label. */
  trailing?: (value: string) => ReactNode;
}) {
  const shown = filterChoices(list.options, query ?? "");
  const noun = title.toLowerCase();
  const failed = `Could not read the ${noun}.`;
  return (
    <fieldset className="flex min-w-0 flex-col gap-1" disabled={disabled}>
      <legend className="mb-1 text-xs font-semibold text-foreground">
        {title}
        {picked.length ? (
          <span className="ml-1.5 font-normal text-muted-foreground">{picked.length} picked</span>
        ) : null}
      </legend>
      {onQuery && list.options.length > 0 ? (
        <Input
          type="search"
          icon="Search"
          value={query ?? ""}
          onChange={(e) => onQuery(e.target.value)}
          placeholder="Search by name or email"
          aria-label={`Search ${noun}`}
        />
      ) : null}
      {list.loading ? (
        <div role="status" aria-label={`Loading ${noun}`}>
          <SkeletonRows count={3} />
        </div>
      ) : null}
      {list.error ? (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-xs text-destructive">
          <span className="min-w-0 break-words">
            {list.error === failed ? failed : `${failed} ${list.error}`}
          </span>
          <Button variant="secondary" size="sm" icon="RefreshCw" onClick={list.onRetry}>
            Try again
          </Button>
        </div>
      ) : null}
      {!list.loading && !list.error && list.options.length === 0 ? (
        <p className="text-xs text-muted-foreground">{empty}</p>
      ) : null}
      {list.options.length > 0 && shown.length === 0 ? (
        <p role="status" className="text-xs text-muted-foreground">
          No match for &ldquo;{query?.trim()}&rdquo;.
        </p>
      ) : null}
      {shown.length > 0 ? (
        <ul className="flex flex-col">
          {shown.map((o) => {
            const end = trailing && picked.includes(o.value) ? trailing(o.value) : null;
            const row = (
              <label
                className={`flex cursor-pointer items-center gap-2 rounded-md px-1 py-1 hover:bg-secondary${trailing ? " min-w-0 flex-1" : ""}`}
              >
                <Checkbox
                  size="sm"
                  checked={picked.includes(o.value)}
                  onChange={() => onToggle(o.value)}
                />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-xs text-foreground">{o.label}</span>
                  {o.hint ? (
                    <span className="block truncate text-[11px] text-muted-foreground">{o.hint}</span>
                  ) : null}
                </span>
              </label>
            );
            return trailing ? (
              <li key={o.value} className="flex items-center gap-2" data-subject={o.value}>
                {row}
                {end}
              </li>
            ) : (
              <li key={o.value}>{row}</li>
            );
          })}
        </ul>
      ) : null}
    </fieldset>
  );
}
