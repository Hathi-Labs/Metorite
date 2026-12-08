/**
 * Money and number text for a screen (STU-CF-R1, task 5554). One formatter for the kit, built on
 * `numberFormat.mjs`, so the lakh and the crore read the same in a tile, a table and a chart.
 *
 * The store keeps money as `{ minor, currency }`: whole minor units (paise, cents) and a code. A
 * screen that prints it raw shows JSON. `formatMoney` takes that shape, or a plain number in major
 * units (rupees), and `StatTile` and `DataTable` call it for a money value by themselves.
 *
 * ⚠️ Pure. No React import: `kit.test.tsx` reads it with no DOM.
 */
import { compactNumber, groupedNumber, numberSystem } from "@/lib/numberFormat.mjs";
import { minorDigits } from "@/lib/studio/fieldCheck";

export type KitNumberSystem = "indian" | "international";

/** The money shape of the data store. */
export interface MoneyValue {
  minor: number;
  currency: string;
}

export interface FormatOptions {
  /** `indian` (lakh, crore) is the default. */
  system?: KitNumberSystem;
  /** `auto` (default) shortens from a lakh (Indian) or a million (international) up. `false` never shortens. `true` always does. */
  compact?: boolean | "auto";
  /** The currency of a plain number. Default INR. A money value brings its own. */
  currency?: string;
}

/** The first size, in major units, that `auto` shortens. */
const AUTO_FROM: Record<KitNumberSystem, number> = { indian: 1e5, international: 1e6 };

export function isMoney(value: unknown): value is MoneyValue {
  return (
    !!value && typeof value === "object" && !Array.isArray(value) &&
    typeof (value as MoneyValue).minor === "number" && Number.isFinite((value as MoneyValue).minor) &&
    typeof (value as MoneyValue).currency === "string"
  );
}

function symbolOf(currency: string): string {
  try {
    const part = new Intl.NumberFormat("en-IN", { style: "currency", currency, currencyDisplay: "narrowSymbol" })
      .formatToParts(0).find((p) => p.type === "currency");
    return part?.value ?? currency;
  } catch {
    return currency;
  }
}

function shorten(abs: number, system: KitNumberSystem, compact: boolean | "auto" | undefined): boolean {
  if (compact === true) return true;
  if (compact === false) return false;
  return abs >= AUTO_FROM[system];
}

function toNumber(value: unknown): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value === "string" && value.trim() !== "") {
    const n = Number(value.replace(/,/g, ""));
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

/**
 * A number with the grouping of its system: 12,34,567 (Indian) or 1,234,567. From a lakh up it
 * shortens by default: 12.3 L, 1.2 Cr. A value that is no number comes back as an empty string.
 */
export function formatNumber(value: unknown, opts: FormatOptions = {}): string {
  const n = toNumber(value);
  if (n === null) return "";
  const system = numberSystem(opts.system);
  if (shorten(Math.abs(n), system, opts.compact)) return compactNumber(n, system);
  const whole = Number.isInteger(n);
  return groupedNumber(n, system, whole ? 0 : 2);
}

/**
 * Money with its sign: ₹12,500 or ₹1.25 L. `value` is the money shape of the store
 * (`{ minor, currency }`) or a number in major units. A value that is neither comes back as an
 * empty string, so a blank cell stays blank.
 */
export function formatMoney(value: unknown, options: FormatOptions | string = {}): string {
  // A text is a currency: formatMoney(1250, "INR").
  const opts: FormatOptions = typeof options === "string" ? { currency: options } : options ?? {};
  let major: number;
  let currency = opts.currency ?? "INR";
  if (isMoney(value)) {
    currency = value.currency;
    major = value.minor / 10 ** minorDigits(value.currency);
  } else {
    const n = toNumber(value);
    if (n === null) return "";
    major = n;
  }
  const body = formatNumber(Math.abs(major), opts);
  const text = `${symbolOf(currency)}${body}`;
  return major < 0 && body !== "0" ? `-${text}` : text;
}
