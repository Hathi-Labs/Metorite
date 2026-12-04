/**
 * What the cards of CRM-U17b-2c decide when they save (`crm_platform.md`
 * §20.21). Pure. The specs are in `./saveUndo.ts`.
 */

import type { MappingCell } from "./convertMapping";
import { choiceOf, offersSetToAuto } from "./convertMapping";
import type { LayoutBody, StudioLayout } from "./fieldStudio";
import { restoreOrder } from "./saveUndo";
import { holdsOf, type SyncHealth } from "./syncHealth";

/** The choice that Undo puts back, or null when the route would refuse it. */
export function restorableChoice(cell: MappingCell): string | null {
  return offersSetToAuto(cell) ? null : choiceOf(cell);
}

/**
 * The holds that the card wrote, over the served health: `true` is held.
 * A `false` adds no entry to a key that has none: an entry, even a released
 * one, takes a large module out of "Needs you", and a failed Pause must not.
 */
export function withHeld(health: SyncHealth, held: Record<string, boolean>): SyncHealth {
  const keys = Object.keys(held);
  if (keys.length === 0) return health;
  const holds = { ...holdsOf(health) };
  for (const key of keys) {
    if (held[key] || holds[key]) holds[key] = { ...holds[key], held: held[key] };
  }
  return { ...health, holds };
}

/**
 * The order `wanted`, over the fields and sections that exist now. A field
 * whose wanted section is gone stays in the section that holds it now.
 */
export function restoreLayout(wanted: LayoutBody, current: LayoutBody): LayoutBody {
  const sections = restoreOrder(wanted.sections, current.sections);
  const was = new Map(wanted.fields.map((f) => [f.key, f.section_id]));
  const now = new Map(current.fields.map((f) => [f.key, f.section_id]));
  const keys = restoreOrder(
    wanted.fields.map((f) => f.key),
    current.fields.map((f) => f.key),
  );
  return {
    sections,
    fields: keys.map((key) => {
      const section = was.get(key);
      const known = section === null || (section !== undefined && sections.includes(section));
      return { key, section_id: known ? section! : now.get(key)! };
    }),
  };
}

/** The layout after the Restore of one field. It takes its stored place. */
export function restoredLayout(layout: StudioLayout, key: string): StudioLayout {
  const def = layout.retired.find((f) => f.key === key);
  if (!def) return layout;
  const back = { ...def, retired: false };
  const known = layout.groups.some((g) => g.section?.id === def.section_id);
  const section = known ? def.section_id : null;
  return {
    retired: layout.retired.filter((f) => f !== def),
    groups: layout.groups.map((g) => {
      if ((g.section?.id ?? null) !== section) return g;
      const after = g.fields.findIndex((f) => f.position > def.position);
      const at = after < 0 ? g.fields.length : after;
      return { ...g, fields: [...g.fields.slice(0, at), back, ...g.fields.slice(at)] };
    }),
  };
}

/** The layout after the Undo of a Restore. */
export function retiredLayout(layout: StudioLayout, key: string): StudioLayout {
  const def = layout.groups.flatMap((g) => g.fields).find((f) => f.key === key);
  if (!def) return layout;
  return {
    retired: [...layout.retired, { ...def, retired: true }],
    groups: layout.groups.map((g) => ({ ...g, fields: g.fields.filter((f) => f !== def) })),
  };
}
