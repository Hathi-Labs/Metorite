"use client";

/**
 * One field of the form being edited (CRM-FORMS-UI, task 4934): label, type,
 * Required, placeholder, the options of a dropdown list, and "Saves to". The
 * move buttons are real buttons, so the keyboard reaches them. The repo has
 * no shared sortable list, so there is no drag handle.
 */

import { useId, useState } from "react";

import Button from "@/components/ui/Button";
import { Input, Textarea } from "@/components/ui/Input";
import { SelectButton, type SelectOption } from "@/components/ui/SelectButton";
import Switch from "@/components/ui/Switch";
import { groupedMappable, isSamePick, LABEL_MAX, optionsOfText, TYPE_LABELS, TYPES } from "../../lib/forms/editorState";
import type { FieldMapping, FormField, FormFieldType, FormsLists } from "../../lib/forms/types";

export const NO_MAPPING = "No CRM field (keep on the submission only)";
/** An answer that fills a field of a module and a column of the person (WF-2d). */
export const ALSO_PERSON = "This answer also goes to the person in your contacts.";

export default function FieldRow({
  field,
  index,
  count,
  target,
  lists,
  issues,
  onPatch,
  onType,
  onMap,
  onMove,
  onRemove,
  as: Tag = "li",
}: {
  field: FormField;
  index: number;
  count: number;
  target: string;
  lists: FormsLists;
  issues: string[];
  onPatch: (patch: Partial<FormField>) => void;
  onType: (type: FormFieldType) => void;
  onMap: (mapping: FieldMapping | null) => void;
  onMove: (dir: -1 | 1) => void;
  onRemove: () => void;
  /** The settings of one picked question stand alone, so they are no row of a list (WF-3b). */
  as?: "li" | "div";
}) {
  const uid = useId();
  const [optionsText, setOptionsText] = useState((field.options ?? []).join("\n"));
  const groups = groupedMappable(lists, field.type, target);
  const name = field.label.trim() || `field ${index + 1}`;
  const mapOptions: SelectOption[] = [
    { value: "", label: NO_MAPPING },
    ...groups.flatMap((g) =>
      g.fields.map((m) => ({ value: m.field_key, label: `${m.label}${m.required ? " (CRM needs it)" : ""}`, group: g.label })),
    ),
  ];
  return (
    <Tag className="rounded-lg border border-border bg-background p-3" data-forms-field={field.key}>
      <div className="grid gap-3 @md:grid-cols-2">
        <div className="space-y-1">
          <label htmlFor={`${uid}-label`} className="block text-xs font-medium text-foreground">Label</label>
          <Input
            id={`${uid}-label`}
            data-pick-focus={Tag === "div" ? "label" : undefined}
            value={field.label}
            maxLength={LABEL_MAX}
            placeholder="What the visitor reads"
            aria-invalid={issues.length > 0 && !field.label.trim() ? true : undefined}
            onChange={(e) => onPatch({ label: e.target.value })}
          />
        </div>
        <div className="space-y-1">
          <label htmlFor={`${uid}-type`} className="block text-xs font-medium text-foreground">Type</label>
          <SelectButton
            id={`${uid}-type`}
            label="Type"
            value={field.type}
            options={TYPES.map((t) => ({ value: t, label: TYPE_LABELS[t] }))}
            onChange={(v) => onType(v as FormFieldType)}
            widthClass="w-full"
          />
        </div>
        <div className="space-y-1 @md:col-span-2">
          <label htmlFor={`${uid}-map`} className="block text-xs font-medium text-foreground">Saves to (CRM field)</label>
          <SelectButton
            id={`${uid}-map`}
            label="Saves to (CRM field)"
            value={field.maps_to?.field_key ?? ""}
            options={mapOptions}
            onChange={(v) => {
              // The same pick again changes nothing, so it keeps the second place too.
              if (isSamePick(field.maps_to, v)) return;
              onMap(v ? { target_id: target, field_key: v } : null);
            }}
            widthClass="w-full"
          />
          {field.maps_to?.also ? <p className="text-xs text-muted-foreground">{ALSO_PERSON}</p> : null}
        </div>
        {field.type !== "checkbox" ? (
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
        {field.type === "select" ? (
          <div className="space-y-1 @md:col-span-2">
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
    </Tag>
  );
}
