"use client";

/**
 * "New module" from a web form (CRM-M10 WF-2d, task 5897).
 *
 * The person picks "New module" in "Where do submissions go?". This dialog
 * proposes a name, the first stages and one field for each question. One
 * button makes the module, and the form then sends its answers there.
 *
 * It lives beside the editor and not inside it, because a new form gets its
 * address in the same click, and the editor then mounts again. The rules are
 * in `lib/forms/moduleFromForm.ts`, and the form of the dialog is the one of
 * the CRM rail (`NewModuleForm`).
 */

import Modal from "@/components/ui/Modal";
import { MODULE_STAYS, type moduleBody } from "../../lib/ownModules";
import { EDITS_NOTE, fieldNotes, formInUse, FROM_FORM_HINT, moduleDraftOf, moduleMoveWords, type NewModuleAsk } from "../../lib/forms/moduleFromForm";
import type { FormsLists } from "../../lib/forms/types";
import { NewModuleForm, type CreateRefusal } from "../NewModuleDialog";

export const MOVE_NOTE = "The link and the code on your website stay the same.";

export default function FormModuleDialog({
  ask,
  lists,
  saving,
  onClose,
  onMake,
}: {
  /** Null: the dialog is closed. */
  ask: NewModuleAsk | null;
  lists: FormsLists;
  saving: boolean;
  onClose: () => void;
  /** Null when the module is made, else the refusal. */
  onMake: (body: ReturnType<typeof moduleBody>) => Promise<CreateRefusal | null>;
}) {
  return (
    <Modal
      open={ask !== null}
      onClose={saving ? () => undefined : onClose}
      title="New module"
      description="A list for the answers of this form. Each answer becomes a record."
      size="lg"
      className="max-h-[85vh]"
    >
      {ask && <FormModuleForm ask={ask} lists={lists} saving={saving} onClose={onClose} onMake={onMake} />}
    </Modal>
  );
}

/** The form of the dialog. Exported for a test. */
export function FormModuleForm({
  ask,
  lists,
  saving,
  onClose,
  onMake,
}: {
  ask: NewModuleAsk;
  lists: FormsLists;
  saving: boolean;
  onClose: () => void;
  onMake: (body: ReturnType<typeof moduleBody>) => Promise<CreateRefusal | null>;
}) {
  const { form, model, dirty } = ask;
  return (
    <NewModuleForm
      saving={saving}
      onCancel={onClose}
      onCreate={onMake}
      fromForm={{
        draft: moduleDraftOf(model),
        hint: [FROM_FORM_HINT, ...fieldNotes(model)].join(" "),
        // A form in use: the words that the editor asks before each other move (WF-2a).
        notice: (name) => [
          ...(formInUse(form) ? [moduleMoveWords(model, lists, name, form?.submissions_total ?? 0), MOVE_NOTE] : []),
          ...(form && dirty ? [EDITS_NOTE] : []),
        ],
        stays: MODULE_STAYS,
      }}
    />
  );
}
