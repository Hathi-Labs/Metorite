// The rate card in words — what a customer is billed, said so an operator can
// check it against the contract.
//
// 🔴 **The failure this exists to prevent.** An operator reading "0.4 per 1k"
// when the card actually charges 0.4 per MINUTE would sign off on a price
// forty times wrong, and nothing downstream would catch it — both numbers are
// real, they just belong to different columns.
//
// ⚠️ **The type is `ModelRate` from `contract.ts`, not a second shape.** This
// file used to carry a snake_case `RateRow` mirroring the Console's JSON. The
// mapping happens once in `read.ts` now, so everything downstream speaks one
// language.

import type { ModelRate, TierRate } from "./contract";
import { formatRate } from "./format";

export type { ModelRate };

/** Singular form of a unit, for "0.4 per minute" rather than "per minutes". */
export function singular(unit: string): string {
  if (unit.endsWith("ies")) return `${unit.slice(0, -3)}y`;
  if (unit.endsWith("s")) return unit.slice(0, -1);
  return unit;
}

