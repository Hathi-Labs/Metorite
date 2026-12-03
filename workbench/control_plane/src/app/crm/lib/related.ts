// ── The related lists of a record page (WS-53 CRM-Q3) ─────────────────────
//
// Spec crm_platform.md section 18.4: a company shows its contacts and deals, a
// contact shows its deals, and a deal shows its contacts with their roles. The
// deal's contacts come from `deal_contacts` and stay in `FieldsPanel`, with the
// primary star and the detach verb.
//
// Since CRM-UI-4 each list has a "View all" link to the CRM list of the same
// records, and a "Last touched" line.
//
// Pure, so the sections and their row words have tests without a browser.

import { relativeTime } from "@/lib/taskCard";

import { money } from "./format";
import type { EntitySlug } from "./types";
import { DEFAULT_VIEW, type CrmView, type LinkedParam } from "./urlState";

type Row = Record<string, unknown>;

/** The rows of the open record's related lists. */
export type RelatedLists = {
  /** Contacts of an open company. */
  contacts: Row[];
  /** Deals of an open company, or of an open contact. */
  deals: Row[];
  /** The whole count behind each page. Zero until a read answers. */
  contactsTotal: number;
  dealsTotal: number;
  /** The read failed. The section says so and offers a retry. */
  failed: boolean;
};

/** Rows asked for in each related list. */
export const RELATED_PAGE = 50;

export const NO_RELATED: RelatedLists = {
  contacts: [],
  deals: [],
  contactsTotal: 0,
  dealsTotal: 0,
  failed: false,
};

export type RelatedSection = {
  title: string;
  /** The collection a row opens in. */
  entity: EntitySlug;
  rows: Row[];
  /** The whole count, which can pass the rows shown. */
  total: number;
  empty: string;
  name: (row: Row) => string;
  detail: (row: Row) => string;
};

const text = (value: unknown): string =>
  typeof value === "string" ? value.trim() : "";

export function contactName(row: Row): string {
  return [text(row.first_name), text(row.last_name)].filter(Boolean).join(" ") || "Unnamed contact";
}

function contactDetail(row: Row): string {
  return text(row.title) || text(row.email) || "";
}

function dealName(row: Row): string {
  return text(row.name) || "Untitled deal";
}

function dealDetail(row: Row): string {
  const amount = typeof row.amount === "number" ? money(row.amount, text(row.currency) || "INR") : "";
  return [text(row.organization_name), amount].filter(Boolean).join(" · ");
}

/**
 * The sections a record page draws under its fields.
 *
 * A deal has none here: its contacts are the People section of `FieldsPanel`.
 * A lead has none: it has no company link until it converts.
 */
export function relatedSections(entity: EntitySlug, related: RelatedLists): RelatedSection[] {
  if (entity === "organizations") {
    return [
      {
        title: "Contacts",
        entity: "contacts",
        rows: related.contacts,
        total: related.contactsTotal,
        empty: "No contacts at this company.",
        name: contactName,
        detail: contactDetail,
      },
      {
        title: "Deals",
        entity: "deals",
        rows: related.deals,
        total: related.dealsTotal,
        empty: "No deals with this company.",
        name: dealName,
        detail: dealDetail,
      },
    ];
  }
  if (entity === "contacts") {
    return [
      {
        title: "Deals",
        entity: "deals",
        rows: related.deals,
        total: related.dealsTotal,
        empty: "This contact is on no deal.",
        name: dealName,
        detail: dealDetail,
      },
    ];
  }
  return [];
}

/**
 * The relation filter behind each related list: the page of the record, then
 * the list. The related read (`lib/store.ts` `loadRelated`) sends the same
 * one. A pair that is absent has no filter on the list route. The contacts of
 * a deal are such a pair, so they get no "View all". Fence:
 * `components/crmUI4.test.ts`.
 */
const LIST_FILTER: Partial<Record<EntitySlug, Partial<Record<EntitySlug, LinkedParam>>>> = {
  organizations: { contacts: "company_id", deals: "company_id" },
  contacts: { deals: "contact_id" },
};

/**
 * The CRM list that holds exactly the records of one related list (CRM-UI-4),
 * or null when no list can. It starts from the default view, so no search,
 * owner, saved view or pipeline of the screen before narrows it.
 */
export function relatedListView(from: EntitySlug, id: string, to: EntitySlug): CrmView | null {
  const filter = LIST_FILTER[from]?.[to];
  if (!filter || !id) return null;
  return { ...DEFAULT_VIEW, tab: to, layout: "list", linked: { [filter]: id } };
}

/**
 * "Last touched 3d ago": the newest activity of a whole related list, or null
 * when no record has one. The list route orders by `last_activity_at`, newest
 * first, with the empty ones last. So the first row holds the newest of every
 * page, not of this page only.
 */
export function lastTouchedLine(rows: readonly Row[], now: number = Date.now()): string | null {
  const when = relativeTime(text(rows[0]?.last_activity_at), now);
  return when ? `Last touched ${when}` : null;
}

/** "Showing 50 of 73" when the page is short of the whole, else null. */
export function showingLine(section: Pick<RelatedSection, "rows" | "total">): string | null {
  return section.total > section.rows.length
    ? `Showing ${section.rows.length} of ${section.total}`
    : null;
}
