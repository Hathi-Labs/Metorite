// ── The banners of a form that is in use (CRM-M10, FX-7 to FX-11, task 5567) ─
//
// A form keeps working when the CRM changes under it: the door stores each answer and picks a place for it
// (`public_form.py`). These lines tell the member what changed, and where to fix it. They read the saved form,
// never the edits on screen, because the saved form is what a visitor fills in.

import { isModuleTarget, missingFields, modelOf, openStages, placesOf } from "./editorState";
import { routingIssues } from "./routing";
import type { Form, FormsLists } from "./types";

export type FormBanner = {
  id: "target" | "fields" | "required" | "place" | "rules" | "owner";
  /** The part of the editor that fixes it. */
  part: "target" | "fields" | "owner";
  /** What is wrong, and what to do. Only a CRM admin changes a form in use. */
  what: string;
  fix: string;
};

export const ASK_ADMIN = "Ask a CRM admin.";
/** The words of the link to each part of the editor. */
export const PART_WORDS: Record<FormBanner["part"], string> = { target: "Go to where answers go", fields: "Go to the questions", owner: "Go to the owner" };
export const bannerText = (b: FormBanner, canFix: boolean): string => `${b.what} ${canFix ? b.fix : ASK_ADMIN}`;

/** `"A"`, `"A" and "B"`, or `"A", "B" and 2 more`. */
function names(all: string[]): string {
  const q = [...new Set(all)].map((n) => `"${n}"`);
  if (q.length > 3) return `${q.slice(0, 2).join(", ")} and ${q.length - 2} more`;
  return q.length < 2 ? (q[0] ?? "") : `${q.slice(0, -1).join(", ")} and ${q[q.length - 1]}`;
}

const sameAddress = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

/** Who gets a new answer when nobody of the owner rule can (`public_form._Owner`): the maker, else a CRM admin. */
function fallbackName(form: Pick<Form, "created_by">, owners: FormsLists["owners"]): string {
  const maker = owners.find((o) => sameAddress(o.email, form.created_by ?? ""));
  return maker ? maker.name || maker.email : "a CRM admin";
}

/** The banners of a form that takes answers, or will again. A draft and a closed form have none. */
export function formBanners(form: Form, lists: FormsLists): FormBanner[] {
  if (form.status !== "live" && form.status !== "paused") return [];
  const out: FormBanner[] = [];
  const add = (id: FormBanner["id"], part: FormBanner["part"], what: string, fix: string) => out.push({ id, part, what, fix });
  const target = lists.targets.find((t) => t.target_id === form.target);
  if (!target) {
    if (isModuleTarget(form.target)) add("target", "target", "The module that this form sends answers to is gone.", "Pick another place.");
  } else {
    // FX-7. A name that the person has is a field of the person, and only the server knows it all, so only the first
    // place of a question counts here.
    const keys = new Set(target.fields.map((f) => f.field_key));
    const gone = form.fields
      .filter((f) => f.maps_to && (f.maps_to.target_id !== form.target || !keys.has(placesOf(f.maps_to)[0])))
      .map((f) => f.label.trim() || "A question");
    if (new Set(gone).size === 1) add("fields", "fields", `The question ${names(gone)} saves to a CRM field that is gone.`, "Pick another field for it.");
    else if (gone.length > 0) add("fields", "fields", `The questions ${names(gone)} save to CRM fields that are gone.`, "Pick another field for each.");
    // FX-8.
    const need = missingFields(form, lists);
    if (need.length > 0) add("required", "fields", `The CRM now needs ${names(need)}, and no required question asks for it.`, "Add one.");
  }
  // FX-9. A lead form with no pipeline takes the default one, so that is no problem.
  if (form.target === "deal") {
    const pipeline = lists.pipelines.find((p) => p.id === form.deal_pipeline_id);
    const stage = pipeline?.stages.find((s) => s.id === form.deal_stage_id);
    if (!pipeline) add("place", "target", "The pipeline for new deals is gone.", "Pick one.");
    else if (!stage) add("place", "target", "The stage for new deals is gone.", "Pick one.");
    else if (!openStages(pipeline).some((s) => s.id === stage.id)) add("place", "target", "New deals start in a won or lost stage.", "Pick an open stage.");
  } else if (form.target === "lead" && form.lead_pipeline_id && lists.leadPipelines && !lists.leadPipelines.some((p) => p.id === form.lead_pipeline_id)) {
    add("place", "target", "The pipeline for new leads is gone.", "Pick one.");
  }
  // The rules of "Depends on an answer" (WF-2b).
  const rules = routingIssues(modelOf(form), lists);
  const choices = [...new Set(rules.flatMap((r) => (r.choice === undefined ? [] : [r.choice])))];
  if (choices.length > 0) add("rules", "target", `${choices.length === 1 ? "The rule" : "The rules"} for ${names(choices)} ${choices.length === 1 ? "does" : "do"} not work any more.`, "Pick again.");
  else if (rules.length > 0) add("rules", "target", "The question that picks the pipeline does not work any more.", "Pick again.");
  // FX-10 and FX-11. With one member of the turns left, that member gets the answers, so it is no problem.
  const rule = form.owner_rule;
  const named = rule.kind === "member" ? [rule.email] : rule.emails;
  if (named.length > 0 && !named.some((e) => lists.owners.some((o) => sameAddress(o.email, e)))) {
    const who = rule.kind === "member" ? "The owner of this form left." : "Each owner of this form left.";
    const things = form.target === "deal" ? "deals" : form.target === "lead" ? "leads" : "records";
    add("owner", "owner", `${who} New ${things} go to ${fallbackName(form, lists.owners)}.`, "Pick another owner.");
  }
  return out;
}
