"use client";

/**
 * The thank-you mail card of the form editor (CRM-FORMS S13d, task 5351).
 *
 * Reading this as: a settings Card of the Edit tab, after "After the visitor
 * sends it". It matches its neighbours: the shared `Card`, a label over an
 * `Input` or `Textarea`, and a `Switch` row as in "Consent and limits".
 *
 * Interaction: a member turns the switch on, picks a mailbox of their own,
 * writes the subject and the message, and saves. Then the owner of the mailbox
 * presses "Approve this mail" and confirms. The card reads "Approved by ...".
 * Any later change of the text clears the approval, and the card says so.
 *
 * `ThankYouMailCard` draws and holds no state of its own, so a test renders it
 * with each state. `ThankYouMailSection` reads the member's mailboxes (the read
 * of the Email app, `listEmailAccounts`) and runs the approval.
 */

import { useId, useState } from "react";

import { listEmailAccounts } from "@/app/email/lib/api";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input, Textarea } from "@/components/ui/Input";
import { SelectButton } from "@/components/ui/SelectButton";
import Switch from "@/components/ui/Switch";
import { useCachedResource } from "@/lib/useCachedResource";
import { shortDate } from "../../lib/format";
import {
  APPROVAL_WORDS,
  APPROVE_LABEL,
  approvedLine,
  BODY_MAX,
  FOOTER_NOTE,
  isMailOff,
  MAIL_NOTE,
  MAIL_TITLE,
  MAILBOX_FAILED,
  MAILBOX_LOADING,
  mailErrorMessage,
  mailView,
  MERGE_NOTE,
  NO_EMAIL_NOTE,
  NO_MAILBOX_NOTE,
  OFF_NOTE,
  OTHER_MAILBOX_NOTE,
  previewMail,
  setEnabled,
  SUBJECT_MAX,
  type Mailbox,
  type MailboxRead,
} from "../../lib/forms/mailModel";
import type { Form, FormField, MailIn } from "../../lib/forms/types";
import { Card } from "../SettingsCards";

const toneOf = (state: "approved" | "changed" | "not_approved") =>
  state === "approved" ? "text-foreground" : "text-muted-foreground";

/** What the confirm says: who gets the mail, from where, and how often. */
export const approveBody = (mailbox: string): string =>
  `Each person who fills in this form gets this mail, from ${mailbox}, once a day at most.`;

export type ThankYouMailCardProps = {
  mail: MailIn | null;
  saved: Form | null;
  mailboxes: MailboxRead;
  fields: readonly Pick<FormField, "type">[];
  formName: string;
  /** True while the form has unsaved edits of any kind. */
  dirty: boolean;
  /** The mail waits for Update (WF-3c). */
  waits?: boolean;
  /** The server answered 409 `mail_off`. */
  unavailable: boolean;
  issues?: string[];
  approving?: boolean;
  /** The refusal of the last approval, in plain words. */
  approveError?: string | null;
  onChange: (mail: MailIn | null) => void;
  onApprove: () => void;
};

export default function ThankYouMailCard({
  mail,
  saved,
  mailboxes,
  fields,
  formName,
  dirty,
  waits,
  unavailable,
  issues = [],
  approving = false,
  approveError = null,
  onChange,
  onApprove,
}: ThankYouMailCardProps) {
  const uid = useId();
  const [asking, setAsking] = useState(false);
  const view = mailView({ mail, saved, mailboxes, fields, dirty, waits, unavailable });
  const list: readonly Mailbox[] = Array.isArray(mailboxes) ? (mailboxes as readonly Mailbox[]) : [];
  const labelOf = (id: string | null) => list.find((m) => m.id === id)?.label ?? "your mailbox";

  if (view.kind === "unavailable") {
    return (
      <Card title={MAIL_TITLE}>
        <p className="p-4 text-sm text-muted-foreground" data-forms-mail="unavailable">{OFF_NOTE}</p>
      </Card>
    );
  }

  const on = view.kind === "on";
  const noMailbox = Array.isArray(mailboxes) && list.length === 0;
  const patch = (p: Partial<MailIn>) => mail && onChange({ ...mail, ...p });
  const preview = mail ? previewMail(mail, { form: formName }) : null;

  return (
    <Card title={MAIL_TITLE} note={MAIL_NOTE}>
      <div className="space-y-3 p-4" data-forms-mail={on ? "on" : "off"}>
        <div className="flex items-center justify-between gap-3">
          <span className="text-sm text-foreground">Send the visitor a thank-you mail</span>
          <Switch
            checked={on}
            onChange={(next) => onChange(setEnabled(mail, next, list))}
            label="Send the visitor a thank-you mail"
          />
        </div>

        {on && !view.hasEmail ? (
          <p className="text-xs text-muted-foreground" role="status" data-forms-mail-note="no-email">{NO_EMAIL_NOTE}</p>
        ) : null}

        {on && mail ? (
          <>
            <div className="space-y-1">
              <label htmlFor={`${uid}-box`} className="block text-xs font-medium text-foreground">Send it from</label>
              {mailboxes === "loading" ? (
                <p className="text-xs text-muted-foreground" role="status">{MAILBOX_LOADING}</p>
              ) : mailboxes === "failed" ? (
                <p className="text-xs text-destructive" role="alert">{MAILBOX_FAILED}</p>
              ) : noMailbox ? (
                <p className="text-xs text-muted-foreground" data-forms-mail-note="no-mailbox">{NO_MAILBOX_NOTE}</p>
              ) : (
                <SelectButton
                  id={`${uid}-box`}
                  label="Send it from"
                  value={view.picked}
                  prompt="Pick a mailbox"
                  options={list.map((m) => ({ value: m.id, label: m.label }))}
                  onChange={(id) => patch({ mailbox_account_id: id })}
                  widthClass="w-full @md:w-72"
                />
              )}
              {view.otherMailbox ? (
                <p className="text-xs text-muted-foreground" role="status" data-forms-mail-note="other-mailbox">{OTHER_MAILBOX_NOTE}</p>
              ) : null}
            </div>

            <div className="space-y-1">
              <label htmlFor={`${uid}-subject`} className="block text-xs font-medium text-foreground">Subject</label>
              <Input
                id={`${uid}-subject`}
                value={mail.subject}
                maxLength={SUBJECT_MAX}
                onChange={(e) => patch({ subject: e.target.value })}
              />
            </div>
            <div className="space-y-1">
              <label htmlFor={`${uid}-body`} className="block text-xs font-medium text-foreground">Message</label>
              <Textarea
                id={`${uid}-body`}
                rows={6}
                maxLength={BODY_MAX}
                value={mail.body}
                onChange={(e) => patch({ body: e.target.value })}
              />
              <p className="text-xs text-muted-foreground">{MERGE_NOTE}</p>
            </div>
            {issues.map((m) => (
              <p key={m} className="text-xs text-destructive" role="alert">{m}</p>
            ))}

            {preview ? (
              <section aria-label="Preview of the mail" className="space-y-1 rounded-lg border border-border bg-secondary p-3" data-forms-mail-preview="">
                <h4 className="text-xs font-medium text-foreground">What the visitor gets</h4>
                <p className="break-words text-xs font-medium text-foreground">{preview.subject}</p>
                <p className="whitespace-pre-wrap break-words text-xs text-foreground">{preview.body}</p>
                <p className="text-[11px] text-muted-foreground">{FOOTER_NOTE}</p>
              </section>
            ) : null}

            <div className="flex flex-wrap items-center gap-3" data-forms-mail-approval={view.approval}>
              <p className={`text-xs ${toneOf(view.approval)}`} role="status">
                {view.approval === "approved"
                  ? approvedLine(saved?.confirmation_mail_approval, (iso) => shortDate(iso))
                  : APPROVAL_WORDS[view.approval]}
              </p>
              {view.canApprove ? (
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={view.approveOff !== null || approving}
                  title={view.approveOff ?? undefined}
                  onClick={() => setAsking(true)}
                >
                  {view.approveOff ?? APPROVE_LABEL}
                </Button>
              ) : null}
            </div>
            {approveError ? <p className="text-xs text-destructive" role="alert">{approveError}</p> : null}
          </>
        ) : null}
      </div>
      <ConfirmDialog
        open={asking}
        title={APPROVE_LABEL}
        body={approveBody(labelOf(mail?.mailbox_account_id ?? null))}
        note="If you change the subject or the message later, you approve it again."
        confirmLabel={APPROVE_LABEL}
        confirmVariant="primary"
        icon="Mail"
        busy={approving}
        onConfirm={() => {
          setAsking(false);
          onApprove();
        }}
        onCancel={() => setAsking(false)}
      />
    </Card>
  );
}

/** The mailboxes of the member, read through the one read cache (AGENTS.md rule 9). */
function useMailboxes(): MailboxRead {
  const { data, loading, error } = useCachedResource<Mailbox[]>("crm:forms:mail:mailboxes", async () =>
    (await listEmailAccounts()).map((a) => ({ id: a.id, label: a.displayLabel || a.label || a.emailAddress })),
  );
  if (data) return data;
  return loading || !error ? "loading" : "failed";
}

export function ThankYouMailSection({
  mail,
  saved,
  fields,
  formName,
  dirty,
  waits,
  unavailable,
  issues,
  onChange,
  onApprove,
  onUnavailable,
}: Omit<ThankYouMailCardProps, "mailboxes" | "approving" | "approveError" | "onApprove"> & {
  /** Approve the saved text. It answers the form after it, or throws a refusal. */
  onApprove: (version: number) => Promise<unknown>;
  /** The server refused with 409 `mail_off`. */
  onUnavailable: () => void;
}) {
  const mailboxes = useMailboxes();
  const [approving, setApproving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <ThankYouMailCard
      mail={mail}
      saved={saved}
      mailboxes={mailboxes}
      fields={fields}
      formName={formName}
      dirty={dirty}
      waits={waits}
      unavailable={unavailable}
      issues={issues}
      approving={approving}
      approveError={error}
      onChange={onChange}
      onApprove={() => {
        if (!saved) return;
        setError(null);
        setApproving(true);
        onApprove(saved.version)
          .catch((e: unknown) => {
            if (isMailOff(e)) onUnavailable();
            else setError(mailErrorMessage(e, "The mail was not approved."));
          })
          .finally(() => setApproving(false));
      }}
    />
  );
}
