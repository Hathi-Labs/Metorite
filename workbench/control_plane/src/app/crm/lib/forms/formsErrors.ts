// ── The plain words of each refusal of the forms routes (CRM-M10) ──────────

import { CrmError, TRY_AGAIN } from "../api";

export const FORM_ERROR_WORDS: Record<string, string> = {
  not_crm_admin: "Only a CRM admin can publish, pause or close a form, or change one that is not a draft. Ask a CRM admin.",
  not_failed: "This answer did not fail, or it is being tried now.",
  door_missing: "The public link of this form is gone. Make a new form.",
  version_conflict: "Someone else saved this form after you opened it.",
  form_live: "This form is in use. Close a live form before you delete it. A CRM admin can change where its answers go.",
  nothing_pending: "This form has no changes to publish.",
  version_gone: "This version of the form is gone. Pick another one.",
  draft_pending: "This form has changes that are not published. Publish or discard them first.",
  live_changed: "Someone changed the live form after you began. Discard your changes, and make them again.",
  drafts_off: "This form is gone, or your forms keep no unpublished changes now. Reload the page.",
  form_closed: "This form is closed. A closed form cannot open again.",
  form_not_live: "This form is a draft. Publish it first.",
  duplicate_mapping: "Two fields save to the same CRM field. Change one of them.",
  choice_not_in_list: "A dropdown choice is not in the list of its CRM field. Add it to the CRM field, or remove it from the form.",
  choice_ambiguous: "A dropdown choice matches two options of its CRM field. Rename an option in the CRM, or change the choice in the form.",
  required_unmapped: "A required CRM field has no required form field. Add one, or mark the field Required. Then publish.",
  target_not_ready: "This kind of form cannot go live yet. It stays a draft.",
  mirror_mode_create: "Your CRM is synced from Zoho, so it takes no new form or change.",
  invalid_field_spec: "A field is not valid. Check its label, type and choices.",
  show_if_invalid: "A question waits for an answer that cannot come. Check its Show this question.",
  kit_off: "Choose many, ratings and questions that show only for an answer, layouts and the picture look are off for your company.",
  unknown_target: "This kind of record is not available for forms. Pick another one.",
  unknown_field_key: "A field saves to a CRM field that no longer exists. Pick another CRM field.",
  pipeline_not_found: "The pipeline of this form is gone. Pick another pipeline.",
  stage_not_in_pipeline: "The stage does not belong to the pipeline. Pick the stage again.",
  routing_question: "The question that picks the pipeline is gone, or it is not a dropdown list. Pick another question.",
  routing_choice: "A rule names a choice that the question does not offer. Change the rule or remove it.",
  stage_closed: "The stage is won or lost. Pick an open stage, then publish.",
  bad_origin: "A website address is not valid. Use an https:// address with no path and no *.",
  bad_redirect: "The web page after sending is not valid. Use an https:// address.",
  owner_not_member: "An owner is no longer a member. Pick another owner.",
  privacy_contact_required:
    "This form needs a privacy contact email. Enter one in Privacy contact email, under Consent and limits, and save.",
  bad_status: "The list cannot show that status. Reload the page.",
  bad_cursor: "The next page of the list did not load. Reload the page.",
  forms_host_missing: "Forms have no public address yet. Ask your admin to set one.",
  unknown_tag: "This form has no such source tag.",
  landing_off: "Landing pages are off for your company. Ask the owner to turn them on.",
  asks_for_secret: "A landing page must not ask for a password, a one-time code, a PIN or a card number. Change the words of that question or remove it.",
  picture_too_large: "This picture is larger than 5 MB. Make it smaller, then add it again.",
  picture_invalid: "This file is not a picture that a page can show. Use another one, as a PNG or a JPEG.",
  picture_busy: "Other pictures are being read now. Try again in a moment.",
  pictures_full: "Your company holds 100 pictures, the most that it can. Take a picture out of a form that you no longer use, and save that form. A picture that no form uses makes room 12 hours after it was added.",
  unknown_picture: "A picture of this form is gone. Choose it again.",
  mail_off: "Thank-you mail is off for your company. Ask the owner to turn it on.",
  mailbox_required: "Pick the mailbox that sends the thank-you mail, then save.",
  not_mailbox_owner: "Only the owner of this mailbox can pick it or approve its mail. Ask the owner.",
};

/** The 422 that points the editor to the privacy contact field (S4 build notes, B4). */
export const PRIVACY_CODE = "privacy_contact_required";

export const FORM_GONE = "This form does not exist any more.";

export const codeOfError = (e: unknown): string | undefined => (e instanceof CrmError ? e.code : undefined);

/** The keys that a 409 `live_changed` names: the live form changed under the draft (WF-3c). */
export function clashKeys(e: unknown): string[] {
  const keys = e instanceof CrmError ? e.detail?.keys : null;
  return Array.isArray(keys) ? keys.map(String) : [];
}

/** The `problems` of a 422 `invalid_field_spec`, as lines. */
function problemsOf(e: CrmError): string[] {
  const list = e.detail?.problems;
  if (!Array.isArray(list)) return [];
  return list
    .map((p) => (typeof p === "string" ? p : String((p as { message?: unknown } | null)?.message ?? "")))
    .filter(Boolean);
}

/** The codes whose server message says more than the map words (FX-6). */
const NAMES_THE_CHOICE = new Set(["choice_not_in_list", "choice_ambiguous", "routing_choice", "show_if_invalid"]);

export function formsErrorMessage(e: unknown, fallback: string = TRY_AGAIN): string {
  if (!(e instanceof CrmError)) return fallback;
  // FX-6: the server message names the choice. The map words stand in for a refusal with none.
  const named = e.code && NAMES_THE_CHOICE.has(e.code) ? e.detail?.message : undefined;
  if (typeof named === "string" && named) return named;
  const words = e.code ? FORM_ERROR_WORDS[e.code] : undefined;
  if (words) {
    const problems = e.code === "invalid_field_spec" ? problemsOf(e) : [];
    return problems.length ? `${words} ${problems.join(" ")}` : words;
  }
  if (e.status === 404) return FORM_GONE;
  return e.message || fallback;
}
