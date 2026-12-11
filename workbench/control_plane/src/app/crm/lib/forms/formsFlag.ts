"use client";

// ── The CRM_FORMS_ORGS flag, on the client (CRM-FORMS-UI, task 4934) ───────
//
// The CRM reads each org flag from `GET /crm/mode`, as `pipeline_create` and
// `cutover_done` do. The Forms section reads `forms: true` from the same one
// read, so it costs no request. Task 4933 (gcp-quota) registers
// `CRM_FORMS_ORGS` in the Python registry and adds the `forms` key to the
// mode body. A missing key, as from an older gateway, reads as off.
//
// The section shows only when the CRM is Native AND the flag is on:
// - "unknown": the mode read has not answered. Draw nothing yet.
// - "on": draw the section.
// - "mirror": a Mirror org refuses a new lead. Draw one honest line.
// - "off": the flag is off for this org. Draw one honest line.

import type { CrmModeBody } from "../api";
import type { CrmMode } from "../connect";
import { useModeRead } from "../useCrmMode";

export type FormsGate = "unknown" | "on" | "mirror" | "off";

/** True only for an explicit `forms: true` in the body of `GET /crm/mode`. */
export function formsOn(body: CrmModeBody | null | undefined): boolean {
  return !!body && (body as { forms?: unknown }).forms === true;
}

/** True only for an explicit `form_landing: true`: the Page card of the editor shows (WF-4). */
export function landingOn(body: CrmModeBody | null | undefined): boolean {
  return !!body && (body as { form_landing?: unknown }).form_landing === true;
}

/** True only for an explicit `form_studio: true`: the start box and the four steps show (WF-3a, task 6089). */
export function studioOn(body: CrmModeBody | null | undefined): boolean {
  return !!body && (body as { form_studio?: unknown }).form_studio === true;
}

/** True only for an explicit `form_retry: true`: the editor shows the banners of FX-7 to FX-11 (tasks 5567 and 5568). */
export function retryOn(body: CrmModeBody | null | undefined): boolean {
  return !!body && (body as { form_retry?: unknown }).form_retry === true;
}

/** True only for an explicit `form_draft: true`: a live form keeps its changes in a draft until Update (WF-3c, task 6092). */
export function draftOn(body: CrmModeBody | null | undefined): boolean {
  return !!body && (body as { form_draft?: unknown }).form_draft === true;
}

/** True only for an explicit `form_kit: true`: the editor offers choose many, a rating and "show only if" (WF-3d, task 6093). */
export function kitOn(body: CrmModeBody | null | undefined): boolean {
  return !!body && (body as { form_kit?: unknown }).form_kit === true;
}

/** The pure rule: mode and flag to the state of the section. */
export function formsGate(mode: CrmMode, flagOn: boolean, loading = false): FormsGate {
  if (mode === "mirror") return "mirror";
  if (mode !== "native") return "unknown";
  if (loading) return "unknown";
  return flagOn ? "on" : "off";
}

/** Does the rail show the Forms row? Native and the flag on, nothing else. */
export function showFormsRow(mode: CrmMode, flagOn: boolean): boolean {
  return mode === "native" && flagOn;
}

export function useFormsGate(mode: CrmMode): { gate: FormsGate; flagOn: boolean; landing: boolean; studio: boolean; retry: boolean; draft: boolean; kit: boolean } {
  const { body, loading } = useModeRead(mode === "native");
  const flagOn = formsOn(body);
  return { gate: formsGate(mode, flagOn, loading), flagOn, landing: flagOn && landingOn(body), studio: flagOn && studioOn(body), retry: flagOn && retryOn(body), draft: flagOn && draftOn(body), kit: flagOn && kitOn(body) };
}
