"use client";

/**
 * "Only when Status becomes Approved" in one Studio event trigger (WS-STU
 * BRAIN-5f-2). The owner picks the field and the value by name. Every rule and
 * each sentence about a refusal lives in `lib/recordCondition.ts`.
 *
 * The panel draws it only when the catalog holds `record_write.condition`. It
 * starts no read: the app comes from `StudioEventPicker`. A member who is not
 * the owner gets `ConditionText`, with no control.
 */

import { useEffect, useId, useMemo, useState } from "react";

import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import { SelectButton } from "@/components/ui/SelectButton";
import { draftToValue, valueToDraft } from "@/lib/studio/blocks";
import { checkValue, isBlank, type FieldSpec } from "@/lib/studio/fieldCheck";
import type { PackageDetail } from "@/lib/studio/realDoor";

import { filterOf } from "../lib/eventTriggers";
import {
  EVENT_HINT,
  WAITING_NOTE,
  conditionFields,
  conditionOf,
  conditionProblem,
  conditionText,
  hasCondition,
  meaningNote,
  noConditionLabel,
  shapeProblem,
  verbOf,
  type Condition,
} from "../lib/recordCondition";
import { sourceView } from "../lib/recordValues";
import type { RecordConditionRules, RecordWrite, TriggerSpec } from "../lib/types";

const NOTE = "text-[10px] text-muted-foreground";
const WORD = "w-16 shrink-0 whitespace-nowrap text-[11px] text-muted-foreground";

/** What each member who is not the owner reads. */
export function ConditionText({ trigger }: { trigger: TriggerSpec }) {
  return hasCondition(trigger)
    ? <p data-condition-text="" className="break-words text-[11px] text-foreground">{conditionText(trigger)}</p> : null;
}

/** *app* is undefined while the read is on its way or broke, and null for an app that the owner cannot open. */
export default function StudioCondition({ trigger, app, recordWrite, rules, waiting, onChange }: {
  trigger: TriggerSpec;
  app: PackageDetail | null | undefined;
  recordWrite: RecordWrite;
  rules: RecordConditionRules;
  /** True when a change of the condition can end a card that waits: a live version, and `endsWaitingCards`. */
  waiting: boolean;
  onChange: (when: Condition | null) => void;
}) {
  const id = useId();
  // "Remove the condition" takes itself off the screen. So the focus goes to the list of fields,
  // or to the last list of the event, when the event takes no condition.
  // It counts the presses, because a second press in the same event has the same element.
  const [removed, setRemoved] = useState<{ row: Element | null; presses: number }>({ row: null, presses: 0 });
  useEffect(() => {
    if (!removed.row) return;
    const next = document.getElementById(id) ?? [...removed.row.querySelectorAll<HTMLElement>('[aria-haspopup="listbox"]')].at(-1);
    next?.focus();
  }, [removed, id]);

  const { package_id, object } = filterOf(trigger);
  const view = useMemo(
    () => (app === undefined ? undefined : sourceView({ package_id, object }, app, recordWrite)), [app, package_id, object, recordWrite]);
  const when = conditionOf(trigger);
  const has = hasCondition(trigger);
  const wrong = conditionProblem(trigger, view, rules);
  const shape = shapeProblem(trigger, rules);
  const listed = !shape && view && !view.problem ? conditionFields(view, rules) : [];
  const field = listed.find((f) => f.key === when?.field);
  const twice = (label: string) => listed.filter((f) => f.label === label).length > 1;

  if (!has && listed.length === 0) {
    const other = String(trigger.config.event_type ?? "") !== "studio.record.deleted";
    return shape && package_id && object && other ? <p className={NOTE}>{EVENT_HINT}</p> : null;
  }

  return (
    <div role="group" aria-label="Condition of this event" data-condition="" className="space-y-1.5 border-t border-border pt-1.5">
      {when && !field && <p className="break-words text-[11px] text-foreground">{conditionText(trigger, view?.fields.find((f) => f.key === when.field))}</p>}
      {listed.length > 0 && (
        <div className="flex items-center gap-1.5">
          <span className={WORD}>{field ? "Only when" : has ? "Change to" : "Starts on"}</span>
          <div className="min-w-0 flex-1">
            <SelectButton
              id={id}
              label="Field that the condition tests"
              value={has ? field?.key ?? "?" : ""}
              prompt="Pick another field"
              options={[
                { value: "", label: noConditionLabel(trigger) },
                ...listed.map((f) => ({
                  value: f.key, label: f.label, group: `Only when a field ${verbOf(trigger)} one value`,
                  ...(twice(f.label) ? { hint: f.key } : {}),
                })),
              ]}
              // The same field again keeps its value.
              onChange={(key) => { if (key !== (has ? when?.field : "")) onChange(key === "" ? null : { field: key, value: "" }); }}
              filterAbove={8}
              containFocus
              widthClass="w-full"
            />
          </div>
        </div>
      )}
      {field?.spec && when && (
        <ConditionValue
          key={`${package_id}:${object}:${field.key}:${field.spec.type}`}
          spec={field.spec}
          label={field.label}
          verb={verbOf(trigger)}
          value={when.value}
          misfit={wrong?.value ? wrong.text : null}
          onChange={(value) => onChange({ field: field.key, value })}
        />
      )}
      {wrong && !wrong.value && <p role="status" className="break-words text-[10px] text-destructive">{wrong.text}</p>}
      {wrong && (
        <Button type="button" variant="secondary" size="sm" onClick={(e) => {
          const row = e.currentTarget.closest("[data-testid=event-trigger]");
          setRemoved((r) => ({ row, presses: r.presses + 1 }));
          onChange(null);
        }}>
          Remove the condition
        </Button>
      )}
      {has && !wrong && field && <p className={NOTE}>{meaningNote(trigger)}</p>}
      {has && !wrong && waiting && <p role="note" className={NOTE}>{WAITING_NOTE}</p>}
    </div>
  );
}

/**
 * The value, in the control of its field. A draft that the store does not take
 * goes out as an empty value, so the gateway refuses the save and no old value
 * stays behind the text on the screen.
 */
function ConditionValue({ spec, label, verb, value, misfit, onChange }: {
  spec: FieldSpec;
  label: string;
  verb: string;
  value: unknown;
  misfit: string | null;
  onChange: (value: unknown) => void;
}) {
  const id = useId();
  const [draft, setDraft] = useState(() => (typeof value === "string" || typeof value === "number" ? String(valueToDraft(spec, value)) : ""));
  const read = (text: string) => {
    const got = draftToValue(spec, text);
    return isBlank(got) ? null : checkValue(spec, got);
  };
  const type = (text: string) => {
    setDraft(text);
    const checked = read(text);
    onChange(checked?.ok ? checked.value : "");
  };
  const bad = misfit ? null : read(draft);
  const choice = spec.type === "select" || spec.type === "checkbox";
  const missing = isBlank(value);
  const text = misfit
    ?? (missing && !choice && bad && !bad.ok ? bad.message : missing ? `${choice ? "Pick" : "Enter"} the value. The trigger does not save without it.` : null);
  const textId = `${id}-text`;
  const said = text ? textId : undefined;
  return (
    <>
      <div className="flex items-center gap-1.5">
        <span className={WORD}>{verb}</span>
        <div className="min-w-0 flex-1">
          {choice ? (
            <SelectButton
              label={`Value of ${label}`}
              value={typeof value === "boolean" ? String(value) : typeof value === "string" ? value : ""}
              prompt="Pick a value"
              options={spec.type === "checkbox" ? [{ value: "true", label: "Yes" }, { value: "false", label: "No" }]
                : (spec.options ?? []).map((o) => ({ value: o, label: o }))}
              onChange={(v) => onChange(spec.type === "checkbox" ? v === "true" : v)}
              filterAbove={8}
              containFocus
              widthClass="w-full"
              invalid={!!misfit}
              describedBy={said}
            />
          ) : (
            <Input
              inputSize="sm"
              type={spec.type === "date" ? "date" : "text"}
              inputMode={spec.type === "number" ? "decimal" : undefined}
              className="w-full"
              aria-label={`Value of ${label}`}
              aria-invalid={!!text && draft !== "" || undefined}
              aria-describedby={said}
              value={draft}
              onChange={(e) => type(e.target.value)}
            />
          )}
        </div>
      </div>
      {text && <p id={textId} role="status" className={`break-words text-[10px] ${misfit || draft !== "" ? "text-destructive" : "text-warning"}`}>{text}</p>}
    </>
  );
}
