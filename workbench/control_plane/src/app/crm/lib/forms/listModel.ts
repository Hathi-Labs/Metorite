// ── The list of forms, as rows (CRM-FORMS-UI, task 4934) ───────────────────

import { accentForHue, type StatusAccent } from "@/lib/statusAccent";
import { GONE_PLACE, isModuleTarget } from "./editorState";
import type { FormStatus, FormSummary, FormTargetDef } from "./types";

export const STATUS_WORDS: Record<FormStatus, string> = { draft: "Draft", live: "Live", paused: "Paused", closed: "Closed" };

const STATUS_HUES = { draft: "gray", live: "green", paused: "amber", closed: "red" } as const;

/** Draft is quiet, live is good, paused waits and closed is final. Colours come from the one vocabulary. */
export function statusAccentOf(status: FormStatus): StatusAccent {
  return accentForHue(STATUS_HUES[status]);
}

const TARGET_WORDS: Record<string, string> = { lead: "Leads", deal: "Deals" };

/** "Leads", "Deals", or the label of another registered target. */
export function targetText(form: Pick<FormSummary, "target">, targets: readonly FormTargetDef[] = []): string {
  const label = TARGET_WORDS[form.target] ?? targets.find((t) => t.target_id === form.target)?.label;
  return label ?? (isModuleTarget(form.target) ? GONE_PLACE : form.target);
}

export type RowAction = "edit" | "embed" | "duplicate" | "publish" | "pause" | "close" | "delete";

/**
 * The menu of one row: what a form in this state can do. A form never goes back
 * to draft, a closed form cannot open again, and only a draft or a closed form
 * can be deleted. With the start box on (`studio`, WF-3a), each form can also be copied.
 */
export function rowActions(status: FormStatus, studio = false): { id: RowAction; label: string }[] {
  const out = rowsOf(status);
  if (!studio) return out;
  const copy = { id: "duplicate", label: "Duplicate" } as const;
  return [out[0], copy, ...out.slice(1)];
}

function rowsOf(status: FormStatus): { id: RowAction; label: string }[] {
  const edit = { id: "edit", label: "Edit" } as const;
  const embed = { id: "embed", label: "Share" } as const;
  const close = { id: "close", label: "Close" } as const;
  const del = { id: "delete", label: "Delete" } as const;
  if (status === "draft") return [edit, { id: "publish", label: "Publish" }, del];
  if (status === "live") return [edit, embed, { id: "pause", label: "Pause" }, close];
  if (status === "paused") return [edit, embed, { id: "publish", label: "Resume" }, close];
  return [edit, del];
}

export const NOT_CONNECTED = "Not connected yet";

/**
 * The small line under the name of a live form (CRM-M10-UX-5): the website that loaded it last. A form
 * with no website and no answer says so. One with answers says nothing, because its link or its QR code works.
 */
export function seenText(form: Pick<FormSummary, "status" | "seen_host" | "submissions_total">): string {
  if (form.status !== "live") return "";
  return form.seen_host || (form.submissions_total === 0 ? NOT_CONNECTED : "");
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
