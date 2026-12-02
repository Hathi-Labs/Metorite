// ── The public host of the forms (CRM-FORMS-UI, task 4934) ─────────────────
//
// ONE seam for the origin that the Embed tab puts in a snippet. Task 4933 (the
// backend lane, gcp-quota) owns the real origin. It comes from the brand (see
// `src/lib/brand.ts`): the Aroh build shows an Aroh host and never the host of
// another brand. Until 4933 lands, this returns a development value, so the Embed tab
// draws real-looking snippets. Nothing else in the forms files names a host.

import type { FormsHost } from "./types";

/** Development only. Task 4933 replaces it with the origin of the brand. */
export const DEV_FORMS_HOST: FormsHost = {
  origin: "http://localhost:3000",
  script_path: "/embed/form.js",
  page_path: "/f",
};

export function getFormsHost(): FormsHost {
  return DEV_FORMS_HOST;
}
