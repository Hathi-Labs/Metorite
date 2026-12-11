/**
 * What the Forms tab of the CRM tells the one assistant about its page
 * (CRM-M10 WF-6a, `navigation_shell.md` §7.1). With the open form, "add a
 * phone question" needs no name. Facts only: the id, the name and the status.
 * A name is member text, so it is quoted as data. The id is a hint: each tool
 * reads the form through the member's own rights.
 */

import { dataText, type AssistantFacts } from "@/lib/shell/assistant";

import { STATUS_WORDS } from "./listModel";
import type { Form } from "./types";

/** The surface that loads the web form tools of the chat (the `crm-forms` pack). */
export const FORMS_SURFACE = "crm-forms";

/** The longest form name the chip shows. */
const CHIP_MAX = 40;

export function formsAssistantFacts(form: Pick<Form, "id" | "name" | "status"> | null): AssistantFacts {
  if (!form) return { label: "Forms", surface: FORMS_SURFACE, facts: ["They have the web forms of the CRM open."] };
  const name = form.name.replace(/\s+/g, " ").trim();
  return {
    label: name.length > CHIP_MAX ? `${name.slice(0, CHIP_MAX - 1)}…` : name,
    surface: FORMS_SURFACE,
    facts: [
      `They have the web form ${dataText(form.name)} open in its editor (form id: ${form.id}, ` +
        `status: ${STATUS_WORDS[form.status].toLowerCase()}). "This form" means it.`,
    ],
  };
}
