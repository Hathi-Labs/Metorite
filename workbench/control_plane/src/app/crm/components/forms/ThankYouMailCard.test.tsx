import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { seedForms } from "../../lib/forms/__fixtures__/formsStub";
import { APPROVAL_WORDS, MAIL_TITLE, NO_EMAIL_NOTE, NO_MAILBOX_NOTE, OFF_NOTE, OTHER_MAILBOX_NOTE } from "../../lib/forms/mailModel";
import type { Form, MailIn } from "../../lib/forms/types";
import ThankYouMailCard, { approveBody, type ThankYouMailCardProps } from "./ThankYouMailCard";

vi.mock("@/app/email/lib/api", () => ({ listEmailAccounts: async () => [] }));

const boxes = [{ id: "mb-1", label: "asha@example.com" }];
const mail = (patch: Partial<MailIn> = {}): MailIn => ({
  enabled: true, subject: "Thanks from {org}", body: "We got your message.", mailbox_account_id: "mb-1", ...patch,
});
const base = seedForms().find((f) => f.id === "form-draft")!;
const withMail = (m: MailIn | null, approved = false): Form => ({
  ...base,
  confirmation_mail: m,
  confirmation_mail_approval: m ? { approved, approved_by: approved ? "asha@example.com" : null, approved_at: approved ? "2026-12-09T10:00:00Z" : null } : null,
});
const fields = [{ type: "email" as const }];
const draw = (over: Partial<ThankYouMailCardProps> = {}) =>
  renderToStaticMarkup(
    createElement(ThankYouMailCard, {
      mail: mail(), saved: withMail(mail()), mailboxes: boxes, fields, formName: "Demo request",
      dirty: false, unavailable: false, onChange: () => {}, onApprove: () => {}, ...over,
    }),
  );

describe("ThankYouMailCard", () => {
  it("off: the switch and nothing else", () => {
    const out = draw({ mail: null, saved: base });
    expect(out).toContain(MAIL_TITLE);
    expect(out).toContain("Send the visitor a thank-you mail");
    expect(out).toContain('data-forms-mail="off"');
    expect(out).not.toContain("Subject");
    expect(out).not.toContain("Approve this mail");
  });
  it("on: the mailbox, the subject, the message, the merge note and the preview with the footer", () => {
    const out = draw();
    for (const w of ["Send it from", "Subject", "Message", "Only {org} and {form} fill in", "What the visitor gets", "Thanks from Your company", "get no more mail like this"]) {
      expect(out).toContain(w);
    }
  });
  it("no mailbox: a plain line, and no approve button", () => {
    const out = draw({ mailboxes: [], mail: mail({ mailbox_account_id: null }), saved: withMail(mail({ mailbox_account_id: null })) });
    expect(out).toContain(NO_MAILBOX_NOTE);
    expect(out).not.toContain("Approve this mail");
  });
  it("not approved: says so and offers the button", () => {
    const out = draw();
    expect(out).toContain(APPROVAL_WORDS.not_approved);
    expect(out).toContain("Approve this mail");
    expect(out).toContain('data-forms-mail-approval="not_approved"');
  });
  it("approved: names the member and the date, and offers no button", () => {
    const out = draw({ saved: withMail(mail(), true) });
    expect(out).toContain("Approved by asha@example.com on");
    expect(out).toContain('data-forms-mail-approval="approved"');
    expect(out).not.toContain(">Approve this mail<");
  });
  it("changed: says the text changed, and the button says Save first and is off", () => {
    const out = draw({ saved: withMail(mail(), true), mail: mail({ body: "Another text." }), dirty: true });
    expect(out).toContain("Changed since it was approved");
    expect(out).toContain("Save first");
    expect(out).toMatch(/<button[^>]*disabled[^>]*>[^<]*Save first/);
  });
  it("another member's mailbox: a line, and no button", () => {
    const out = draw({ mail: mail({ mailbox_account_id: "mb-9" }), saved: withMail(mail({ mailbox_account_id: "mb-9" })) });
    expect(out).toContain(OTHER_MAILBOX_NOTE);
    expect(out).not.toContain("Approve this mail");
  });
  it("a form with no Email question says it cannot send", () => {
    expect(draw({ fields: [{ type: "text" }] })).toContain(NO_EMAIL_NOTE);
    expect(draw()).not.toContain(NO_EMAIL_NOTE);
  });
  it("mail off for the org: one plain line instead of the card body", () => {
    const out = draw({ unavailable: true });
    expect(out).toContain(OFF_NOTE);
    expect(out).not.toContain("Subject");
  });
  it("shows the issues of a save, and the refusal of an approval", () => {
    const out = draw({ issues: ["Write the subject of the thank-you mail."], approveError: "Only a CRM admin can approve this mail. Ask a CRM admin." });
    expect(out).toContain("Write the subject");
    expect(out).toContain("Only a CRM admin can approve");
  });
  it("the confirm says who gets the mail, from where, and how often", () => {
    expect(approveBody("asha@example.com")).toBe("Each person who fills in this form gets this mail, from asha@example.com, once a day at most.");
  });
});
