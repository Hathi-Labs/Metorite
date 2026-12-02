"use client";

/**
 * One field of the form being edited (CRM-FORMS-UI, task 4934): label, kind,
 * Required, placeholder, the options of a dropdown list, and "Saves to". The
 * move buttons are real buttons, so the keyboard reaches them. The repo has
 * no shared sortable list, so there is no drag handle.
 */

import { useId, useState } from "react";

import Button from "@/components/ui/Button";
import { Input, Textarea } from "@/components/ui/Input";
import { SelectButton, type SelectOption } from "@/components/ui/SelectButton";
import Switch from "@/components/ui/Switch";
import { groupedMappable, KIND_LABELS, KINDS, LABEL_MAX, optionsOfText } from "../../lib/forms/editorState";
import type { FieldTarget, FormField, FormFieldKind, FormTarget, FormsLists } from "../../lib/forms/types";

export const NO_MAPPING = "No CRM field (keep on the submission only)";

const keyOf = (t: FieldTarget | null) => (t ? `${t.entity}.${t.field}` : "");

export default function FieldRow({
  field,
  index,
  count,
  target,
  lists,
  issues,
  onPatch,
  onKind,
  onMap,
  onMove,
  onRemove,
}: {
  field: FormField;
  index: number;
  count: number;
  target: FormTarget;
  lists: FormsLists;
  issues: string[];
  onPatch: (patch: Partial<FormField>) => void;
  onKind: (kind: FormFieldKind) => void;
  onMap: (target: FieldTarget | null) => void;
  onMove: (dir: -1 | 1) => void;
  onRemove: () => void;
}) {
  const uid = useId();
  const [optionsText, setOptionsText] = useState((field.options ?? []).join("\n"));
  const groups = groupedMappable(lists, field.kind, target);
  const name = field.label.trim() || `field ${index + 1}`;
  const flat = groups.flatMap((g) => g.fields);
  const mapOptions: SelectOption[] = [
    { value: "", label: NO_MAPPING },
    ...groups.flatMap((g) =>
      g.fields.map((m) => ({
        value: keyOf(m.target),
        label: `${m.label}${m.required_by_crm ? " (CRM needs it)" : ""}`,
        group: g.label,
      })),
    ),
  ];
  return (
    <li className="rounded-lg border border-border bg-background p-3" data-forms-field={field.id}>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1">
          <label htmlFor={`${uid}-label`} className="block text-xs font-medium text-foreground">Label</label>
          <Input
            id={`${uid}-label`}
            value={field.label}
            maxLength={LABEL_MAX}
            placeholder="What the visitor reads"
            aria-invalid={issues.length > 0 && !field.label.trim() ? true : undefined}
            onChange={(e) => onPatch({ label: e.target.value })}
          />
        </div>
        <div className="space-y-1">
          <label htmlFor={`${uid}-kind`} className="block text-xs font-medium text-foreground">Type</label>
          <SelectButton
            id={`${uid}-kind`}
            label="Type"
            value={field.kind}
            options={KINDS.map((k) => ({ value: k, label: KIND_LABELS[k] }))}
            onChange={(v) => onKind(v as FormFieldKind)}
            widthClass="w-full"
          />
        </div>
        <div className="space-y-1 sm:col-span-2">
          <label htmlFor={`${uid}-map`} className="block text-xs font-medium text-foreground">Saves to (CRM field)</label>
          <SelectButton
            id={`${uid}-map`}
            label="Saves to (CRM field)"
            value={keyOf(field.maps_to)}
            options={mapOptions}
            onChange={(v) => {
              const hit = flat.find((m) => keyOf(m.target) === v);
              onMap(hit ? hit.target : null);
            }}
            widthClass="w-full"
          />
        </div>
        {field.kind !== "checkbox" ? (
          <div className="space-y-1">
            <label htmlFor={`${uid}-ph`} className="block text-xs font-medium text-foreground">Placeholder (optional)</label>
            <Input
              id={`${uid}-ph`}
              value={field.placeholder ?? ""}
              maxLength={80}
              onChange={(e) => onPatch({ placeholder: e.target.value })}
            />
          </div>
        ) : null}
        {field.kind === "select" ? (
          <div className="space-y-1 sm:col-span-2">
            <label htmlFor={`${uid}-opts`} className="block text-xs font-medium text-foreground">Options (one on each line)</label>
            <Textarea
              id={`${uid}-opts`}
              rows={3}
              value={optionsText}
              onChange={(e) => {
                setOptionsText(e.target.value);
                onPatch({ options: optionsOfText(e.target.value) });
              }}
            />
          </div>
        ) : null}
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <label className="inline-flex items-center gap-2 text-xs font-medium text-foreground">
          <Switch checked={field.required} onChange={(required) => onPatch({ required })} label={`Required: ${name}`} />
          Required
        </label>
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon-sm" icon="ArrowUp" aria-label={`Move ${name} up`} disabled={index === 0} onClick={() => onMove(-1)} />
          <Button variant="ghost" size="icon-sm" icon="ArrowDown" aria-label={`Move ${name} down`} disabled={index === count - 1} onClick={() => onMove(1)} />
          <Button variant="ghost" size="icon-sm" icon="Trash2" aria-label={`Remove ${name}`} onClick={onRemove} />
        </div>
      </div>
      {issues.map((m) => (
        <p key={m} className="mt-2 text-xs text-destructive" role="alert">
          {m}
        </p>
      ))}
    </li>
  );
}
