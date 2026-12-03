// ── The forms API the UI uses (CRM-FORMS-UI, task 4934) ────────────────────
//
// Task 4933 replaces this with the gateway client under /api/crm/forms.
// Until then, ONE in-memory mock serves the whole page, so a form that the
// member makes in the editor shows in the list.

import { createFormsMock } from "./formsMock";
import type { FormsApi } from "./types";

let api: FormsApi | null = null;

export function getFormsApi(): FormsApi {
  api ??= createFormsMock();
  return api;
}

/** Tests only: put another API in place, or null for a fresh mock. */
export function __setFormsApiForTests(next: FormsApi | null): void {
  api = next;
}
