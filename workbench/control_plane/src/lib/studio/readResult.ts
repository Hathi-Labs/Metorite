/**
 * The rows of a screen read (task 5554, round 3).
 *
 * `door.read` gives an array of rows. A model often writes the shape of a write instead:
 * `const res = await door.read(...); if (!res.ok) ...; res.rows`. In round 3 two of two apps did that,
 * and both drew "Could not load" over good rows. So the array also answers `ok`, `rows`, `records`,
 * `data` and `message`. The extra keys are not enumerable: the value stays an array for `map`,
 * `Array.isArray`, spread and JSON.
 *
 * Pure: no React, no DOM.
 */
import type { Row } from "./dataDoor";

const EXTRA = ["ok", "rows", "records", "data", "message"] as const;

/** A copy of `rows` that also has `ok: true`, `rows`, `records` and `data` (itself), and `message: ""`. */
export function readResult(rows: readonly Row[]): Row[] {
  const out = rows.slice();
  const values: Record<(typeof EXTRA)[number], unknown> = { ok: true, rows: out, records: out, data: out, message: "" };
  for (const key of EXTRA) Object.defineProperty(out, key, { value: values[key], enumerable: false });
  return out;
}
