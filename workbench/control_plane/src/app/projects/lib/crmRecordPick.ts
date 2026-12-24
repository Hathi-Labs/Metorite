/**
 * The search of "Link a CRM record" on a task (CRX 8a, task 6141).
 *
 * One box searches the leads, the deals, the contacts and the companies. The
 * search is `searchCore`, the CRM search of a Studio relation, so there is one way
 * to find a CRM record by name. Fence: `taskLinks.test.ts`.
 */

import { recordHref } from "@/app/crm/lib/recordTasks";
import type { EntitySlug } from "@/app/crm/lib/types";
import type { SearchHit } from "@/components/ui/SearchPicker";
import { CORE_ENTITY, searchCore, type CorePickTarget } from "@/lib/studio/corePick";

/** The four kinds, in the order the list shows them. */
export const PICK_TARGETS: readonly CorePickTarget[] = (
  [
    ["crm.deal", "Deal"],
    ["crm.lead", "Lead"],
    ["crm.contact", "Contact"],
    ["crm.company", "Company"],
  ] as const
).map(([core, label]) => ({ core, entity: CORE_ENTITY[core], label }));

/** The most hits of one kind. */
export const PICK_EACH = 5;

/** The hits of one search. A kind that fails drops out, and a search with no answer fails. */
export async function searchRecords(query: string): Promise<SearchHit[]> {
  const got = await Promise.allSettled(PICK_TARGETS.map((target) => searchCore(target, query)));
  if (got.every((answer) => answer.status === "rejected")) throw (got[0] as PromiseRejectedResult).reason;
  return got.flatMap((answer, i) =>
    answer.status === "fulfilled"
      ? answer.value.slice(0, PICK_EACH).map((hit) => ({
          id: `${PICK_TARGETS[i].entity}:${hit.id}`,
          name: hit.name,
          hint: PICK_TARGETS[i].label,
        }))
      : [],
  );
}

/** The link of a hit, which the gateway reads as a CRM record. */
export function hitHref(hitId: string): string {
  const at = hitId.indexOf(":");
  return recordHref(hitId.slice(0, at) as EntitySlug, hitId.slice(at + 1));
}
