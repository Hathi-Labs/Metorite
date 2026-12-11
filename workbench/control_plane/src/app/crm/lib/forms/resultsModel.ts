// ── The Results tab, as plain functions (CRM-M10-UX-2, tasks 5012 and 5892) ─
//
// The route gives each stored answer as `outcome`, `tag`, `page_url`, `record` and
// `answers` (by field key). Everything a visitor typed is outside data. This file
// only turns it into text. No function here makes HTML.

import { accentForHue, type StatusAccent } from "@/lib/statusAccent";
import { dayText, rangeDays } from "../funnel";
import type { FormRange } from "../urlState";
import { isModuleTarget, placesOf } from "./editorState";
import type { Form, FormField, FormTestResult, FormsLists, Submission } from "./types";

type OutcomeLook = { label: string; hue: "gray" | "green" | "blue" | "amber" | "red" };

/** The real `outcome` values of `crm_form_submissions`, in the words of the spec ("Submission statuses"). */
const OUTCOMES: Record<string, OutcomeLook> = {
  created: { label: "Created", hue: "green" },
  linked: { label: "Linked to existing", hue: "blue" },
  duplicate: { label: "Duplicate", hue: "gray" },
  spam: { label: "Blocked as spam", hue: "gray" },
  retrying: { label: "Retrying", hue: "amber" },
  failed: { label: "Failed", hue: "red" },
  needs_fix: { label: "Needs a fix", hue: "amber" },
};

export function outcomeLabel(outcome: string): string {
  return OUTCOMES[outcome]?.label ?? "Other";
}

export function outcomeAccent(outcome: string): StatusAccent {
  return accentForHue(OUTCOMES[outcome]?.hue ?? "gray");
}

/** What a stored answer says about a kind of record: the word for the link. */
const RECORD_WORDS: Record<string, { word: string; tab: string; param: string }> = {
  lead: { word: "lead", tab: "leads", param: "lead" },
  deal: { word: "deal", tab: "deals", param: "deal" },
  contact: { word: "contact", tab: "contacts", param: "contact" },
};

/** The link to the record that an answer made, or null for a kind that has no page. */
export function recordLink(record: Submission["record"]): { href: string; label: string } | null {
  if (!record) return null;
  if (isModuleTarget(record.kind)) {
    // A record of a module that the company made opens over the list of the module (WF-2c).
    const module = encodeURIComponent(record.kind);
    return { href: `/crm?tab=module&module=${module}&mrec=${module}:${encodeURIComponent(record.id)}`, label: "Open record" };
  }
  const known = RECORD_WORDS[record.kind];
  if (!known) return null;
  return { href: `/crm?tab=${known.tab}&${known.param}=${encodeURIComponent(record.id)}`, label: `Open ${known.word}` };
}

/** One value as text. A visitor wrote it, so it is never HTML. */
export function valueText(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return String(value);
  if (Array.isArray(value) && value.every((v) => typeof v === "string")) return value.join(", ");
  return JSON.stringify(value);
}

const NAME_KEYS = ["first_name", "last_name", "contact.first_name", "contact.last_name", "lead_name", "name"];

/** Who sent it: the name from the mapped name fields, else the email, else a plain line. */
export function whoOf(fields: readonly FormField[], answers: Record<string, unknown> | undefined): string {
  const given = answers ?? {};
  const by = (keys: string[]) =>
    keys
      .map((k) => fields.find((f) => placesOf(f.maps_to).includes(k)))
      .filter((f): f is FormField => !!f)
      .map((f) => valueText(given[f.key]).trim())
      .filter(Boolean)
      .join(" ");
  const name = by(NAME_KEYS.slice(0, 4)) || by(["module.name"]);
  if (name) return name;
  const email = fields.find((f) => f.type === "email" && valueText(given[f.key]).trim());
  if (email) return valueText(given[email.key]).trim();
  return "No name given";
}

export type AnswerRow = { key: string; label: string; value: string; removed: boolean };

export const REMOVED_LABEL = "Removed";

/** Every answer with its question. A key with no question now is "Removed" (FX-14). Questions come first, in the form order. */
export function answerRows(fields: readonly FormField[], answers: Record<string, unknown> | undefined): AnswerRow[] {
  const given = answers ?? {};
  const known = new Set(fields.map((f) => f.key));
  const rows: AnswerRow[] = fields
    .filter((f) => Object.prototype.hasOwnProperty.call(given, f.key))
    .map((f) => ({ key: f.key, label: f.label, value: valueText(given[f.key]), removed: false }));
  for (const key of Object.keys(given)) {
    if (!known.has(key)) rows.push({ key, label: REMOVED_LABEL, value: valueText(given[key]), removed: true });
  }
  return rows;
}

/** A page address as text: host and path, with no scheme. A bad address is shown as it came. */
export function pageText(url: string | null | undefined): string {
  if (!url) return "";
  try {
    const u = new URL(url);
    return `${u.host}${u.pathname === "/" ? "" : u.pathname}`;
  } catch {
    return url;
  }
}

export function whenText(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

/** True for an answer from more than a day ago. */
export const isDayOld = (at: string, now = Date.now()): boolean => now - Date.parse(at) > 24 * 60 * 60 * 1000;

/** What "Try again" did with a failed answer (UX-1b2). A failed one says that it failed again. */
export function retryWords(out: Pick<Submission, "outcome" | "record">): { worked: boolean; text: string } {
  const link = recordLink(out.record);
  const made = link ? link.label.replace(/^Open /, "") : "record";
  switch (out.outcome) {
    case "failed":
      return { worked: false, text: "It failed again. Check where this form sends its answers, then try again, or tell support." };
    case "created":
      return { worked: true, text: `It worked. Your CRM has a new ${made}.` };
    case "linked":
      return { worked: true, text: `It worked. The answer is on a ${made} that you already have.` };
    case "duplicate":
      return { worked: true, text: "It worked. The same answer was there already, so it made no new record." };
    case "needs_fix":
      return { worked: true, text: out.record ? `Your CRM has a new ${made}, with only part of the answer. It needs a fix.` : "It made no record. It needs a fix." };
    default:
      return { worked: true, text: `It ended as "${outcomeLabel(out.outcome)}".` };
  }
}

// ── The range of dates (task 6103) ──────────────────────────────────────────
//
// A day is a day in UTC, as each day of a form is on the server (the daily cap
// and the bell). The server counts from the first instant of the first day.

export const RESULT_RANGES: ReadonlyArray<{ value: FormRange; label: string }> = [
  { value: "all", label: "All time" },
  { value: "7", label: "Last 7 days" },
  { value: "30", label: "Last 30 days" },
  { value: "90", label: "Last 90 days" },
];

/** The first day of a range, as `YYYY-MM-DD` in UTC. Empty for all time. */
export function sinceOf(range: FormRange, now: Date = new Date()): string {
  return rangeDays(range, now, "UTC").from;
}

/** What the range counts, in plain words. All time needs none. */
export function rangeNote(range: FormRange, now: Date = new Date()): string {
  if (range === "all") return "";
  return `Since ${dayText(sinceOf(range, now))}, with days in UTC. A deal counts by the day of its answer, also when it was won later.`;
}

/** The line of a range with no answer. */
export function rangeEmpty(range: FormRange, failed = false): string {
  return `No ${failed ? "failed " : ""}answers in the last ${range} days.`;
}

// ── The test ────────────────────────────────────────────────────────────────

const DOOR_LINES: Record<string, string> = {
  draft: "The form is a draft, so visitors cannot send answers yet.",
  paused: "The form is paused, so visitors cannot send answers now.",
  full_today: "The form reached its limit for today, so visitors cannot send answers until tomorrow.",
  door_off: "Public forms are off for your company, so visitors cannot send answers yet.",
};

const MATCH_OWNER = "match_owner";

/**
 * What a real answer would do, in plain words. One sentence for the record, one
 * for the task, and a line for the door and the mail. It always ends with
 * "Nothing was saved."
 */
export function testWords(result: FormTestResult, form: Pick<Form, "target" | "deal_pipeline_id" | "deal_stage_id" | "lead_pipeline_id">, lists: Partial<FormsLists> = {}): string[] {
  const module = isModuleTarget(form.target);
  const kind = module ? "record" : result.record_kind === "deal" ? "deal" : "lead";
  const values = result.record?.values ?? {};
  const person = valueText(values.lead_name ?? values.name).trim() || [values.first_name, values.last_name].map(valueText).filter(Boolean).join(" ");
  const forWho = person ? `, for ${person}` : "";
  const ownerName = (email: string) => lists.owners?.find((o) => o.email.toLowerCase() === email.toLowerCase())?.name || email;
  const place = result.place;
  let where = "";
  if (place) {
    if (place.pipeline) where = ` in ${place.pipeline}${kind !== "lead" && place.stage ? `, at ${place.stage}` : ""}`;
  } else if (module) {
    where = "";
  } else if (kind === "deal") {
    const pipeline = lists.pipelines?.find((p) => p.id === form.deal_pipeline_id);
    const stage = pipeline?.stages.find((s) => s.id === form.deal_stage_id);
    if (pipeline) where = ` in ${pipeline.name}${stage ? `, at ${stage.name}` : ""}`;
  } else {
    const pipeline = lists.leadPipelines?.find((p) => p.id === form.lead_pipeline_id);
    if (pipeline) where = ` in ${pipeline.name}`;
  }
  const lines: string[] = [];
  switch (result.outcome) {
    case "created":
      lines.push(`It would make a ${kind}${where}${forWho}.`);
      break;
    case "needs_fix":
      if (module && result.record_kind !== form.target) {
        // The module is gone, or it is there and the CRM has no room for one more record.
        const there = lists.targets?.some((t) => t.target_id === form.target) ?? false;
        lines.push(
          `${there ? "The CRM has no room for one more record" : "The module that this form sends answers to is gone"}, so it would make no record. The answer would wait in Results, marked "Needs a fix".${result.record_kind === "contact" ? " The person would be a contact." : ""} ${there ? "Delete records that you do not use." : "Pick another place in the form editor."}`,
        );
        break;
      }
      if (place?.gone) {
        lines.push(`It would make a ${kind}${where}${forWho}, marked "Needs a fix". The place that the form names for this answer is gone. Pick another one in the form editor.`);
        break;
      }
      lines.push(`It would make a ${kind}${where}${forWho}, with only part of the answers. A field this form saves to has changed. Fix the mapping in the form editor.`);
      break;
    case "linked":
      lines.push(
        result.record
          ? `It would make a ${kind}${where}${forWho}. The person is already in your CRM.`
          : "It would add a note to a lead that you already have. It would make no new lead.",
      );
      break;
    case "duplicate":
      lines.push("It would count as a duplicate of an answer sent in the last 10 minutes. It would make no new record.");
      break;
    case "retrying":
    case "failed":
      lines.push("It would not make a record. It would be stored, and tried again later.");
      break;
    default:
      lines.push(`It would end as "${outcomeLabel(result.outcome)}".`);
  }
  if (place?.choice) lines.push(`The answer "${place.choice}" picked this place.`);
  else if (place?.other && !place.gone) lines.push('No rule fits this answer, so it goes to "Anything else".');
  if (result.task_to === MATCH_OWNER) lines.push("It would give a task to the owner of the person it matched.");
  else if (result.task_to) lines.push(`It would give a task to ${ownerName(result.task_to)}.`);
  if (result.mail_on) lines.push("The thank-you mail is on for this form. The test sent none.");
  const door = DOOR_LINES[result.door];
  if (door) lines.push(door);
  lines.push("Nothing was saved.");
  return lines;
}
