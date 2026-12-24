// The rules of the thank-you mail card (CRM-FORMS S13d, task 5351), and the stub round trip.
import { afterEach, describe, expect, it, vi } from "vitest";

import { createFormsStub, MY_MAILBOXES, OWNERS, PIPELINES, TARGETS, type StubOptions } from "./__fixtures__/formsStub";
import { blankModel, isDirty, modelOf, toInput, validate } from "./editorState";
import { getFormsApi } from "./formsApi";
import {
  approvalState,
  approvedLine,
  BODY_MAX,
  footerOf,
  mailErrorMessage,
  mailIssues,
  mailView,
  mergeOk,
  NOT_ADMIN_WORDS,
  previewMail,
  sameMail,
  setEnabled,
  startMail,
  SUBJECT_MAX,
  type Mailbox,
} from "./mailModel";
import { CrmError } from "../api";
import type { Form, FormsLists, MailIn } from "./types";

const lists: FormsLists = { pipelines: PIPELINES, owners: OWNERS, targets: TARGETS };
const boxes: Mailbox[] = [{ id: "mb-1", label: "asha@example.com" }, { id: "mb-2", label: "sales@example.com" }];
const mail = (patch: Partial<MailIn> = {}): MailIn => ({
  enabled: true, subject: "Thanks from {org}", body: "We got your message.", mailbox_account_id: "mb-1", ...patch,
});
const email = [{ type: "email" as const }];
const saved = (m: MailIn | null, approved: boolean): Form =>
  ({
    id: "f", version: 3, confirmation_mail: m,
    confirmation_mail_approval: m ? { approved, approved_by: approved ? "asha@example.com" : null, approved_at: approved ? "2026-12-09T10:00:00Z" : null } : null,
  }) as unknown as Form;
const view = (over: Partial<Parameters<typeof mailView>[0]> = {}) =>
  mailView({ mail: mail(), saved: saved(mail(), false), mailboxes: boxes, fields: email, dirty: false, unavailable: false, ...over });

describe("the states of the card", () => {
  it("off: no block, or a block that is switched off", () => {
    expect(view({ mail: null, saved: null }).kind).toBe("off");
    expect(view({ mail: mail({ enabled: false }) }).kind).toBe("off");
  });
  it("unavailable: the server said mail is off for the org", () => {
    expect(view({ unavailable: true }).kind).toBe("unavailable");
  });
  it("no mailbox: the member has none, so nothing can be picked or approved", () => {
    const v = view({ mail: mail({ mailbox_account_id: null }), mailboxes: [] });
    expect(v.picked).toBe("");
    expect(v.canApprove).toBe(false);
  });
  it("not approved: the button shows, and it acts on a saved form", () => {
    const v = view();
    expect(v.approval).toBe("not_approved");
    expect(v.canApprove).toBe(true);
    expect(v.approveOff).toBeNull();
  });
  it("approved: no button", () => {
    const m = mail();
    const v = view({ saved: saved(m, true) });
    expect(v.approval).toBe("approved");
    expect(v.canApprove).toBe(false);
  });
  it("changed: an approved mail with an unsaved edit reads changed, and the button says Save first", () => {
    const v = view({ saved: saved(mail(), true), mail: mail({ body: "A new text." }), dirty: true });
    expect(v.approval).toBe("changed");
    expect(v.canApprove).toBe(true);
    expect(v.approveOff).toBe("Save first");
  });
  it("another member's mailbox: no button, and a line says why", () => {
    const v = view({ mail: mail({ mailbox_account_id: "mb-other" }), saved: saved(mail({ mailbox_account_id: "mb-other" }), false) });
    expect(v.otherMailbox).toBe(true);
    expect(v.canApprove).toBe(false);
    expect(v.picked).toBe("");
  });
  it("an edit of any kind turns the approve button off, and a new form has nothing to approve yet", () => {
    expect(view({ dirty: true }).approveOff).toBe("Save first");
    expect(view({ saved: null }).approveOff).toBe("Save first");
  });
  it("loading mailboxes: the other-mailbox line waits for the answer", () => {
    expect(view({ mailboxes: "loading" }).otherMailbox).toBe(false);
  });
});

describe("the approval", () => {
  const approval = { approved: true, approved_by: "asha@example.com", approved_at: "2026-12-09T10:00:00Z" };
  it("reads the server answer, and a changed text is 'changed' until it is saved", () => {
    expect(approvalState(mail(), mail(), approval)).toBe("approved");
    expect(approvalState(mail({ subject: "Other" }), mail(), approval)).toBe("changed");
    expect(approvalState(mail({ enabled: false }), mail(), approval)).toBe("changed");
    expect(approvalState(mail(), mail(), { ...approval, approved: false })).toBe("not_approved");
    expect(approvalState(mail(), null, null)).toBe("not_approved");
  });
  it("ignores spaces that the server trims", () => {
    expect(approvalState(mail({ body: "  We got your message.\r\n" }), mail(), approval)).toBe("approved");
  });
  it("names the approver and the date", () => {
    expect(approvedLine(approval, () => "9 Dec")).toBe("Approved by asha@example.com on 9 Dec");
  });
});

describe("the switch and the check", () => {
  it("a first 'on' starts a block that the server takes, with the one mailbox picked", () => {
    const m = setEnabled(null, true, [boxes[0]])!;
    expect(m).toMatchObject({ enabled: true, mailbox_account_id: "mb-1" });
    expect(mailIssues(m)).toEqual([]);
    expect(startMail(boxes).mailbox_account_id).toBeNull();
  });
  it("'off' keeps the text, and a never-set block stays null", () => {
    expect(setEnabled(mail(), false, boxes)).toEqual(mail({ enabled: false }));
    expect(setEnabled(null, false, boxes)).toBeNull();
  });
  it("refuses what the server refuses: empty text, long text, a stray brace, no mailbox", () => {
    expect(mailIssues(mail({ subject: " " })).length).toBe(1);
    expect(mailIssues(mail({ subject: "x".repeat(SUBJECT_MAX + 1) })).length).toBe(1);
    expect(mailIssues(mail({ body: "x".repeat(BODY_MAX + 1) })).length).toBe(1);
    expect(mailIssues(mail({ body: "Hello {name}" })).length).toBe(1);
    expect(mailIssues(mail({ mailbox_account_id: null }))[0].message).toContain("Pick the mailbox");
    expect(mailIssues(mail({ enabled: false, subject: "" }))).toEqual([]);
    expect(mergeOk("Hi {org} from {form}")).toBe(true);
    expect(mergeOk("a } b")).toBe(false);
  });
  it("blocks a save through `validate`, and sends no key when there is no block", () => {
    const base = { ...blankModel(lists), name: "Contact us" };
    expect(validate(base, lists)).toEqual([]);
    expect(toInput(base)).not.toHaveProperty("confirmation_mail");
    const bad = { ...base, confirmation_mail: mail({ subject: "" }) };
    expect(validate(bad, lists).map((i) => i.section)).toEqual(["mail"]);
  });
  it("is dirty when the mail changes, and sends the trimmed text", () => {
    const base = { ...blankModel(lists), name: "Contact us" };
    const edited = { ...base, confirmation_mail: mail({ subject: " Hi ", body: "A\r\nB " }) };
    expect(isDirty(edited, base)).toBe(true);
    expect(toInput(edited).confirmation_mail).toEqual(mail({ subject: "Hi", body: "A\nB" }));
    expect(sameMail(mail(), mail({ mailbox_account_id: null }))).toBe(false);
  });
});

describe("the preview", () => {
  it("fills the two merge fields and ends with the footer of the server", () => {
    const p = previewMail(mail({ subject: "Hi from {org}", body: "About {form}." }), { org: "Acme", form: "Contact" });
    expect(p.subject).toBe("Hi from Acme");
    expect(p.body).toBe(`About Contact.\n\n${footerOf("Acme", "(the unsubscribe link of this mail)")}`);
    expect(p.body).toContain("To get no more mail like this from Acme");
  });
  it("fills in one pass, so a name that holds a merge field stays text", () => {
    expect(previewMail(mail({ subject: "{org}" }), { org: "{form}", form: "x" }).subject).toBe("{form}");
  });
});

describe("the refusals", () => {
  it("says the approval words for a 403 not_crm_admin, and the map words for the mail codes", () => {
    expect(mailErrorMessage(new CrmError("no", 403, "not_crm_admin"), "x")).toBe(NOT_ADMIN_WORDS);
    expect(mailErrorMessage(new CrmError("no", 409, "mail_off"), "x")).toContain("Thank-you mail is off");
    expect(mailErrorMessage(new CrmError("no", 422, "mailbox_required"), "x")).toContain("Pick the mailbox");
    expect(mailErrorMessage(new CrmError("no", 403, "not_mailbox_owner"), "x")).toContain("Only the owner of this mailbox");
  });
});

describe("the editor against the stub", () => {
  afterEach(() => vi.unstubAllGlobals());
  const setup = (options: StubOptions = {}) => {
    const stub = createFormsStub(options);
    vi.stubGlobal("fetch", stub.fetch);
    return { stub, api: getFormsApi() };
  };
  const draft = async (api: ReturnType<typeof getFormsApi>) => {
    const out = await api.get("form-draft");
    return modelOf(out);
  };

  it("saves the mail, approves it, and keeps the approval through a save that does not touch it", async () => {
    const { api } = setup();
    let form = await api.get("form-draft");
    const model = { ...(await draft(api)), confirmation_mail: mail() };
    form = await api.update(form.id, toInput(model), form.version);
    expect(form.confirmation_mail_approval).toMatchObject({ approved: false });
    form = await api.approveMail(form.id, form.version);
    expect(form.confirmation_mail_approval).toMatchObject({ approved: true, approved_by: OWNERS[0].email });
    // A save of another key sends the same mail, and the approval stands.
    form = await api.update(form.id, toInput({ ...modelOf(form), name: "Demo request 2" }), form.version);
    expect(form.confirmation_mail_approval?.approved).toBe(true);
    // A new subject clears it.
    form = await api.update(form.id, toInput({ ...modelOf(form), confirmation_mail: mail({ subject: "New" }) }), form.version);
    expect(form.confirmation_mail_approval?.approved).toBe(false);
  });
  it("a form with no mail stays with none after a save", async () => {
    const { api } = setup();
    const form = await api.get("form-draft");
    const out = await api.update(form.id, toInput(await draft(api)), form.version);
    expect(out.confirmation_mail ?? null).toBeNull();
  });
  it("refuses with the codes of the server", async () => {
    const off = setup({ mailOff: true });
    const form = await off.api.get("form-draft");
    await expect(off.api.update(form.id, toInput({ ...(await draft(off.api)), confirmation_mail: mail() }), form.version))
      .rejects.toMatchObject({ code: "mail_off" });
    const foreign = setup({ myMailboxes: [] });
    const f2 = await foreign.api.get("form-draft");
    await expect(foreign.api.update(f2.id, toInput({ ...(await draft(foreign.api)), confirmation_mail: mail() }), f2.version))
      .rejects.toMatchObject({ code: "not_mailbox_owner" });
    const none = setup();
    const f3 = await none.api.get("form-draft");
    await expect(none.api.update(f3.id, toInput({ ...(await draft(none.api)), confirmation_mail: mail({ mailbox_account_id: null }) }), f3.version))
      .rejects.toMatchObject({ code: "mailbox_required" });
    const member = setup({ admin: false });
    await expect(member.api.approveMail("form-draft", 1)).rejects.toMatchObject({ code: "not_crm_admin" });
    expect(MY_MAILBOXES.length).toBeGreaterThan(0);
  });
});
