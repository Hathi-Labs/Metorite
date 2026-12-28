// The old and the new value of a record, in words: "Input price 1.2 to 1.4".
//
// 🔴 The Console records a change as two objects, `old` and `new`, which hold
// only the fields that changed (`audit.changes`). As plain detail they read as
// two JSON blobs, cut at 80 characters, so the new price could be off the end.
//
// ⚠️ Pure functions only. `changeWords.test.ts` is the fence.

import { marginPctOf } from "./priceRows";

/** A field of the Console, as a person calls it. Another one shows its own
 *  name with spaces. */
const FIELD: Record<string, string> = {
  balance: "Balance",
  cached_input_credits_per_1m: "Cached price",
  chain: "Models",
  context_window: "Context",
  credits_per_unit: "Price",
  current_period_end: "Renews",
  current_period_start: "Period start",
  effective_from: "Starts",
  inr_per_credit: "₹ per credit",
  input_credits_per_1m: "Input price",
  invocation: "Call type",
  label: "Name",
  margin_floor: "Warn below",
  margin_multiplier: "Profit goal",
  max_output: "Longest answer",
  output_credits_per_1m: "Output price",
  pricing_mode: "Charge",
  provider: "Paid by",
  quantity_purchased: "Seats",
  seats_by_plan: "Seats by plan",
  usd_to_inr: "₹ per dollar",
  vendor_cached_input_per_1m_usd: "Vendor cached, $",
  vendor_input_per_1m_usd: "Vendor input, $",
  vendor_output_per_1m_usd: "Vendor output, $",
};

const field = (name: string): string => {
  if (Object.hasOwn(FIELD, name)) return FIELD[name];
  const w = name.replace(/_/g, " ");
  return w.charAt(0).toUpperCase() + w.slice(1);
};

/** "1.400000" is "1.4". The zeros of the column are not on the screen. */
const trim = (v: string): string => (/^-?\d+\.\d+$/.test(v) ? v.replace(/0+$/, "").replace(/\.$/, "") : v);

function value(name: string, v: unknown): string {
  if (v === null || v === undefined || v === "") return "none";
  if (typeof v === "boolean") return v ? "yes" : "no";
  // 🔴 A model keeps its whole id. The same model of two vendors has one short
  // name, so a change of the vendor would read as no change.
  if (Array.isArray(v)) return v.length === 0 ? "none" : v.map(String).join(", ");
  if (typeof v === "object") return Object.entries(v).map(([k, x]) => `${k} ${value(k, x)}`).join(", ") || "none";
  // The drawer shows both as percents: a price of 2 times the cost keeps 50%.
  if (name === "margin_multiplier" && marginPctOf(String(v))) return `${marginPctOf(String(v))}%`;
  if (name === "margin_floor" && Number.isFinite(Number(v))) return `${Math.round(Number(v) * 100)}%`;
  return trim(String(v));
}

/** The most models of one "Refresh prices" that the row names. */
const NAMED = 3;

type Sides = { old: Record<string, unknown>; new: Record<string, unknown> };

const isRow = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** The two sides of a record, or null when it holds none. */
export function sidesOf(detail: Record<string, unknown>): Sides | null {
  return isRow(detail.old) && isRow(detail.new) ? { old: detail.old, new: detail.new } : null;
}

/** Each change, and the rest of the detail that the changes do not say. `show`
 *  writes a time in India. */
export function splitChange(
  detail: Record<string, unknown>,
  show: (v: unknown) => unknown = (v) => v,
): { said: string[]; rest: Record<string, unknown> } {
  const sides = sidesOf(detail);
  if (!sides) return { said: [], rest: detail };
  const names = Object.keys(sides.new);
  const rest = { ...detail };
  delete rest.old;
  delete rest.new;
  delete rest.changed;
  // The act sends the new value beside the change too. Once is enough.
  for (const name of names) delete rest[name];
  if (names.includes("status")) {
    delete rest.from;
    delete rest.to;
  }
  if (names.length === 0) return { said: ["Nothing changed"], rest };
  // "Refresh prices" records one object for each model, up to 50 of them.
  const models = names.filter((n) => !Object.hasOwn(FIELD, n) && (isRow(sides.new[n]) || isRow(sides.old[n])));
  const others = names.filter((n) => !models.includes(n));
  // The Console names 50 of them, and it counts the others.
  const all = models.length + (models.length > 0 ? Number(detail.more_changed) || 0 : 0);
  if (models.length > 0) delete rest.more_changed;
  const more = all - NAMED;
  const listed = `${models.slice(0, NAMED).join(", ")}${more > 0 ? ` and ${more} more` : ""}`;
  return {
    said: [
      ...(models.length > 0 ? [`Changed ${all} model${all === 1 ? "" : "s"}: ${listed}`] : []),
      ...others.map((n) => `${field(n)} ${value(n, show(sides.old[n]))} to ${value(n, show(sides.new[n]))}`),
    ],
    rest,
  };
}
