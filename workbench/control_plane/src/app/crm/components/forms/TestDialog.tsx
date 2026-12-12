"use client";

/**
 * "Send a test" (CRM-M10-UX-4, UI half, tasks 5014 and 5012).
 *
 * A dialog with the questions of the saved form. It posts to
 * `POST /crm/forms/{id}/test`, and says in plain words what a real answer would
 * do. The route keeps nothing, so this keeps nothing. A CRM admin only: the
 * route answers 403 `not_crm_admin`, and the dialog shows that plain line.
 */

import { useId, useState } from "react";

import Button from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import { Input, Textarea } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import SelectButton from "@/components/ui/SelectButton";
import { shownForm } from "../../lib/forms/drafts";
import { getFormsApi } from "../../lib/forms/formsApi";
import { FORM_ERROR_WORDS, formsErrorMessage } from "../../lib/forms/formsErrors";
import { CrmError } from "../../lib/api";
import { choicesOf, hiddenKeys, RATING_HINT, SCALE } from "../../lib/forms/kit";
import { testWords } from "../../lib/forms/resultsModel";
import type { Form, FormField, FormTestResult, FormsLists } from "../../lib/forms/types";

export const TEST_NOTE = "The test uses the saved form. It makes no record, no task and no mail. Nothing is kept.";
export const TEST_DRAFT_NOTE = "The test uses your changes that are not published. It makes no record, no task and no mail. Nothing is kept.";
export const TEST_BUSY = "A test of a form of your company runs now. Try again in a moment.";

type Value = string | boolean | string[];
type Values = Record<string, Value>;

/** The words of one refusal of the test route. */
export function testErrorWords(e: unknown): { line: string; fields: Record<string, string> } {
  if (e instanceof CrmError) {
    const fields = e.code === "invalid" && e.detail?.fields && typeof e.detail.fields === "object" ? (e.detail.fields as Record<string, string>) : {};
    if (e.code === "invalid") return { line: "Some answers are not valid. Check the marked questions.", fields };
    if (e.code === "test_busy" || e.status === 429) return { line: TEST_BUSY, fields: {} };
    if (e.code === "not_crm_admin") return { line: FORM_ERROR_WORDS.not_crm_admin, fields: {} };
    if (e.status === 503) return { line: "The test did not run. Nothing was kept. Try again.", fields: {} };
  }
  return { line: formsErrorMessage(e, "The test did not run. Nothing was kept. Try again."), fields: {} };
}

function Question({ field, id, value, error, onChange }: { field: FormField; id: string; value: Value; error?: string; onChange: (v: Value) => void }) {
  const label = (
    <label htmlFor={id} className="block text-xs font-medium text-foreground">
      {field.label}
      {field.required ? <span className="text-destructive"> *</span> : null}
    </label>
  );
  const invalid = error ? true : undefined;
  if (field.type === "checkbox") {
    return (
      <div className="space-y-1">
        <div className="flex items-center gap-2">
          <Checkbox id={id} checked={value === true} onChange={(e) => onChange(e.target.checked)} />
          {label}
        </div>
        {error ? <p className="text-xs text-destructive">{error}</p> : null}
      </div>
    );
  }
  if (field.type === "multiselect") {
    const picked = Array.isArray(value) ? value : [];
    return (
      <fieldset className="space-y-1" aria-invalid={invalid}>
        <legend className="text-xs font-medium text-foreground">
          {field.label}
          {field.required ? <span className="text-destructive"> *</span> : null}
        </legend>
        {choicesOf(field).map((o) => (
          <label key={o} className="flex items-center gap-2 text-sm text-foreground">
            <Checkbox checked={picked.includes(o)} onChange={(e) => onChange(e.target.checked ? [...picked, o] : picked.filter((x) => x !== o))} />
            {o}
          </label>
        ))}
        {error ? <p className="text-xs text-destructive">{error}</p> : null}
      </fieldset>
    );
  }
  const options = field.type === "rating" ? [...SCALE] : field.type === "select" ? (field.options ?? []) : null;
  return (
    <div className="space-y-1">
      {label}
      {field.type === "textarea" ? (
        <Textarea id={id} rows={3} value={String(value)} aria-invalid={invalid} onChange={(e) => onChange(e.target.value)} />
      ) : options ? (
        <SelectButton id={id} label={field.label} value={String(value)} options={options.map((o) => ({ value: o, label: o }))} onChange={onChange} prompt={field.type === "rating" ? RATING_HINT : "Choose one"} widthClass="w-full" />
      ) : (
        <Input id={id} type={field.type === "phone" ? "tel" : field.type} value={String(value)} aria-invalid={invalid} onChange={(e) => onChange(e.target.value)} />
      )}
      {error ? <p className="text-xs text-destructive">{error}</p> : null}
    </div>
  );
}

/** The answer body: only the questions that show and have a value (WF-3d). A ticked box is `true`, and an empty one is left out. */
export function bodyOf(fields: readonly FormField[], values: Values, marketing: boolean) {
  const out: Record<string, unknown> = {};
  const hidden = hiddenKeys(fields, values);
  for (const f of fields) {
    if (hidden.has(f.key)) continue;
    const v = values[f.key];
    if (v === true || (Array.isArray(v) && v.length > 0)) out[f.key] = v;
    else if (typeof v === "string" && v.trim() !== "") out[f.key] = v;
  }
  return { fields: out, ...(marketing ? { marketing: true as const } : {}) };
}

export default function TestDialog({ open, onClose, form: saved, lists, drafts = false }: { open: boolean; onClose: () => void; form: Form; lists?: FormsLists; drafts?: boolean }) {
  const uid = useId();
  // WF-3c: the test of a live form with changes is the test of those changes.
  const form = shownForm(saved, drafts);
  const [values, setValues] = useState<Values>({});
  const [marketing, setMarketing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ line: string; fields: Record<string, string> } | null>(null);
  const [result, setResult] = useState<FormTestResult | null>(null);

  async function send() {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await getFormsApi().test(form.id, { ...bodyOf(form.fields, values, marketing), ...(form !== saved ? { draft: true as const } : {}) }));
    } catch (e) {
      setError(testErrorWords(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Send a test" description={form !== saved ? TEST_DRAFT_NOTE : TEST_NOTE} icon="FlaskConical" size="lg">
      <div className="space-y-4 p-4" data-forms-test="">
        <div className="space-y-3">
          {form.fields.filter((f) => !hiddenKeys(form.fields, values).has(f.key)).map((f) => (
            <Question key={f.key} field={f} id={`${uid}-${f.key}`} value={values[f.key] ?? (f.type === "checkbox" ? false : "")} error={error?.fields[f.key]} onChange={(v) => setValues((s) => ({ ...s, [f.key]: v }))} />
          ))}
          {form.show_marketing_box ? (
            <div className="flex items-center gap-2">
              <Checkbox id={`${uid}-marketing`} checked={marketing} onChange={(e) => setMarketing(e.target.checked)} />
              <label htmlFor={`${uid}-marketing`} className="text-xs text-foreground">Tick the news and offers box, as a visitor would</label>
            </div>
          ) : null}
        </div>
        {error ? <p className="text-sm text-destructive" role="alert">{error.line}</p> : null}
        {result ? (
          <div className="space-y-1 rounded-lg border border-border bg-muted/40 p-3 text-sm text-foreground" role="status" data-forms-test-result="">
            {testWords(result, form, lists).map((line) => (
              <p key={line}>{line}</p>
            ))}
          </div>
        ) : null}
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="ghost" size="md" onClick={onClose}>
            Close
          </Button>
          <Button variant="primary" size="md" icon="Send" loading={busy} onClick={() => void send()}>
            Send test
          </Button>
        </div>
      </div>
    </Modal>
  );
}
