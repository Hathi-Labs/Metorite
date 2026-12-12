// ── The thank-you mail of a form: the rules of the card (CRM-FORMS S13d) ───
//
// Pure. `ThankYouMailCard.tsx` only draws what this file decides. The server
// owns every rule here (`gateway/routes/crm/form_mail.py`), and
// `serverParity.test.ts` reads that file, so a change on either side fails.
//
// What the wire does NOT say, and this file works out:
// - "Changed since it was approved". The server clears the approval on any
//   change of a member key. A saved form reads "Not approved yet" after that.
//   The card knows the change only while the edit is not saved.
// - Whether mail is on for the org. `GET /crm/mode` has no such key. The card
//   shows until a save or an approval answers 409 `mail_off`.

import { CrmError } from "../api";
import { formsErrorMessage } from "./formsErrors";
import type { Form, FormField, MailIn } from "./types";

export const SUBJECT_MAX = 150;
export const BODY_MAX = 4000;
/** The only merge fields (B3). */
export const MERGE_FIELDS = ["{org}", "{form}"] as const;

export const DEFAULT_SUBJECT = "Thank you from {org}";
export const DEFAULT_BODY = "Hello,\n\nThank you for filling in {form}. We got your message and we will be in touch.\n\n{org}";

/** What the preview shows for the two names that the server fills in. */
export const PREVIEW_ORG = "Your company";
export const PREVIEW_FORM = "our form";
export const PREVIEW_LINK = "(the unsubscribe link of this mail)";

export const MAIL_TITLE = "Thank-you mail";
export const MAIL_NOTE = "A plain mail to each person who sends the form. It goes from your own mailbox.";
export const MERGE_NOTE = "Only {org} and {form} fill in. The mail holds nothing the visitor typed.";
export const NO_EMAIL_NOTE = "This form has no Email question, so it cannot send a mail. Add an Email field first.";
export const OFF_NOTE = "Thank-you mail is off for your company. Ask the owner to turn it on.";
export const NO_MAILBOX_NOTE = "You have no mailbox connected. Connect one in Email, then come back.";
export const MAILBOX_LOADING = "Loading your mailboxes";
export const MAILBOX_FAILED = "Your mailboxes did not load. Reload the page.";
export const OTHER_MAILBOX_NOTE = "This mail goes from the mailbox of another member. Only that member can approve it.";
/** The approval is of the mail that is live, so a mail that waits for Update has none yet (WF-3c). */
export const UPDATE_FIRST_NOTE = "Update first, then approve.";
export const SAVE_FIRST_NOTE = "Save first";
export const APPROVE_LABEL = "Approve this mail";
export const FOOTER_NOTE = "The mail ends with a line that says why the visitor got it, and a link to get no more mail. The server adds it.";
export const NOT_ADMIN_WORDS = "Only a CRM admin can approve this mail. Ask a CRM admin.";

/** One mailbox of the member, as the card needs it. */
export type Mailbox = { id: string; label: string };

export type ApprovalState = "approved" | "changed" | "not_approved";

export type Approval = { approved: boolean; approved_by: string | null; approved_at: string | null };

/** A new block, switched on, with text that the server takes. */
export function startMail(mailboxes: readonly Mailbox[]): MailIn {
  return {
    enabled: true,
    subject: DEFAULT_SUBJECT,
    body: DEFAULT_BODY,
    mailbox_account_id: mailboxes.length === 1 ? mailboxes[0].id : null,
  };
}

/** The switch. A block that exists stays, with its text, so a new "on" keeps what the member wrote. */
export function setEnabled(mail: MailIn | null | undefined, on: boolean, mailboxes: readonly Mailbox[]): MailIn | null {
  if (!mail) return on ? startMail(mailboxes) : null;
  return { ...mail, enabled: on };
}

/** The keys that the server compares, to decide that the approval stands. */
export function sameMail(a: MailIn | null | undefined, b: MailIn | null | undefined): boolean {
  if (!a || !b) return !a && !b;
  return a.enabled === b.enabled && a.subject === b.subject && a.body === b.body &&
    (a.mailbox_account_id ?? null) === (b.mailbox_account_id ?? null);
}

/** The text as the server stores it: the subject and the body are trimmed, and a line break is `\n`. */
export function tidy(mail: MailIn): MailIn {
  return {
    enabled: mail.enabled,
    subject: mail.subject.trim(),
    body: mail.body.replace(/\r\n/g, "\n").trim(),
    mailbox_account_id: mail.mailbox_account_id ?? null,
  };
}

/**
 * The state of the approval. `saved` is the block of the saved form and
 * `approval` its `confirmation_mail_approval`. `mail` is the block in the editor.
 * An edit of an approved mail reads "changed" until the member saves it.
 */
export function approvalState(
  mail: MailIn | null | undefined,
  saved: MailIn | null | undefined,
  approval: Approval | null | undefined,
): ApprovalState {
  if (!approval?.approved || !saved) return "not_approved";
  return sameMail(tidy(mail ?? saved), tidy(saved)) ? "approved" : "changed";
}

export const APPROVAL_WORDS: Record<ApprovalState, string> = {
  approved: "Approved",
  changed: "Changed since it was approved. Save it, then approve it again.",
  not_approved: "Not approved yet. The form sends no mail until the owner of the mailbox approves it.",
};

/** "Approved by asha@example.com on 12 Dec". */
export function approvedLine(approval: Approval | null | undefined, when: (iso: string | null) => string): string {
  const by = approval?.approved_by;
  const at = approval?.approved_at ? when(approval.approved_at) : "";
  if (by && at) return `Approved by ${by} on ${at}`;
  return by ? `Approved by ${by}` : APPROVAL_WORDS.approved;
}

export const hasEmailQuestion = (fields: readonly Pick<FormField, "type">[]): boolean => fields.some((f) => f.type === "email");

// ── What the card draws ────────────────────────────────────────────────────

export type MailboxRead = readonly Mailbox[] | "loading" | "failed";

export type MailView = {
  /** "off": the switch is off. The rest is hidden. "unavailable": the server refused the mail for the org. */
  kind: "unavailable" | "off" | "on";
  hasEmail: boolean;
  /** The mailbox read. */
  mailboxes: MailboxRead;
  /** The chosen mailbox is not in my list. */
  otherMailbox: boolean;
  /** What the picker shows, or "" for none. */
  picked: string;
  approval: ApprovalState;
  /** The button shows. It acts only when `approveOff` is null. */
  canApprove: boolean;
  /** Why the button is off, or null. */
  approveOff: string | null;
};

export function mailView(args: {
  mail: MailIn | null | undefined;
  saved: Form | null;
  mailboxes: MailboxRead;
  fields: readonly Pick<FormField, "type">[];
  /** True while the form has unsaved edits of any kind. */
  dirty: boolean;
  /** The mail waits for Update (WF-3c). */
  waits?: boolean;
  unavailable: boolean;
}): MailView {
  const { mail, saved, mailboxes, fields, dirty, waits, unavailable } = args;
  const list = Array.isArray(mailboxes) ? (mailboxes as readonly Mailbox[]) : [];
  const id = mail?.mailbox_account_id ?? null;
  const mine = !!id && list.some((m) => m.id === id);
  const otherMailbox = !!id && Array.isArray(mailboxes) && !mine;
  const approval = approvalState(mail, saved?.confirmation_mail, saved?.confirmation_mail_approval);
  const on = !!mail?.enabled;
  const canApprove = on && mine && approval !== "approved";
  const approveOff = !canApprove ? null : !saved ? SAVE_FIRST_NOTE : dirty ? SAVE_FIRST_NOTE : waits ? UPDATE_FIRST_NOTE : null;
  return {
    kind: unavailable ? "unavailable" : on ? "on" : "off",
    hasEmail: hasEmailQuestion(fields),
    mailboxes,
    otherMailbox,
    picked: mine ? (id as string) : "",
    approval,
    canApprove,
    approveOff,
  };
}

// ── The check of a save ────────────────────────────────────────────────────

const BRACE = /\{[^{}]*\}/g;

/** The server's `_merge_ok`: each `{...}` is a merge field, and no brace stands alone. */
export function mergeOk(value: string): boolean {
  if ((value.match(BRACE) ?? []).some((m) => !(MERGE_FIELDS as readonly string[]).includes(m))) return false;
  const rest = value.replace(BRACE, "");
  return !rest.includes("{") && !rest.includes("}");
}

export type MailIssue = { message: string };

export function mailIssues(mail: MailIn | null | undefined, unavailable = false): MailIssue[] {
  if (!mail || !mail.enabled || unavailable) return [];
  const out: MailIssue[] = [];
  const subject = mail.subject.trim();
  const body = mail.body.replace(/\r\n/g, "\n").trim();
  if (!subject) out.push({ message: "Write the subject of the thank-you mail." });
  else if (subject.length > SUBJECT_MAX) out.push({ message: `The subject has ${SUBJECT_MAX} letters at most.` });
  else if (!mergeOk(subject)) out.push({ message: "The subject holds a { or } that is not {org} or {form}." });
  if (!body) out.push({ message: "Write the message of the thank-you mail." });
  else if (body.length > BODY_MAX) out.push({ message: `The message has ${BODY_MAX} letters at most.` });
  else if (!mergeOk(body)) out.push({ message: "The message holds a { or } that is not {org} or {form}." });
  if (!mail.mailbox_account_id) out.push({ message: "Pick the mailbox that sends the thank-you mail." });
  return out;
}

// ── The preview ────────────────────────────────────────────────────────────

/** Fill the two merge fields in one pass, as the server's `_fill` does. */
export function fill(value: string, org: string, form: string): string {
  return value.replace(/\{(org|form)\}/g, (_m, key: string) => (key === "org" ? org : form));
}

/** The footer of `form_mail.render_mail`. `serverParity.test.ts` holds it equal. */
export function footerOf(org: string, link: string): string {
  return `--\n${org} sent you this mail because you filled in a form of ${org}.\nTo get no more mail like this from ${org}, open this link:\n${link}`;
}

export type MailPreview = { subject: string; body: string };

/** The mail as the visitor gets it, with the opt-out link left as a note. */
export function previewMail(mail: MailIn, names: { org?: string; form?: string } = {}): MailPreview {
  const org = names.org?.trim() || PREVIEW_ORG;
  const form = names.form?.trim() || PREVIEW_FORM;
  const one = (s: string) => s.replace(/[\x00-\x1f\x7f]+/g, " ").trim();
  const t = tidy(mail);
  return {
    subject: fill(t.subject, one(org), one(form)),
    body: `${fill(t.body, org, form)}\n\n${footerOf(org, PREVIEW_LINK)}`,
  };
}

// ── Refusals ───────────────────────────────────────────────────────────────

/** The plain line of a refusal of the save or the approval. A 403 `not_crm_admin` here means the approval. */
export function mailErrorMessage(e: unknown, fallback: string): string {
  if (e instanceof CrmError && e.code === "not_crm_admin") return NOT_ADMIN_WORDS;
  return formsErrorMessage(e, fallback);
}

export const isMailOff = (e: unknown): boolean => e instanceof CrmError && e.code === "mail_off";
