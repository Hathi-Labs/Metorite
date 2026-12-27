"use client";

/**
 * The values of the record in a Studio write step, as the form draws them
 * (WS-STU BRAIN-5d-2). `StudioWriteForm.tsx` owns the drafts of the fixed
 * values, and this file holds which value comes from the record. Every rule
 * lives in `lib/recordValues.ts`.
 *
 * It starts one read, and only for the owner: the app of each source that a
 * trigger names. It reads no record. With no `record_write.values` in the
 * catalog the context is null, and the form stays as before.
 */

import { useEffect, useMemo, useState, type ReactNode } from "react";

import Button from "@/components/ui/Button";
import { SelectButton } from "@/components/ui/SelectButton";
import { labelOf } from "@/lib/studio/blocks";
import type { FieldSpec } from "@/lib/studio/fieldCheck";
import type { Drafts } from "@/lib/studio/formModel";
import { useCachedResource } from "@/lib/useCachedResource";

import {
  LINK_READERS,
  REMOVE_FIELD,
  activeSource,
  closedTarget,
  holdsValue,
  emptyNote,
  focusLostList,
  gives,
  linkKind,
  linkNote,
  noPickerReason,
  offeredFields,
  otherStarts,
  pickNote,
  readSourceApps,
  sameSource,
  sameWords,
  sourceName,
  sourceOf,
  sourceView,
  storedTaken,
  takenProblem,
  takenWords,
  valueTriggers,
  whoReads,
  withTaken,
  withoutList,
  type SourceView,
  type Taken,
  type Target,
  type ValueSource,
  type ValueTriggers,
} from "../lib/recordValues";
import { SOURCE_KEY } from "../lib/studioWrite";
import type { RecordValueRules, RecordWrite, TriggerSpec } from "../lib/types";

const NOTE = "text-[10px] text-muted-foreground";
const FAILED = "Could not read the app whose records start the workflow. Check the connection, then try again.";
const OLD_VALUE = "This step still holds a value for it, so each run stops. Press “Use these values” to take it out.";
const NO_FIT = "It has no field of the same kind as a field below, so each value here is fixed.";

/** What the triggers and their apps give to the form. Null: the form takes fixed values only. */
export interface ValueContext {
  recordWrite: RecordWrite;
  rules: RecordValueRules;
  triggers: ValueTriggers;
  /** The sources that a trigger gives, and the stored one. Empty while the read is on its way. */
  views: SourceView[];
  state: "ready" | "loading" | "failed";
  retry: () => void;
  /** The name of the app that gets the record. */
  target: string;
  /** The write of the step. Each field of it is asked too. */
  into: Target;
}

/** Read the apps of the sources, for the owner only. *config* names the source of a stored step. */
export function useValueContext(
  isOwner: boolean, recordWrite: RecordWrite | null | undefined, triggers: readonly TriggerSpec[],
  config: Record<string, unknown>, target: string, into: Target | null,
): ValueContext | null {
  const rules = isOwner ? recordWrite?.values : undefined;
  const given = useMemo(() => (rules ? valueTriggers(triggers, rules) : null), [rules, triggers]);
  const stored = sourceOf(config[SOURCE_KEY]);
  const wanted = given ? [...given.sources, ...(stored && gives(given, stored) ? [stored] : [])]
    .filter((s, i, all) => all.findIndex((o) => sameSource(o, s)) === i) : [];
  const ids = [...new Set(wanted.map((s) => s.package_id))].sort();
  const read = useCachedResource(
    ids.length > 0 ? `studio:workflow-value-sources:${ids.join(",")}` : null, () => readSourceApps(ids));
  if (!rules || !recordWrite || !given || !into) return null;
  const apps = read.data;
  return {
    recordWrite, rules, triggers: given, target, into, retry: read.refresh,
    state: apps || ids.length === 0 ? "ready" : read.error && !read.loading ? "failed" : "loading",
    views: apps ? wanted.map((s) => sourceView(s, apps[s.package_id] ?? null, recordWrite)) : [],
  };
}

/** The part of a form that says which values come from the record. */
export interface TakenValues {
  taken: Taken;
  /** True for a field that the form writes from its draft: no taken value, and no closed field. */
  fixed: (key: string) => boolean;
  /** The errors of the form with the refusal of each taken value. */
  errors: (fixed: Record<string, string>) => Record<string, string>;
  /** Give the field a fixed value again. */
  clear: (key: string) => void;
  header: ReactNode;
  picker: (f: FieldSpec) => ReactNode;
  value: (f: FieldSpec, id: string, errorId?: string) => ReactNode;
  save: (edit: Parameters<typeof withTaken>[0]) => ReturnType<typeof withTaken>;
}

/** *shown* are the fields that the form draws. *onChange* runs after each pick and each clear. */
export function useTakenValues(
  ctx: ValueContext | null, shown: readonly FieldSpec[], stored: () => { config: Record<string, unknown>; drafts: Drafts; fields: readonly FieldSpec[] },
  onChange: (key: string) => void,
): TakenValues | null {
  const [taken, setTaken] = useState<Taken>(() => {
    if (!ctx) return {};
    const { config, drafts, fields } = stored();
    return storedTaken(fields, config, drafts);
  });
  const [chosen, setChosen] = useState<ValueSource | null>(null);
  // "Use a fixed value" takes itself off the screen, so the focus goes to the control that comes back.
  const [back, setBack] = useState({ id: "", presses: 0 });
  useEffect(() => { if (back.id) document.getElementById(back.id)?.focus(); }, [back]);
  const [fixed, setFixed] = useState({ key: "", presses: 0 });
  useEffect(() => focusLostList(document, fixed.key), [fixed]);
  if (!ctx) return null;

  const active = activeSource(taken, ctx.triggers, chosen);
  const viewOf = (s: ValueSource | null) => ctx.views.find((v) => sameSource(v, s));
  const view = viewOf(active);
  const offersPicker = ctx.triggers.sources.length > 0;
  const held = Object.values(taken).some((v) => v.key !== null && sameSource(v.source, active));
  const closed = (key: string) => closedTarget(ctx.into, key, ctx.rules);
  const offers = (f: FieldSpec) => (offersPicker ? offeredFields(view ?? null, f, ctx.into, ctx.recordWrite) : []);
  const problems: Record<string, string> = {};
  for (const f of shown) {
    const one = taken[f.key];
    // The owner added each field of a change, so a closed one has to go. A create leaves it out.
    const why = one ? takenProblem(f, one, ctx.triggers, active, viewOf(one.source), ctx.into, ctx.recordWrite, ctx.rules)
      : ctx.into.verb === "update" && closed(f.key) ? `${closed(f.key)} ${REMOVE_FIELD}` : null;
    if (why) problems[f.key] = why;
  }
  const errors = (fixed: Record<string, string>) => {
    const open = Object.entries(fixed).filter(([key]) => !closed(key));
    const all = Object.entries({ ...Object.fromEntries(open), ...problems });
    const listed = new Set(shown.filter((f) => offers(f).length > 0).map((f) => f.key));
    return Object.fromEntries(all.map(([key, text]) => [key, listed.has(key) ? text : withoutList(text)]));
  };
  const clear = (key: string) => {
    setTaken((now) => Object.fromEntries(Object.entries(now).filter(([k]) => k !== key)));
    onChange(key);
  };
  const pick = (key: string, from: string) => {
    if (from === "") {
      setFixed((f) => ({ key, presses: f.presses + 1 }));
      return clear(key);
    }
    setTaken((now) => ({ ...now, [key]: { key: from, source: active } }));
    onChange(key);
  };

  const any = Object.keys(taken).length > 0;
  const linked = shown.some((f) => taken[f.key] && !problems[f.key] && linkKind(f, ctx.rules));
  const lines = [
    noPickerReason(ctx.triggers),
    offersPicker && view?.problem ? `${view.problem} So each new value here is fixed.` : null,
    offersPicker && view && !view.problem ? pickNote(view) : null,
    offersPicker && view && !view.problem && !any && !shown.some((f) => offers(f).length > 0) && shown.some((f) => !closed(f.key)) ? NO_FIT : null,
    ctx.triggers.sources.length > 1 && view ? (held
      ? `Records of more than one kind start this workflow, and a step takes values from one of them: ${sourceName(view)}. To take them from another one, use fixed values first.`
      : "Records of more than one kind start this workflow. A step takes values from one of them.") : null,
  ].filter((l) => l !== null);
  const warnings = any ? [whoReads(ctx.target, view && !view.problem ? view.app : undefined) + (linked ? ` ${LINK_READERS}` : ""), otherStarts(ctx.triggers, active)].filter((l) => l !== null) : [];

  const header = (
    <div className="space-y-1.5" data-record-values="">
      {lines.map((line) => <p key={line} role="note" className={NOTE}>{line}</p>)}
      {ctx.state === "loading" && <p role="status" className={NOTE}>Loading the app whose records start the workflow…</p>}
      {ctx.state === "failed" && (
        <div role="status" className="space-y-1.5">
          <p className="text-[10px] text-destructive">{FAILED}</p>
          <Button variant="secondary" size="sm" onClick={ctx.retry}>Try again</Button>
        </div>
      )}
      {ctx.triggers.sources.length > 1 && !held && ctx.state === "ready" && active && (
        <SelectButton
          label="Record that gives the values"
          value={String(ctx.triggers.sources.findIndex((s) => sameSource(s, active)))}
          defaultValue="0"
          options={ctx.triggers.sources.map((s, i) => {
            const v = viewOf(s);
            return { value: String(i), label: v && !v.problem ? sourceName(v) : "An app that you cannot open now" };
          })}
          onChange={(i) => setChosen(ctx.triggers.sources[Number(i)] ?? null)}
          containFocus
          widthClass="w-full"
        />
      )}
      {warnings.map((line) => <p key={line} role="note" className="text-[10px] text-warning">{line}</p>)}
    </div>
  );

  const picker = (f: FieldSpec) => {
    const from = offers(f);
    if (from.length === 0) return null;
    /** The list says before the choice what a link gives. */
    const same = (o: (typeof from)[number]) => {
      const words = sameWords(o.spec, ctx.rules);
      return words && `T${words.slice(1)}. The card shows the name${o.spec?.many ? "s" : ""}.`;
    };
    const twice = (label: string) => from.filter((o) => o.label === label).length > 1;
    const value = taken[f.key];
    return (
      <SelectButton
        label={`Where ${labelOf(f)} comes from`}
        value={value ? value.key ?? "?" : ""}
        prompt="Pick again"
        options={[
          { value: "", label: "Fixed value" },
          ...from.map((o) => ({
            value: o.key, label: o.label, group: view ? `From the ${sourceName(view)}` : undefined,
            ...(same(o) ? { description: same(o)! } : {}),
            ...(twice(o.label) ? { hint: o.key } : {}),
          })),
        ]}
        onChange={(key) => pick(f.key, key)}
        filterAbove={8}
        // This list is the one way back to a fixed value, so a keyboard must reach it.
        containFocus
        align="end"
        widthClass="max-w-[9rem]"
      />
    );
  };

  const value = (f: FieldSpec, id: string, errorId?: string) => {
    const one = taken[f.key];
    const shut = closed(f.key);
    if (!one) {
      return shut && (
        <div id={id} role="note" tabIndex={-1} aria-describedby={errorId} data-closed-field=""
          className="cc-link min-w-0 break-words rounded-md bg-muted px-2 py-1.5 text-xs text-muted-foreground">
          {ctx.into.verb === "update" ? "No value can go here" : shut}
          {/* A create drops a stored fixed value with its next save, and each run stops until then. */}
          {ctx.into.verb !== "update" && holdsValue(stored().config, f.key) && ` ${OLD_VALUE}`}
        </div>
      );
    }
    const words = takenWords(one, viewOf(one.source), f, ctx.rules);
    const notes = problems[f.key] ? [] : [linkNote(f, ctx.rules), emptyNote(f, one, viewOf(one.source))].filter((n) => n !== null);
    return (
      <div className="space-y-1.5" data-taken-value="">
        <div id={id} role="group" tabIndex={-1} aria-label={`${labelOf(f)}: ${words.title}. ${words.from}`} aria-describedby={errorId}
          className="cc-link min-w-0 break-words rounded-md bg-muted px-2 py-1.5 text-xs text-foreground">
          {words.title}
          {words.from && <span className="block text-[10px] text-muted-foreground">{words.from}</span>}
        </div>
        {notes.map((n) => <p key={n} className={NOTE}>{n}</p>)}
        {/* The list beside the label holds "Fixed value". The button stands only where there is no list. */}
        {offers(f).length === 0 && !(shut && ctx.into.verb === "update") && (
          <Button type="button" variant="secondary" size="sm" aria-label={`${shut ? "Leave out" : "Use a fixed value for"} ${labelOf(f)}`}
            onClick={() => {
              clear(f.key);
              setBack((b) => ({ id, presses: b.presses + 1 }));
            }}>
            {shut ? "Leave it out" : "Use a fixed value"}
          </Button>
        )}
      </div>
    );
  };

  return {
    taken, errors, clear, header, picker, value,
    fixed: (key) => !taken[key] && !closed(key),
    save: (edit) => {
      const keys = new Set(shown.map((f) => f.key));
      const mine = Object.fromEntries(Object.entries(taken).filter(([k]) => keys.has(k)));
      return withTaken(edit, mine, problems, active, ctx.state === "ready");
    },
  };
}
