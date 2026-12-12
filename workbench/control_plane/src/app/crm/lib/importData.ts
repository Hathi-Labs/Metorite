/**
 * The import of a CSV or an Excel file (CRX 6a, task 2735, crm_complete.md §12).
 *
 * The words and the calls of Settings → Import data. The server owns the plan:
 * which column goes to which field, what each row makes, and why a row is left
 * out. This file draws no rule of its own.
 */

import { invalidate } from "@/lib/dataCache";
import { filenameFromDisposition, saveCsv } from "@/lib/export";

import { CrmError, call } from "./api";

export const IMPORT_ENTITIES = ["leads", "contacts", "organizations"] as const;
export type ImportEntity = (typeof IMPORT_ENTITIES)[number];

export function isImportEntity(value: unknown): value is ImportEntity {
  return (IMPORT_ENTITIES as readonly unknown[]).includes(value);
}

export type ImportQuestion = {
  kind: "dates" | "numbers";
  examples: string[];
  answer: string | null;
  /** `file`: a value of the file decided it. `you`: the admin did. */
  by: string | null;
};

export type ImportRow = {
  n: number;
  outcome: "new" | "match" | "bad";
  name: string;
  why?: string | null;
  cells: string[];
};

export type ImportPlan = {
  fields: { key: string; label: string }[];
  columns: { heading: string; field: string | null; samples: string[] }[];
  questions: ImportQuestion[];
  shown: string[];
  preview: ImportRow[];
  /** The currencies that the numbers of the file name. */
  currencies: string[];
  counts: Record<string, number>;
  matches: ImportRow[];
  problems: ImportRow[];
  before?: string | null;
  blocked?: string | null;
};

export type ImportRun = {
  id: string;
  entity: ImportEntity;
  file_name: string;
  state: "draft" | "running" | "done" | "undone";
  paused: boolean;
  sheet?: string | null;
  sheets: string[];
  on_match: "skip" | "update";
  /** The tag of each record that it adds or updates (CRX 6e). */
  tag_id?: string | null;
  total: number;
  done: number;
  counts: Record<string, number>;
  created_by: string;
  created_at: string;
  change_id?: string | null;
  /** The Undo works now. It ends 30 days after the import. */
  can_undo?: boolean;
  /** The rows of a file stay for 30 days. Without them a report is empty. */
  has_rows?: boolean;
  /** How the text was read. Excel: none. */
  encoding?: string | null;
  plan?: ImportPlan | null;
};

export type ImportPatch = {
  mapping?: (string | null)[];
  date_order?: string;
  number_style?: string;
  on_match?: "skip" | "update";
  /** The tag of each record. Empty for none. */
  tag_id?: string;
};

// ── The calls ──────────────────────────────────────────────────────────────

const one = (id: string) => `/imports/${encodeURIComponent(id)}`;

export async function listImports(): Promise<ImportRun[]> {
  return (await call<{ imports: ImportRun[] }>("/imports")).imports;
}

export function getImport(id: string): Promise<ImportRun> {
  return call<ImportRun>(one(id));
}

/** The bytes of the file. The proxy passes them on as they are. */
export function uploadImport(entity: ImportEntity, file: File, sheet?: string): Promise<ImportRun> {
  const query = new URLSearchParams({ entity, name: file.name.slice(-200) });
  if (sheet) query.set("sheet", sheet);
  return call<ImportRun>(`/imports?${query}`, {
    method: "POST",
    body: file,
    headers: { "Content-Type": "application/octet-stream" },
  });
}

export function patchImport(id: string, body: ImportPatch): Promise<ImportRun> {
  return call<ImportRun>(one(id), { method: "PATCH", body: JSON.stringify(body) });
}

export function removeImport(id: string): Promise<void> {
  return call<void>(one(id), { method: "DELETE" });
}

export function startImport(id: string): Promise<ImportRun> {
  return call<ImportRun>(`${one(id)}/start`, { method: "POST" });
}

export function stopImport(id: string): Promise<ImportRun> {
  return call<ImportRun>(`${one(id)}/stop`, { method: "POST" });
}

/** Take back what the import made, with the one Undo of the Change history. */
export function undoImport(run: ImportRun): Promise<ImportRun> {
  return call<ImportRun>(`${one(run.id)}/undo`, { method: "POST" });
}

/** An import that ended changed the lists, the board and the counts. */
export function wakeCrm(): void {
  invalidate("crm:");
}

/** The rows that were left out, with the reason. As bytes, so the BOM stays. */
export async function downloadReport(id: string): Promise<void> {
  const res = await fetch(`/api/crm${one(id)}/report.csv`);
  if (!res.ok) throw new CrmError("The download did not work. Try again.", res.status);
  saveCsv(
    await res.blob(),
    filenameFromDisposition(res.headers.get("content-disposition"), "import-report.csv"),
  );
}

// ── The words ──────────────────────────────────────────────────────────────

export const IMPORT_TITLE = "Import data";
export const IMPORT_NOTE =
  "Add leads, people or companies from a CSV or an Excel file. Check the rows before they come in. One Undo takes the import back, for 30 days.";
export const FILE_LIMITS = "CSV or XLSX, up to 20 MB, 10,000 rows and 200 columns.";
export const FILE_TYPES = ".csv,.tsv,.txt,.xlsx";
export const MAX_FILE_BYTES = 20 * 1024 * 1024;
export const TOO_LARGE = "This file is larger than 20 MB. Split it, and import each part.";
export const LEAVE_OUT = "Leave out";
export const QUIET_NOTE = "No mail goes out, and no automation starts.";

const NOUNS: Record<ImportEntity, [string, string]> = {
  leads: ["lead", "leads"],
  contacts: ["person", "people"],
  organizations: ["company", "companies"],
};

/** A draft that holds a tag, while the CRM has no tags. */
export const NO_TAGS = "Your CRM has no tags now, so this import adds no tag.";

export const ENTITY_CHOICES = [
  { value: "leads", label: "Leads" },
  { value: "contacts", label: "People" },
  { value: "organizations", label: "Companies" },
];

export function numberText(n: number): string {
  return n.toLocaleString("en-US");
}

/** "1 lead", "1,200 people". */
export function countText(n: number, entity: ImportEntity): string {
  return `${numberText(n)} ${NOUNS[entity][n === 1 ? 0 : 1]}`;
}

function rows(n: number): string {
  return `${numberText(n)} ${n === 1 ? "row" : "rows"}`;
}

export function notedText(n: number): string {
  return `${rows(n)} will come in with a note, such as an owner that is not a member.`;
}

/** The button that starts it: "Import 12 leads", and the updates when there are some. */
export function startLabel(run: ImportRun): string {
  const fresh = run.plan?.counts.new ?? 0;
  const matched = run.plan?.counts.match ?? 0;
  if (run.on_match === "update" && matched > 0) {
    return fresh > 0
      ? `Import ${countText(fresh, run.entity)}, update up to ${numberText(matched)}`
      : `Update up to ${countText(matched, run.entity)}`;
  }
  return `Import ${countText(fresh, run.entity)}`;
}

/** The three numbers of a plan, in the order that the card draws them. */
export function planCounts(plan: ImportPlan): { key: string; label: string; n: number }[] {
  return [
    { key: "new", label: "New", n: plan.counts.new ?? 0 },
    { key: "match", label: "Duplicates", n: plan.counts.match ?? 0 },
    { key: "bad", label: "With a problem", n: plan.counts.bad ?? 0 },
  ];
}

/** What an import that ended did. */
export function resultText(run: ImportRun): string {
  const c = run.counts;
  if (run.state === "undone") {
    const parts = [`${countText(c.out ?? 0, run.entity)} taken out`];
    // A person can bring a company, so the count can hold both.
    if (run.entity === "contacts") parts[0] = `${numberText(c.out ?? 0)} records taken out`;
    if (c.back) parts.push(`${numberText(c.back)} put back`);
    if (c.kept) parts.push(`${numberText(c.kept)} kept, because somebody worked on them`);
    return `${parts.join(", ")}.`;
  }
  const parts = [`${countText(c.made ?? 0, run.entity)} added`];
  if (c.changed) parts.push(`${numberText(c.changed)} updated`);
  if (c.skipped) parts.push(`${numberText(c.skipped)} duplicates skipped`);
  if (c.bad) parts.push(`${rows(c.bad)} with a problem`);
  return `${parts.join(", ")}.`;
}

const NAMES: Record<ImportEntity, string> = {
  leads: "Leads",
  contacts: "People",
  organizations: "Companies",
};

export function entityName(entity: ImportEntity): string {
  return NAMES[entity];
}

/** "402 rows · Leads", and how the text was read when that is not the usual way. */
export function fileText(run: ImportRun): string {
  const parts = [rows(run.total), entityName(run.entity)];
  if (run.encoding === "cp1252") parts.push("read as Windows text");
  else if (run.encoding === "utf-16") parts.push("read as Unicode text (UTF-16)");
  return parts.join(" · ");
}

export function currencyText(marks: readonly string[]): string {
  return `This file has amounts in ${marks.join(" and ")}. The CRM keeps the number only.`;
}

/** Which rows the download holds. */
export function reportLabel(run: ImportRun): string {
  if (run.state === "draft") return "Download the rows to check";
  if (run.counts.bad || run.counts.skipped) return "Download the rows left out";
  return "Download the rows to check";
}

/** The list that holds what the import made. */
export function listHref(entity: ImportEntity): string {
  return `/crm?tab=${entity}`;
}

/** "Dec 11, 2026, 10:42 · by asha@x.test": what tells two imports of one file apart. */
export function whenText(run: ImportRun): string {
  const at = new Date(run.created_at).toLocaleString("en-US", {
    day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit",
  });
  return `${at} · by ${run.created_by}`;
}

/** Has an import rows to look at? Then the download helps. */
export function hasReport(run: ImportRun): boolean {
  if (run.state !== "draft" && !run.has_rows) return false;
  const c = run.state === "draft" ? (run.plan?.counts ?? {}) : run.counts;
  return ["match", "skipped", "bad", "noted"].some((key) => (c[key] ?? 0) > 0);
}

export function progressText(run: ImportRun): string {
  return `${numberText(run.done)} of ${rows(run.total)}`;
}

export function questionText(q: ImportQuestion): string {
  const shown = q.examples.map((e) => `“${e}”`).join(", ");
  return q.kind === "dates"
    ? `How does your file write a date, such as ${shown}?`
    : `How does your file write a number, such as ${shown}?`;
}

export function questionChoices(q: ImportQuestion): { value: string; label: string }[] {
  return q.kind === "dates"
    ? [
        { value: "dmy", label: "Day first (31/12/2026)" },
        { value: "mdy", label: "Month first (12/31/2026)" },
      ]
    : [
        { value: "point", label: "1,234.50" },
        { value: "comma", label: "1.234,50" },
      ];
}

/** The change that an answer sends. */
export function answerPatch(q: ImportQuestion, value: string): ImportPatch {
  return q.kind === "dates" ? { date_order: value } : { number_style: value };
}

/** The map with one column changed. A field has one column, so the other one lets go. */
export function mapWith(plan: ImportPlan, column: number, field: string): (string | null)[] {
  return plan.columns.map((c, i) => {
    if (i === column) return field || null;
    return field && c.field === field ? null : c.field;
  });
}

/** The import to open by itself: one that runs, else the newest draft. */
export function unfinished(runs: readonly ImportRun[]): ImportRun | null {
  return runs.find((r) => r.state === "running") ?? runs.find((r) => r.state === "draft") ?? null;
}

export function stateText(run: ImportRun): string {
  if (run.state === "draft") return "Not started";
  if (run.state === "running") return run.paused ? "Paused" : "Running";
  return run.state === "undone" ? "Undone" : "Done";
}
