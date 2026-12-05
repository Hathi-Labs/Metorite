"use client";

/**
 * The preview of a form (CRM-M10, tasks 4934 and 4942).
 *
 * It is a local drawing of `previewModel(form)`, for a new form and a saved one,
 * and a line says that it is local. The server preview comes with slice S3.
 * "Preview the thank-you" shows the message, or the web page as text. It never
 * follows the address.
 */

import { useId, useState } from "react";

import Button from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import { Input, Textarea } from "@/components/ui/Input";
import { SelectButton } from "@/components/ui/SelectButton";
import { previewModel, type PreviewField } from "../../lib/forms/previewModel";
import type { ConsentWording, FormIn } from "../../lib/forms/types";

type PreviewSource = Pick<FormIn, "name" | "fields" | "show_marketing_box" | "thank_you">;

export const LOCAL_PREVIEW_NOTE = "Local preview. The page that visitors see may look different.";

/** A dropdown list. The preview keeps the pick in memory and sends nothing. */
function PreviewChoice({ id, label, placeholder, options }: { id: string; label: string; placeholder: string; options: string[] }) {
  const [value, setValue] = useState("");
  return (
    <SelectButton
      id={id}
      label={label}
      value={value}
      prompt={placeholder}
      options={options.map((o) => ({ value: o, label: o }))}
      onChange={setValue}
      widthClass="w-full"
    />
  );
}

function PreviewInput({ field, uid }: { field: PreviewField; uid: string }) {
  const id = `${uid}-${field.key}`;
  const common = { id, required: false, "aria-required": field.required ? true : undefined } as const;
  if (field.input === "checkbox") {
    return (
      <label htmlFor={id} className="flex items-start gap-2 text-sm text-foreground">
        <Checkbox id={id} className="mt-0.5" aria-required={field.required ? true : undefined} />
        <span>
          {field.label}
          {field.required ? <span className="text-destructive" aria-hidden> *</span> : null}
        </span>
      </label>
    );
  }
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-xs font-medium text-foreground">
        {field.label}
        {field.required ? <span className="text-destructive" aria-hidden> *</span> : null}
        {field.required ? <span className="sr-only"> (required)</span> : null}
      </label>
      {field.input === "textarea" ? (
        <Textarea {...common} rows={3} placeholder={field.placeholder} />
      ) : field.input === "select" ? (
        <PreviewChoice id={id} label={field.label} placeholder={field.placeholder || "Choose one"} options={field.options} />
      ) : (
        <Input {...common} type={field.input} placeholder={field.placeholder} />
      )}
    </div>
  );
}

export default function FormPreview({ form, wording }: { form: PreviewSource; wording?: ConsentWording | null }) {
  const uid = useId();
  const [thanks, setThanks] = useState(false);
  const model = previewModel(form, wording);
  return (
    <section aria-label="Form preview" className="rounded-xl border border-border bg-card" data-forms-preview="">
      <header className="flex items-center justify-between gap-2 border-b border-border px-4 py-2.5">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Preview</h3>
        <Button variant="ghost" size="sm" onClick={() => setThanks((v) => !v)} aria-pressed={thanks}>
          {thanks ? "Back to the form" : "Preview the thank-you"}
        </Button>
      </header>
      {thanks ? (
        <div className="space-y-2 px-4 py-6" role="status" data-forms-thanks="">
          {model.thanks.kind === "message" ? (
            <p className="text-sm text-foreground">{model.thanks.text || "Write a message to see it here."}</p>
          ) : (
            <>
              <p className="text-sm text-foreground">The visitor goes to this web page:</p>
              <p className="break-all rounded-lg bg-secondary px-3 py-2 font-mono text-xs text-foreground">
                {model.thanks.url || "Add a web page address."}
              </p>
              <p className="text-xs text-muted-foreground">The preview does not open it.</p>
            </>
          )}
        </div>
      ) : (
        // Inert: a form that never submits. Enter in an input does nothing.
        <form className="space-y-3 px-4 py-4" onSubmit={(e) => e.preventDefault()} noValidate>
          <p className="rounded-lg bg-secondary px-3 py-2 text-xs text-muted-foreground" data-forms-local-preview="">{LOCAL_PREVIEW_NOTE}</p>
          <h4 className="text-base font-semibold text-foreground">{model.title}</h4>
          {model.fields.map((f) => (
            <PreviewInput key={f.key} field={f} uid={uid} />
          ))}
          {model.fields.length === 0 ? <p className="text-xs text-muted-foreground">Add a field to see it here.</p> : null}
          {model.marketing ? (
            <label htmlFor={`${uid}-marketing`} className="flex items-start gap-2 text-xs text-muted-foreground">
              <Checkbox id={`${uid}-marketing`} className="mt-0.5" />
              <span>{model.marketing.label}</span>
            </label>
          ) : null}
          <p className="text-[11px] text-muted-foreground">{model.notice}</p>
          <Button type="button" variant="primary" size="md" aria-disabled onClick={(e) => e.preventDefault()}>
            {model.submit}
          </Button>
        </form>
      )}
    </section>
  );
}
