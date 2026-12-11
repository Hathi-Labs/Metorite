// ── The banners of a form that is in use (CRM-M10, FX-7 to FX-11, task 5567) ─
//
// A form keeps working when the CRM changes under it: the door stores each answer and picks a place for it
// (`public_form.py`). These lines tell the member what changed, and where to fix it. They read the saved form,
// never the edits on screen, because the saved form is what a visitor fills in.

import { isModuleTarget, placesOf, requiredIssues } from "./editorState";
import type { Form, FormsLists } from "./types";

export type FormBanner = { id: "target" | "fields" | "place" | "owner"; text: string };

const sameAddress = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

/** Who gets a new answer when nobody of the owner rule can (`public_form._Owner`): the maker, else a CRM admin. */
function fallbackName(form: Pick<Form, "created_by">, owners: FormsLists["owners"]): string {
  const maker = owners.find((o) => sameAddress(o.email, form.created_by ?? ""));
  return maker ? maker.name || maker.email : "a CRM admin";
}

/** The banners of a form that takes answers, or will again. A draft and a closed form have none. */
export function formBanners(
  form: Pick<Form, "status" | "target" | "fields" | "owner_rule" | "deal_pipeline_id" | "deal_stage_id" | "lead_pipeline_id" | "created_by">,
  lists: FormsLists,
): FormBanner[] {
  if (form.status !== "live" && form.status !== "paused") return [];
  const out: FormBanner[] = [];
  const target = lists.targets.find((t) => t.target_id === form.target);
  if (!target) {
    if (isModuleTarget(form.target)) out.push({ id: "target", text: "The module that this form sends answers to is gone. Pick another place." });
  } else {
    // FX-7 and FX-8. A name that the person has is a field of the person, and only the server knows it all, so only
    // the first place of a question counts here.
    const keys = new Set(target.fields.map((f) => f.field_key));
    const gone = form.fields.some((f) => f.maps_to && (f.maps_to.target_id !== form.target || !keys.has(placesOf(f.maps_to)[0])));
    const missing = requiredIssues(form, lists).length > 0;
    if (gone || missing) out.push({ id: "fields", text: "A field this form saves to changed. Fix the mapping." });
  }
  // FX-9. A lead form with no pipeline takes the default one, so that is no problem.
  if (form.target === "deal") {
    const pipeline = lists.pipelines.find((p) => p.id === form.deal_pipeline_id);
    const stage = pipeline?.stages.find((s) => s.id === form.deal_stage_id);
    if (!pipeline) out.push({ id: "place", text: "The pipeline for new deals is gone. Pick one." });
    else if (!stage) out.push({ id: "place", text: "The stage for new deals is gone. Pick one." });
  } else if (form.target === "lead" && form.lead_pipeline_id && lists.leadPipelines && !lists.leadPipelines.some((p) => p.id === form.lead_pipeline_id)) {
    out.push({ id: "place", text: "The pipeline for new leads is gone. Pick one." });
  }
  // FX-10 and FX-11. With one member of the turns left, that member gets the answers, so it is no problem.
  const rule = form.owner_rule;
  const named = rule.kind === "member" ? [rule.email] : rule.emails;
  if (named.length > 0 && !named.some((e) => lists.owners.some((o) => sameAddress(o.email, e)))) {
    const who = rule.kind === "member" ? "The owner of this form left." : "Each owner of this form left.";
    out.push({ id: "owner", text: `${who} New ${form.target === "deal" ? "deals" : form.target === "lead" ? "leads" : "records"} go to ${fallbackName(form, lists.owners)}.` });
  }
  return out;
}
