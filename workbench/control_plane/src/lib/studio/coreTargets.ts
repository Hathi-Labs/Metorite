/**
 * REL-R4a and REL-R4b (`ai_studio.md` §3.1). The closed lists of the core targets of a relation.
 *
 * They are the twins of `CORE_RELATION_TARGETS`, `CORE_CRM_TARGETS`, `CORE_TARGET_ALIASES` and
 * `SYSTEM_OBJECT_TARGETS` in `studio_fields.py`. Both sides hold their copy equal to
 * `tests/fixtures/studio_relation_target_cases.json`, and both run its cases.
 *
 * This module has no import. `blocks.ts` reads it for the words of a relation, and `draftProblems.ts`
 * reads it for the draft check and re-exports it. `draftProblems.ts` imports `blocks.ts`, so
 * `blocks.ts` must never import `draftProblems.ts`. Fence: `relationNames.test.ts`.
 */

/** The four CRM core targets. The door names their records (REL-R4a). */
export const CORE_CRM_TARGETS = ["crm.lead", "crm.contact", "crm.company", "crm.deal"] as const;

/** One CRM core target. */
export type CoreCrmTarget = (typeof CORE_CRM_TARGETS)[number];

/** The seven core targets: the four of the CRM, then the bare names of §3.1. */
export const CORE_RELATION_TARGETS: readonly string[] = [...CORE_CRM_TARGETS, "task", "project", "person"];

/** A read-time alias of a core target. An old draft that holds `crm.account` reads as a company. */
export const CORE_TARGET_ALIASES: Readonly<Record<string, string>> = { "crm.account": "crm.company" };

/** The objects of a system package (OPM-1). They are no core target, and the door gives them no name. */
export const SYSTEM_OBJECT_TARGETS: readonly string[] = ["crm.product"];

const CRM_SET: ReadonlySet<string> = new Set(CORE_CRM_TARGETS);

/**
 * The CRM core target that a relation target names, or null. The alias gives its target, so
 * `crm.account` gives `crm.company`. Each other dotted target gives null: `crm.product`, and a
 * held target such as `crm.organization`.
 */
export function crmTargetOf(to: unknown): CoreCrmTarget | null {
  if (typeof to !== "string") return null;
  const target = Object.hasOwn(CORE_TARGET_ALIASES, to) ? CORE_TARGET_ALIASES[to] : to;
  return CRM_SET.has(target) ? (target as CoreCrmTarget) : null;
}
