"use client";

/**
 * "New" record of a module that the company made (CRX-1b, task 2734).
 *
 * One short dialog: the name, the stage, the owner and each field of the
 * module, each drawn by the shared `FieldInput`. The field definitions come
 * with the list, so the dialog reads them and nothing else. The rules live in
 * `lib/ownModules.ts`. A refusal of the server shows beside the field that it
 * names, and the dialog stays open with what was typed.
 */

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import SelectButton from "@/components/ui/SelectButton";
import { useId, useState } from "react";

import type { FieldDef } from "../lib/fields";
import { ownerDef } from "../lib/modules";
import {
  emptyRecordDraft,
  recordBody,
  recordDefs,
  recordProblem,
  type RecordDraft,
} from "../lib/ownModules";
import type { CrmOwner } from "../lib/filterBar";
import FieldInput from "./FieldInput";

export type RecordRefusal = { message: string; field?: string | null };

export default function NewModuleRecordDialog({
  open,
  noun,
  defs,
  owners,
  me = null,
  loadFailed = false,
  onRetry,
  saving,
  onClose,
  onCreate,
}: {
  open: boolean;
  /** The singular name of the module, for the title. */
  noun: string;
  /** The field definitions of the module, or null while they load. */
  defs: FieldDef[] | null;
  owners: CrmOwner[] | null;
  /** The signed-in member. A new record starts with this owner, as a new deal does. */
  me?: string | null;
  /** The read of the fields failed. The dialog says so and offers a retry, in place of "Loading…". */
  loadFailed?: boolean;
  onRetry?: () => void;
  saving: boolean;
  onClose: () => void;
  /** Null when the record is made, else the refusal. */
  onCreate: (body: Record<string, unknown>) => Promise<RecordRefusal | null>;
}) {
  return (
    <Modal
      open={open}
      onClose={saving ? () => undefined : onClose}
      title={`New ${noun.toLowerCase()}`}
      size="md"
      className="max-h-[85vh]"
    >
      {open &&
        (defs ? (
          <NewRecordForm defs={defs} owners={owners} me={me} saving={saving} onCancel={onClose} onCreate={onCreate} />
        ) : loadFailed ? (
          <div className="flex flex-col items-center gap-3 p-8 text-center">
            <p role="alert" className="text-xs text-destructive">
              The fields of this list did not load. Check your connection, then try again.
            </p>
            <Button variant="secondary" size="sm" icon="RefreshCw" onClick={onRetry}>
              Try again
            </Button>
          </div>
        ) : (
          <p className="p-8 text-center text-xs text-muted-foreground">Loading…</p>
        ))}
    </Modal>
  );
}

function NewRecordForm({
  defs,
  owners,
  me,
  saving,
  onCancel,
  onCreate,
}: {
  defs: FieldDef[];
  owners: CrmOwner[] | null;
  me: string | null;
  saving: boolean;
  onCancel: () => void;
  onCreate: (body: Record<string, unknown>) => Promise<RecordRefusal | null>;
}) {
  const id = useId();
  const [draft, setDraft] = useState<RecordDraft>(() => emptyRecordDraft(defs, me));
  const [tried, setTried] = useState(false);
  const [refused, setRefused] = useState<{ where: string; message: string } | null>(null);
  const checked = recordProblem(defs, draft);
  const problem = refused ?? (tried ? checked : null);
  const at = (where: string): string | null => (problem && problem.where === where ? problem.message : null);
  const change = (next: RecordDraft) => {
    setDraft(next);
    setRefused(null);
  };
  const owner = ownerDef(owners, draft.owner);

  async function submit() {
    setTried(true);
    setRefused(null);
    if (checked || saving) return;
    const refusal = await onCreate(recordBody(defs, draft));
    if (refusal) {
      const known = refusal.field && defs.some((d) => d.key === refusal.field);
      setRefused({ where: refusal.field === "name" ? "name" : known ? String(refusal.field) : "form", message: refusal.message });
    }
  }

  return (
    <form
      noValidate
      className="flex min-h-0 flex-1 flex-col"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-4">
        <div className="space-y-1">
          <label htmlFor={`${id}-name`} className="block text-xs font-medium text-foreground">
            Name
          </label>
          <Input
            id={`${id}-name`}
            inputSize="sm"
            autoFocus
            value={draft.name}
            aria-invalid={at("name") ? true : undefined}
            onChange={(e) => change({ ...draft, name: e.target.value })}
          />
          {at("name") && <p role="alert" className="text-[11px] text-destructive">{at("name")}</p>}
        </div>

        {recordDefs(defs).map((def) => (
          <div key={def.key} className="space-y-1">
            <label htmlFor={`${id}-${def.key}`} className="block text-xs font-medium text-foreground">
              {def.label}
            </label>
            <FieldInput
              id={`${id}-${def.key}`}
              def={def}
              value={draft.values[def.key] ?? null}
              error={at(def.key)}
              onChange={(next) => change({ ...draft, values: { ...draft.values, [def.key]: next } })}
            />
          </div>
        ))}

        {(owner.options?.length ?? 0) > 0 && (
          <div className="space-y-1">
            <span className="block text-xs font-medium text-foreground">Owner</span>
            <SelectButton
              label="Owner"
              value={draft.owner ?? ""}
              options={[
                { value: "", label: "No owner" },
                ...((owner.options ?? []) as Array<{ value: string; label: string }>),
              ]}
              defaultValue=""
              disabled={saving}
              onChange={(value) => change({ ...draft, owner: value || null })}
              widthClass="w-full"
            />
          </div>
        )}
      </div>
      {at("form") && <p role="alert" className="px-4 pb-2 text-xs text-destructive">{at("form")}</p>}
      <div className="flex items-center justify-end gap-2 border-t border-border px-4 py-3">
        <Button type="button" variant="secondary" size="sm" disabled={saving} onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" size="sm" loading={saving}>
          {saving ? "Adding…" : "Add record"}
        </Button>
      </div>
    </form>
  );
}
