"use client";

/**
 * "New module" (CRX-1b, task 2734, `crm_conversational.md` CRM-M10).
 *
 * A CRM admin of a Native CRM makes a list of the company's own: a name, the
 * stages as chips, and the fields as rows (a name and a type in plain words).
 * Before Create, the dialog says what stays for good, with the one sentence
 * of `NO_TAKING_AWAY`. The rules and the words live in `lib/ownModules.ts`.
 * A refusal of the server shows beside the part that it names.
 *
 * WF-2d (task 5897): a web form makes a module with the same form. Then each
 * field is one question, so its type is fixed and no row is added
 * (`fromForm`, `forms/FormModuleDialog.tsx`).
 */

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import SelectButton, { type SelectOption } from "@/components/ui/SelectButton";
import { useId, useState } from "react";

import {
  FIELDS_MAX,
  FIELD_TYPE_CHOICES,
  NAME_MAX,
  NO_TAKING_AWAY,
  STAGES_MAX,
  STAGE_MAX,
  FIELD_TYPE_WORDS,
  addStage,
  blankField,
  emptyModuleDraft,
  moduleBody,
  moduleProblem,
  refusalPlace,
  removeStage,
  takeStages,
  type DraftProblem,
  type ModuleDraft,
} from "../lib/ownModules";

const TYPE_OPTIONS: SelectOption[] = FIELD_TYPE_CHOICES.map((c) => ({ value: c.type, label: c.label }));

/** The refusal that `onCreate` gives back: the words, and the part they name. */
export type CreateRefusal = { message: string; field?: string | null };

export default function NewModuleDialog({
  open,
  saving,
  onClose,
  onCreate,
}: {
  open: boolean;
  saving: boolean;
  onClose: () => void;
  /** Null when the module is made, else the refusal. */
  onCreate: (body: ReturnType<typeof moduleBody>) => Promise<CreateRefusal | null>;
}) {
  return (
    <Modal
      open={open}
      // While the create runs, Escape and the scrim keep the dialog open, so a refusal has a place to show.
      onClose={saving ? () => undefined : onClose}
      title="New module"
      description="A list of your own, with stages. Each record moves from stage to stage."
      size="lg"
      className="max-h-[85vh]"
    >
      {open && <NewModuleForm saving={saving} onCancel={onClose} onCreate={onCreate} />}
    </Modal>
  );
}

/** The dialog of a module that a web form makes (WF-2d). */
export type FromForm = {
  /** One field for each question. */
  draft: ModuleDraft;
  /** The lines under "Fields". */
  hint: string;
  /** What else the button does, above it. It gets the name that is typed. */
  notice: (name: string) => string[];
  /** The sentence of what stays for good. */
  stays: string;
};

/** The form of the dialog. Exported for a test. */
export function NewModuleForm({
  saving,
  onCancel,
  onCreate,
  fromForm,
}: {
  saving: boolean;
  onCancel: () => void;
  onCreate: (body: ReturnType<typeof moduleBody>) => Promise<CreateRefusal | null>;
  fromForm?: FromForm;
}) {
  const id = useId();
  const [draft, setDraft] = useState<ModuleDraft>(() => fromForm?.draft ?? emptyModuleDraft());
  const [tried, setTried] = useState(false);
  const [refused, setRefused] = useState<DraftProblem | null>(null);
  const checked = moduleProblem(draft);
  const problem: DraftProblem | null = refused ?? (tried ? checked : null);
  const change = (next: ModuleDraft) => {
    setDraft(next);
    setRefused(null);
  };
  const at = (where: string): string | null => (problem && problem.where === where ? problem.message : null);

  async function submit() {
    setTried(true);
    setRefused(null);
    if (checked || saving) return;
    const refusal = await onCreate(moduleBody(draft));
    if (refusal) setRefused({ where: refusalPlace(draft, refusal.field), message: refusal.message });
  }

  const notice = fromForm?.notice(draft.name.trim()) ?? [];
  const stageFull = draft.stages.length >= STAGES_MAX;
  const setField = (key: string, next: Partial<ModuleDraft["fields"][number]>) =>
    change({ ...draft, fields: draft.fields.map((f) => (f.key === key ? { ...f, ...next } : f)) });

  return (
    <form
      noValidate
      className="flex min-h-0 flex-1 flex-col"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4">
        <div className="space-y-1">
          <label htmlFor={`${id}-name`} className="block text-xs font-medium text-foreground">
            Name
          </label>
          <Input
            id={`${id}-name`}
            inputSize="sm"
            autoFocus
            maxLength={NAME_MAX}
            placeholder="Event sign-ups"
            value={draft.name}
            aria-invalid={at("name") ? true : undefined}
            onChange={(e) => change({ ...draft, name: e.target.value })}
          />
          {at("name") && <p role="alert" className="text-[11px] text-destructive">{at("name")}</p>}
        </div>

        <div className="space-y-2">
          <label htmlFor={`${id}-stage`} className="block text-xs font-medium text-foreground">
            Stages
          </label>
          <ul className="flex flex-wrap gap-1.5" aria-label="Stages, in order">
            {draft.stages.map((stage, index) => (
              <li key={stage}>
                <Badge tone="neutral" size="sm" className="gap-0.5 pr-0.5">
                  <span className="max-w-40 truncate" title={stage}>{stage}</span>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-xs"
                    icon="X"
                    aria-label={`Remove the stage ${stage}`}
                    disabled={saving}
                    onClick={() => change(removeStage(draft, index))}
                  />
                </Badge>
              </li>
            ))}
          </ul>
          <Input
            id={`${id}-stage`}
            inputSize="sm"
            maxLength={STAGE_MAX}
            placeholder={stageFull ? `At most ${STAGES_MAX} stages` : "Add a stage, then press Enter"}
            value={draft.stageText}
            disabled={saving || stageFull}
            aria-invalid={at("stages") ? true : undefined}
            onChange={(e) => change(takeStages(draft, e.target.value))}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                // Enter makes a chip here. It does not send the form.
                e.preventDefault();
                change(addStage(draft, draft.stageText));
              }
            }}
          />
          {at("stages") && <p role="alert" className="text-[11px] text-destructive">{at("stages")}</p>}
        </div>

        <div className="space-y-2">
          <span className="block text-xs font-medium text-foreground">Fields</span>
          <p className="text-[11px] text-muted-foreground">
            {fromForm?.hint ??
              "Every record has a name, a stage, an owner and a contact. Add the other things that you want to keep."}
          </p>
          <ol className="space-y-2" aria-label="Fields">
            {draft.fields.map((field, index) => (
              <li key={field.key} className="space-y-1">
                <div className="flex flex-wrap items-center gap-2 sm:flex-nowrap">
                  <Input
                    inputSize="sm"
                    aria-label={`Field ${index + 1} name`}
                    placeholder="Company size"
                    value={field.label}
                    disabled={saving}
                    aria-invalid={at(field.key) ? true : undefined}
                    onChange={(e) => setField(field.key, { label: e.target.value })}
                    className="min-w-0 flex-1"
                  />
                  {fromForm ? (
                    // The type follows the question, so there is nothing to choose.
                    <span className="w-20 shrink-0 text-xs text-muted-foreground">{FIELD_TYPE_WORDS[field.type] ?? field.type}</span>
                  ) : (
                    <SelectButton
                      label={`Field ${index + 1} type`}
                      value={field.type}
                      options={TYPE_OPTIONS}
                      defaultValue="text"
                      disabled={saving}
                      onChange={(type) => setField(field.key, { type })}
                      widthClass="w-32 shrink-0"
                    />
                  )}
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-xs"
                    icon="X"
                    aria-label={fromForm ? `Take out ${field.label.trim() || `field ${index + 1}`}` : `Remove field ${index + 1}`}
                    disabled={saving}
                    onClick={() => change({ ...draft, fields: draft.fields.filter((f) => f.key !== field.key) })}
                  />
                </div>
                {field.note && <p className="text-[11px] text-muted-foreground">{field.note}</p>}
                {at(field.key) && <p role="alert" className="text-[11px] text-destructive">{at(field.key)}</p>}
              </li>
            ))}
          </ol>
          {at("fields") && <p role="alert" className="text-[11px] text-destructive">{at("fields")}</p>}
          {!fromForm && (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              icon="Plus"
              disabled={saving || draft.fields.length >= FIELDS_MAX}
              onClick={() => change({ ...draft, fields: [...draft.fields, blankField()] })}
            >
              Add field
            </Button>
          )}
        </div>
      </div>

      {notice.length > 0 && (
        <p className="border-t border-border px-4 py-2 text-xs text-foreground">{notice.join(" ")}</p>
      )}

      {at("form") && (
        <p role="alert" className="px-4 pb-2 text-xs text-destructive">{at("form")}</p>
      )}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-border px-4 py-3">
        <p className="min-w-0 flex-1 basis-48 text-xs text-muted-foreground">{fromForm?.stays ?? NO_TAKING_AWAY}</p>
        {/* One group, so the two buttons stay together on a phone. */}
        <div className="ml-auto flex gap-2">
          <Button type="button" variant="secondary" size="sm" disabled={saving} onClick={onCancel}>
            Cancel
          </Button>
          <Button type="submit" size="sm" loading={saving}>
            {fromForm ? (saving ? "Making…" : "Make module") : saving ? "Creating…" : "Create module"}
          </Button>
        </div>
      </div>
    </form>
  );
}
