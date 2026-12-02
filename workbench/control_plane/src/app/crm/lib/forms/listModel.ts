// ── The list of forms, as rows (CRM-FORMS-UI, task 4934) ───────────────────

import { accentForHue, type StatusAccent } from "@/lib/statusAccent";
import type { FormDef, FormStatus, FormsLists } from "./types";

export const STATUS_WORDS: Record<FormStatus, string> = { draft: "Draft", live: "Live", closed: "Closed" };

/** Draft is quiet, live is good and closed needs a look. Colours come from the one vocabulary. */
export function statusAccentOf(status: FormStatus): StatusAccent {
  return accentForHue(status === "live" ? "green" : status === "closed" ? "amber" : "gray");
}

/** "Leads" or "Deals · <pipeline> · <stage>". */
export function targetText(form: Pick<FormDef, "target">, lists: Pick<FormsLists, "pipelines"> | null): string {
  if (form.target.kind === "lead") return "Leads";
  const t = form.target;
  const pipeline = lists?.pipelines.find((p) => p.id === t.pipeline_id);
  const stage = pipeline?.stages.find((s) => s.id === t.stage_id);
  return ["Deals", pipeline?.name, stage?.name].filter(Boolean).join(" · ");
}

export type RowAction = "edit" | "embed" | "pause" | "close" | "reopen" | "delete";

/** The menu of one row: what a form in this state can do. */
export function rowActions(status: FormStatus): { id: RowAction; label: string }[] {
  const base: { id: RowAction; label: string }[] = [
    { id: "edit", label: "Edit" },
    { id: "embed", label: "Embed" },
  ];
  if (status === "live") base.push({ id: "pause", label: "Pause (back to draft)" }, { id: "close", label: "Close" });
  else if (status === "draft") base.push({ id: "reopen", label: "Go live" });
  else base.push({ id: "reopen", label: "Reopen as live" });
  base.push({ id: "delete", label: "Delete" });
  return base;
}

export function submissionsText(n: number): string {
  return new Intl.NumberFormat("en-US").format(n);
}

export function updatedText(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" });
}

/**
 * Does a click inside a row open the form? Not when it lands on a link, a button, a menu or a field:
 * those do their own work. The row menu is portalled, and its clicks still bubble to the row in React.
 */
export function rowOpensOnClick(target: { closest: (selector: string) => unknown } | null): boolean {
  return !target || !target.closest("a, button, input, select, textarea, [role='menu'], [role='menuitem']");
}
