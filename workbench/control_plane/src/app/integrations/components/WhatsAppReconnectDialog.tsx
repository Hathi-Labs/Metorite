"use client";

/**
 * "Connect <name> again": the new Meta token of a company WhatsApp number
 * (WS-20 WA-C4b, `whatsapp_message_manager.md` §12.4.2).
 *
 * `ConnectionsView` mounts it only while it is open. The token lives in the
 * reducer of this component (`tokenStep`). A save and a close each empty it,
 * and the unmount drops it. It never goes to a URL, a storage or a log.
 */

import { useReducer, type FormEvent } from "react";

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";

import { EMPTY_TOKEN, companyNumberCopy, tokenStep } from "../lib/connections";
import { Field } from "./AddMcpModal";

export default function WhatsAppReconnectDialog({
  name,
  onSave,
  onClose,
}: {
  /** The name of the number, as its row shows it. */
  name: string;
  /** Save the token. It resolves to null, or to the words of a refusal. */
  onSave: (token: string) => Promise<string | null>;
  onClose: () => void;
}) {
  const [field, step] = useReducer(tokenStep, EMPTY_TOKEN);
  const copy = companyNumberCopy(name);

  function close() {
    if (field.busy) return;
    step({ type: "closed" });
    onClose();
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const token = field.token.trim();
    if (!token || field.busy) return;
    step({ type: "sent" });
    const refusal = await onSave(token);
    if (refusal !== null) {
      step({ type: "refused", error: refusal });
      return;
    }
    step({ type: "saved" });
    onClose();
  }

  return (
    <Modal
      open
      onClose={close}
      title={copy.title}
      icon="RefreshCw"
      size="sm"
      // Above the side panel of the row, as `ConfirmDialog` is.
      layer="alert"
      closeLabel={copy.cancel}
    >
      <form onSubmit={submit}>
        <div className="flex flex-col gap-3 px-3 py-3">
          <p className="break-words text-xs text-foreground">{copy.body}</p>
          <Field label={copy.field}>
            <Input
              type="password"
              value={field.token}
              onChange={(e) => step({ type: "typed", token: e.target.value })}
              autoComplete="off"
              spellCheck={false}
              disabled={field.busy}
            />
          </Field>
          {field.error ? (
            <p role="alert" className="break-words text-xs text-destructive">
              {field.error}
            </p>
          ) : null}
        </div>
        <div className="flex items-center justify-end gap-2 border-t border-border px-3 py-2">
          {/* `type` on purpose. Enter clicks the first submit button of a form, and a
              button with no type is one. Without it, Enter closed the dialog. */}
          <Button type="button" variant="secondary" size="sm" onClick={close} disabled={field.busy}>
            {copy.cancel}
          </Button>
          <Button
            type="submit"
            variant="primary"
            size="sm"
            icon="RefreshCw"
            loading={field.busy}
            disabled={!field.token.trim()}
          >
            {copy.confirm}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
