/**
 * BRAIN-8b-2 (`ai_studio_rows/BRAIN-8b-2.md`). The columns that a table view may show of a core list: the CRM records
 * and the project tasks.
 *
 * It is the ONE list of the page, and the twin of `STUDIO_LIST_COLUMNS` of `acb_common/app_manifests/__init__.py`. Fence:
 * `tests/unit/test_studio_core_reads.py`, which reads this literal. No custom field and no raw id is here. A row of the
 * CRM holds both, so the cells come from this list and never from the keys of the row.
 */
import type { CellKind } from "@/lib/dataGridLayout";
import { displayValue } from "./blocks";
import type { Row } from "./dataDoor";
import { minorDigits } from "./fieldCheck";

export type CoreColumnKind =
  | "text" | "person" | "money" | "number" | "percent" | "date" | "datetime" | "tags" | "stage";

/** A key of the row, the words of its header, and how it draws. */
export type CoreColumn = readonly [key: string, label: string, kind: CoreColumnKind];

export const CORE_COLUMNS: Readonly<Record<string, readonly CoreColumn[]>> = {
  "crm.list_leads": [
    ["lead_name", "Lead", "text"],
    ["status_name", "Status", "text"],
    ["organization_name", "Organization", "text"],
    ["email", "Email", "text"],
    ["phone", "Phone", "text"],
    ["lead_source", "Source", "text"],
    ["owner_email", "Owner", "person"],
    ["last_activity_at", "Last activity", "datetime"],
    ["created_at", "Created", "datetime"],
  ],
  "crm.list_deals": [
    ["name", "Deal", "text"],
    ["status_name", "Stage", "text"],
    ["organization_name", "Organization", "text"],
    ["amount", "Amount", "money"],
    ["probability", "Probability", "percent"],
    ["expected_close_date", "Expected close", "date"],
    ["next_step", "Next step", "text"],
    ["owner_email", "Owner", "person"],
    ["last_activity_at", "Last activity", "datetime"],
    ["created_at", "Created", "datetime"],
  ],
  "crm.list_contacts": [
    ["first_name", "First name", "text"],
    ["last_name", "Last name", "text"],
    ["title", "Job title", "text"],
    ["email", "Email", "text"],
    ["phone", "Phone", "text"],
    ["owner_email", "Owner", "person"],
    ["last_activity_at", "Last activity", "datetime"],
    ["created_at", "Created", "datetime"],
  ],
  "crm.list_organizations": [
    ["name", "Organization", "text"],
    ["industry", "Industry", "text"],
    ["phone", "Phone", "text"],
    ["email", "Email", "text"],
    ["owner_email", "Owner", "person"],
    ["last_activity_at", "Last activity", "datetime"],
    ["created_at", "Created", "datetime"],
  ],
  "projects.list_tasks": [
    ["task_number", "Number", "number"],
    ["title", "Task", "text"],
    ["status_category", "Status", "stage"],
    ["start_date", "Start", "date"],
    ["due_at", "Due", "datetime"],
    ["completed_at", "Completed", "datetime"],
    ["estimate_mins", "Estimate (minutes)", "number"],
    ["tags", "Tags", "tags"],
    ["created_at", "Created", "datetime"],
  ],
};

/** What each core list holds, for the Views tab and the empty state. */
export const CORE_LIST_WORDS: Readonly<Record<string, string>> = {
  "crm.list_leads": "CRM leads",
  "crm.list_deals": "CRM deals",
  "crm.list_contacts": "CRM contacts",
  "crm.list_organizations": "CRM organizations",
  "projects.list_tasks": "project tasks",
};

/** The rows of one page of the table. The door takes at most 50. */
export const CORE_TABLE_PAGE = 25;

/** The core list that the source action of a view names, or null. The first action of an id wins, as at the door. */
export function coreListOf(
  view: { source?: { action?: string | null } | null }, actions: readonly { id: string; uses: string }[],
): string | null {
  const id = view.source?.action;
  const uses = id ? actions.find((a) => a.id === id)?.uses : undefined;
  return uses && Object.hasOwn(CORE_COLUMNS, uses) ? uses : null;
}

/** The known columns that a view names, in its order, each once. None gives an empty list, and never every key. */
export function coreColumnsOf(uses: string, names: readonly string[] | null | undefined): CoreColumn[] {
  const known = CORE_COLUMNS[uses] ?? [];
  return [...new Set(names ?? [])].flatMap((k) => known.filter((c) => c[0] === k));
}

/** The kind of the grid cell of a column. */
export function coreCellKind(kind: CoreColumnKind): CellKind {
  return kind === "person" ? "person" : kind === "stage" ? "category" : "text";
}

const asText = (v: unknown): string => (typeof v === "string" ? v.trim() : "");

/** The words of one cell. A value of another shape gives an empty cell, and never raw JSON. */
export function coreCell([key, , kind]: CoreColumn, row: Row): string | string[] {
  const v = row[key];
  if (v === null || v === undefined) return "";
  switch (kind) {
    case "money": {
      // The CRM answers major units, and the currency is a column of the same row.
      if (typeof v !== "number" || !Number.isFinite(v)) return "";
      const currency = asText(row.currency).toUpperCase() || "INR";
      return displayValue({ key, type: "money" }, { minor: Math.round(v * 10 ** minorDigits(currency)), currency });
    }
    case "number":
      return typeof v === "number" ? (key === "task_number" ? String(v) : displayValue({ key, type: "number" }, v)) : "";
    case "percent":
      return typeof v === "number" ? `${v}%` : "";
    case "date":
    case "datetime":
      return displayValue({ key, type: kind }, v);
    case "tags":
      return Array.isArray(v) ? v.filter((t) => typeof t === "string").join(", ") : "";
    default:
      return asText(v);
  }
}

export interface CorePage {
  /** "Rows 26 to 50 of 90", or null for a page with no row. */
  words: string | null;
  hasNext: boolean;
}

/** The range and the end of a page. With no total, a page with fewer rows than its size is the last one. */
export function corePageFacts(page: number, rows: number, total: number | null | undefined): CorePage {
  const start = (page - 1) * CORE_TABLE_PAGE;
  const known = typeof total === "number" && Number.isFinite(total) && total >= start + rows ? total : null;
  return {
    words: rows === 0 ? null : `Rows ${start + 1} to ${start + rows}${known === null ? "" : ` of ${known}`}`,
    hasNext: rows > 0 && (known === null ? rows >= CORE_TABLE_PAGE : start + CORE_TABLE_PAGE < known),
  };
}
