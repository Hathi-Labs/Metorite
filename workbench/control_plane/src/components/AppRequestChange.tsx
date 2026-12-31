"use client";

/**
 * The values of an app request card: the rows, and the readable change of a Studio request (task 6727).
 *
 * Spec: `project-docs/specs/external_agent_access.md` §19.5 ("The card"). `AppRequestCard` draws both parts under the
 * mark "Text from the app. Check it." or its agent twin.
 *
 * `AppRequestRow` is one row of the call as `payloadRows` gives it. `AppRequestChange` draws a Studio change in words.
 * `lib/appRequestChange.ts` holds each rule of the words, and this file only draws them:
 *
 * - The words of the card are muted ("Cleared", "Adds a line"). A value has the colour of a value.
 * - The list has each field, then the files of the record, then each line with its own files.
 * - Each field has its row. A value that is only an id reads "1 id", so a member sees that the field changes.
 * - Under the list, one line says what the fold holds and the list does not. The fold "Show the exact values" holds the
 *   whole call. It is shut at first, and it stays in the page, so find-in-page opens it.
 *
 * Each value is a React text node, never inner HTML. Fence: `components/AppRequestCard.test.ts`.
 */

import { useMemo } from "react";

import CardFieldValue from "@/components/CardFieldValue";
import Icon from "@/components/Icon";
import CollapsibleSection from "@/components/ui/Collapsible";
import type { AppRequestCall, AppRequestFields, AppRequestFile, FileRow, PayloadRow } from "@/lib/appRequest";
import { EXACT_LABEL, FILE_ID_LINE, studioChange, type ChangeLine, type ChangeRow } from "@/lib/appRequestChange";

const LIST_CLASS = "space-y-1 rounded-md border border-border bg-background/60 px-2.5 py-2";

/** BRAIN-8c. A text with more characters than this, or with a line break, stacks as "Was" and "Now". */
const LONG_VALUE = 48;
const isLong = (v: string) => v.length > LONG_VALUE || v.includes("\n");

/**
 * BRAIN-8c. The old value and the new value, in the pattern of `CardFieldValue`: the old value muted, an arrow, the
 * new value. A long text stacks. Both show whole, as text.
 */
function ChangeValues({ row }: { row: PayloadRow & { old: string } }) {
  if (isLong(row.old) || isLong(row.value)) {
    return (
      <span className="flex min-w-0 flex-col gap-1.5">
        <span className="text-muted-foreground">
          <span className="block text-[11px]">Was</span>
          <CardFieldValue value={row.old} fenced={false} />
        </span>
        <span>
          <span className="block text-[11px] text-muted-foreground">Now</span>
          <CardFieldValue value={row.value} fenced={false} />
        </span>
      </span>
    );
  }
  return (
    <span className="inline-flex min-w-0 max-w-full flex-wrap items-center gap-1">
      <span className="min-w-0 break-words text-muted-foreground">{row.old}</span>
      <Icon name="ArrowRight" size={12} className="shrink-0 text-muted-foreground" aria-label="changes to" />
      <CardFieldValue value={row.value} fenced={false} />
    </span>
  );
}

/** One row of the call: a label and a value, whole. A file row has one bullet for each file. A row with `old` shows both values. */
export function AppRequestRow({ row }: { row: PayloadRow }) {
  return (
    <div className="flex gap-3 text-xs" data-app-request-field={row.key}>
      <dt className="w-24 shrink-0 pt-px text-muted-foreground">{row.label}</dt>
      <dd className="min-w-0 flex-1 whitespace-pre-wrap break-words text-foreground">
        {row.items ? (
          <ul className="space-y-0.5" data-app-request-files="">
            {row.items.map((item, i) => (
              <li key={i} className="flex min-w-0 gap-1.5">
                <span aria-hidden="true" className="text-muted-foreground">•</span>
                <span className="min-w-0 break-words">
                  {item.words ? <span className="text-muted-foreground" data-app-request-words="">{item.words}</span> : null}
                  {item.words && item.name ? " " : null}
                  {item.name ? <CardFieldValue value={item.name} fenced={false} /> : null}
                </span>
              </li>
            ))}
          </ul>
        ) : row.old !== undefined ? (
          <ChangeValues row={{ ...row, old: row.old }} />
        ) : (
          <CardFieldValue value={row.value} fenced={false} />
        )}
        {row.hint ? <span className="mt-0.5 block text-[11px] text-muted-foreground">{row.hint}</span> : null}
      </dd>
    </div>
  );
}

/** Words of the card, never of the app: muted, so a value cannot pass for them. */
function Words({ children }: { children: string }) {
  return <span className="text-muted-foreground" data-app-request-words="">{children}</span>;
}

/** A label of more characters than this takes a line of its own, so it does not make a tall thin column. */
const LONG_LABEL = 40;

function FieldRow({ row }: { row: ChangeRow | FileRow }) {
  if ("items" in row) return <AppRequestRow row={row} />;
  const stacked = row.label.length > LONG_LABEL;
  return (
    <div className={`flex text-xs ${stacked ? "flex-col gap-0.5" : "gap-3"}`} data-app-request-field={row.key}>
      <dt className={`whitespace-pre-wrap break-words pt-px text-muted-foreground ${stacked ? "min-w-0" : "w-24 shrink-0"}`}>{row.label}</dt>
      <dd className="min-w-0 flex-1 whitespace-pre-wrap break-words text-foreground">
        {row.words !== undefined ? <Words>{row.words}</Words> : null}
        {row.value !== undefined ? <CardFieldValue value={row.value} fenced={false} /> : null}
        {row.list ? (
          <ul className="space-y-0.5">
            {row.list.map((text, i) => (
              <li key={i} className="flex min-w-0 gap-1.5">
                <span aria-hidden="true" className="text-muted-foreground">•</span>
                <CardFieldValue value={text} fenced={false} />
              </li>
            ))}
          </ul>
        ) : null}
      </dd>
    </div>
  );
}

function LineGroup({ line }: { line: ChangeLine }) {
  return (
    <div className="py-0.5 text-xs" data-app-request-line={line.key}>
      <dt className="whitespace-pre-wrap break-words font-medium text-foreground">
        {line.label} <span className="font-normal"><Words>{line.words}</Words></span>
      </dt>
      <dd className="mt-1 border-l border-border pl-2.5">
        {line.empty ? <Words>{line.empty}</Words> : (
          <dl className="space-y-1">
            {line.rows.map((row, i) => <FieldRow key={i} row={row} />)}
          </dl>
        )}
      </dd>
    </div>
  );
}

/** The change of a Studio request: the readable list, the line that says what is below, and the fold with the whole call. */
export default function AppRequestChange({ call, files, fields, zone }: {
  call: AppRequestCall;
  files?: readonly AppRequestFile[] | null;
  /** Task 6775. The types, the names and the blanks of the fields, from the server. */
  fields?: AppRequestFields | null;
  /** Task 6940. The zone of each time: the zone of the card. */
  zone?: string;
}) {
  const change = useMemo(() => studioChange(call, files, fields, zone), [call, files, fields, zone]);
  return (
    <div className="space-y-1" data-app-request-change="">
      <dl className={LIST_CLASS}>
        {change.empty ? <div className="text-xs"><Words>{change.empty}</Words></div> : null}
        {/* Two keys of the app can read the same, so the place is the key. */}
        {change.rows.map((row, i) => ("rows" in row ? <LineGroup key={i} line={row} /> : <FieldRow key={i} row={row} />))}
      </dl>
      <p className="break-words text-[11px] text-muted-foreground" data-app-request-below="">{change.below}</p>
      <div data-app-request-exact="">
        <CollapsibleSection label={EXACT_LABEL} defaultOpen={false} keepMounted>
          <dl className={LIST_CLASS}>
            {change.exact.map((row) => <AppRequestRow key={row.key} row={row} />)}
          </dl>
          {change.hasFiles ? <p className="mt-1 break-words text-[11px] text-muted-foreground">{FILE_ID_LINE}</p> : null}
        </CollapsibleSection>
      </div>
    </div>
  );
}
