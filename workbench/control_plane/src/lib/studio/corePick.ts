/**
 * REL-R4b-2. The CRM search of a Studio relation to a CRM core target, apart from React.
 *
 * A relation to `crm.lead`, `crm.contact`, `crm.company` or `crm.deal` picks its record by name. The
 * alias `crm.account` picks a company. The search is the list search of the CRM (`?q=`), through
 * `api.listRecords` of `app/crm/lib/api.ts`. That file is the one way to call `/api/crm`, so this
 * module adds no `fetch`. The CRM router checks the kill switch, `feature:crm` and the access rule,
 * as the signed-in member. So the picker lists only the records that the CRM list gives to the member.
 *
 * A pick holds the CRM record id. The form saves it as `{ id }`, the value that the door of REL-R4a
 * names. `crm.product` and a held target are no CRM core target, so they get no search here.
 *
 * Fence: `corePick.test.ts`.
 */
import { CrmError, TRY_AGAIN, listRecords } from "@/app/crm/lib/api";
import { lookupValue } from "@/app/crm/lib/fieldLayout";
import type { EntitySlug } from "@/app/crm/lib/types";
import { type CoreCrmTarget, crmTargetOf } from "./coreTargets";

/** The hits of one CRM search. */
export const CORE_PICK_PAGE = 10;

/** The words of a CRM record with no name. It is the server word (`sources._title`). */
export const UNTITLED = "(untitled)";

/** The words of a CRM search that the CRM refused, for a 403 and a 404 alike. */
export const CRM_SEARCH_REFUSED = "You cannot search the CRM.";

/** True when two texts are the same id, with or without dashes and in any case. */
const sameId = (a: string, b: string): boolean =>
  a.replace(/-/g, "").toLowerCase() === b.replace(/-/g, "").toLowerCase();

/**
 * The name of one hit of a core search. An empty name reads "(untitled)", and never the id. A name
 * that only repeats the id of the record is no name, so it reads "(untitled)" too. The search of a
 * task, a person and a project (`relatedPick.ts`) uses the same rule.
 */
export function hitNameOf(raw: unknown, id: string): string {
  const name = typeof raw === "string" ? raw.trim() : "";
  return name && !sameId(name, id) ? name : UNTITLED;
}

/** The list of the CRM that each core target searches. A company is an organization of the CRM. */
export const CORE_ENTITY: Readonly<Record<CoreCrmTarget, EntitySlug>> = {
  "crm.lead": "leads",
  "crm.contact": "contacts",
  "crm.company": "organizations",
  "crm.deal": "deals",
};

/** What a pick names, for a screen reader. */
const CORE_LABEL: Readonly<Record<CoreCrmTarget, string>> = {
  "crm.lead": "Lead",
  "crm.contact": "Contact",
  "crm.company": "Company",
  "crm.deal": "Deal",
};

/** The pick target of a CRM core relation: the core target, its CRM list and its label. */
export interface CorePickTarget {
  core: CoreCrmTarget;
  entity: EntitySlug;
  label: string;
}

/** The pick target of a relation target, or null when it is no CRM core target. */
export function corePickTarget(to: unknown): CorePickTarget | null {
  const core = crmTargetOf(to);
  return core ? { core, entity: CORE_ENTITY[core], label: CORE_LABEL[core] } : null;
}

/**
 * The hits of one CRM search. `exclude` drops the records that the field holds already. A record
 * with no name reads "(untitled)" and never its id. A failed search throws, and `corePickFailed`
 * gives its words.
 */
export async function searchCore(
  target: CorePickTarget, query: string, exclude: readonly string[] = [],
): Promise<{ id: string; name: string }[]> {
  const page = await listRecords(target.entity, { q: query.trim(), page_size: CORE_PICK_PAGE });
  const skip = new Set(exclude);
  const out: { id: string; name: string }[] = [];
  for (const row of page.rows ?? []) {
    const hit = lookupValue(target.entity, row);
    if (!hit.id || skip.has(hit.id)) continue;
    out.push({ id: hit.id, name: hitNameOf(hit.name, hit.id) });
  }
  return out;
}

/**
 * The words of a failed CRM search. A 403 and a 404 give the same fixed words, so the member learns
 * nothing about the switch or the rule. Each other failure gives the fixed words of the CRM. The
 * message of the error never shows.
 */
export function corePickFailed(error: unknown): string {
  if (error instanceof CrmError && (error.status === 403 || error.status === 404)) return CRM_SEARCH_REFUSED;
  return TRY_AGAIN;
}
