/** The words, the discount and the calls of the quotes of a deal (CRX 10g-2, task 7295). */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it, vi } from "vitest";

import { INDIA_STATE_CODES, INDIA_STATES } from "./places";
import { dayText, discountBp, discountText, movedLines, newPress, ONLY_OPTIONAL, printed, quoteCurrency, rowLine, STATE_OPTIONS, stateWords, sumText, taxLabel, taxWhy, withLine, type Quote, type TaxReason } from "./quotes";

describe("the discount", () => {
  it.each([
    ["", 0], ["0", 0], ["7.5", 750], ["7.35", 735], ["7.05", 705], [" 12 % ", 1200], ["100", 10_000], ["100.00", 10_000],
  ])("reads %j as %i basis points", (typed, bp) => expect(discountBp(typed)).toBe(bp));

  it.each(["100.01", "-5", "7.555", "7,5", "1e1", "abc", "."])("refuses %j", (typed) => expect(discountBp(typed)).toBeNull());

  it("gives each stored discount back as it was", () => {
    for (let bp = 0; bp <= 10_000; bp++) expect(discountBp(discountText(bp))).toBe(bp);
    expect([discountText(750), discountText(705), discountText(1200)]).toEqual(["7.5", "7.05", "12"]);
  });
});

describe("a press of Make a quote", () => {
  it("has a new key, the local day, and no valid-until key", () => {
    const late = new Date(2027, 2, 10, 23, 59);
    const [a, b] = [newPress("INR", late), newPress("INR", late)];
    expect(a.idem_key).not.toBe(b.idem_key);
    expect(a.quote_date).toBe("2027-03-10");
    expect(newPress("INR", new Date(2027, 2, 11, 0, 1)).quote_date).toBe("2027-03-11");
    expect(Object.keys(a).sort()).toEqual(["currency", "idem_key", "quote_date"]);
  });

  // The runner can be in UTC, where the local day and the UTC day never differ. So the test sets the zone.
  it.each([["Asia/Kolkata", new Date(Date.UTC(2027, 2, 10, 18, 31)), "2027-03-11"], ["America/Los_Angeles", new Date(Date.UTC(2027, 2, 11, 7, 59)), "2027-03-10"]])(
    "takes the day of the member and not the UTC day, in %s",
    (zone, now, day) => {
      vi.stubEnv("TZ", zone);
      try {
        expect(now.toISOString().slice(0, 10)).not.toBe(day);
        expect(newPress("INR", now).quote_date).toBe(day);
      } finally {
        vi.unstubAllEnvs();
      }
    },
  );

  it("takes the currency of the deal, or INR", () => {
    expect(quoteCurrency({ currency: " usd " })).toBe("USD");
    expect([quoteCurrency({ currency: null }), quoteCurrency({}), quoteCurrency(null)]).toEqual(["INR", "INR", "INR"]);
  });
});

it("draws a day with no move of the time zone, and a sum with its paise", () => {
  expect(dayText("2027-03-10")).toBe("10 Mar 2027");
  expect(rowLine({ quote_date: "2027-03-10", valid_until: null })).toBe("10 Mar 2027");
  expect(rowLine({ quote_date: "2027-03-10", valid_until: "2027-04-09" })).toBe("10 Mar 2027 · Valid until 9 Apr 2027");
  expect(sumText("3470.14", "INR")).toContain("3,470.14");
  expect(sumText(null, "INR")).toBe("");
});

it("offers each state by its code", () => {
  expect(INDIA_STATE_CODES).toHaveLength(INDIA_STATES.length);
  expect(STATE_OPTIONS.find((o) => o.value === "MH")?.label).toBe("Maharashtra");
});

/**
 * The money rule: the browser never works out a sum. So no file of the quotes reads a price, an
 * amount or a subtotal into arithmetic. `Number(` of a sum stands in `sumText` only.
 */
it("never works out a sum", () => {
  const dir = join(__dirname, "..");
  for (const file of ["lib/quotes.ts", "lib/quoteStore.ts", "lib/useDealQuotes.ts", "components/RecordQuotes.tsx", "components/QuoteEditor.tsx"]) {
    const src = readFileSync(join(dir, file), "utf-8").replace(/\/\*[^]*?\*\/|\/\/.*$/gm, "");
    expect(src, file).not.toMatch(/\.reduce\(|parseFloat|toFixed|Math\.round|(?:amount|subtotal|price|qty)\s*[*+/]|[*+/]\s*\w*\.?(?:amount|subtotal|price|qty)\b/);
    expect([...src.matchAll(/Number\(([^)]*)\)/g)].map((m) => m[1]).filter((x) => /amount|price|subtotal|qty/.test(x)), file).toEqual(
      file === "lib/quotes.ts" ? ["amount"] : [],
    );
  }
});

describe("why a quote has no tax sum", () => {
  const NONE = { name: "", address: "", state_code: "", pin: "", gstin: "" };
  const line = (hsn_sac: string | null) => ({ kind: "item", hsn_sac }) as Quote["lines"][number];
  const quote = (reason: TaxReason | null, more: Partial<Quote> = {}) =>
    ({ tax: { off: false, reason, place_state: null, rows: [], amount: null, total: null }, state: "priced", bill_to: NONE, ship_to: NONE, lines: [line("8485")], ...more }) as Quote;

  it("has words for each reason of the gateway", () => {
    const code = readFileSync(join(process.cwd(), "../../apps/services/gateway/gateway/routes/crm/quote_tax.py"), "utf8");
    const names = code.match(/^REASONS = \(([^)]+)\)/m)![1].split(",").map((n) => n.trim());
    const reasons = names.map((n) => code.match(new RegExp(`^${n} = "(\\w+)"`, "m"))![1]);
    expect(reasons).toHaveLength(8);
    const said = reasons.map((r) => taxWhy(quote(r as TaxReason)));
    expect(said.every((w) => w.length > 10)).toBe(true);
    expect(new Set(said).size).toBe(8);
  });

  it("names the cause of no place, the worst one first", () => {
    const south = { ...NONE, state_code: "KA" };
    expect(taxWhy(quote("no_place"))).toContain("no state of the buyer");
    expect(taxWhy(quote("no_place", { bill_to: south, lines: [line("8485"), line(null)] }))).toContain("no HSN code");
    expect(taxWhy(quote("no_place", { bill_to: south, lines: [line(null), line("998713")] }))).toContain("is a service");
    expect(taxWhy(quote("no_place", { bill_to: south, ship_to: { ...south, state_code: "MH" } }))).toContain("do not settle");
  });

  it("never names an optional product as the cause", () => {
    const extra = (hsn_sac: string | null) => ({ kind: "item", hsn_sac, optional: true }) as Quote["lines"][number];
    expect(taxWhy(quote("no_place", { lines: [line("8485"), extra("998713"), extra(null)] }))).toContain("no state of the buyer");
  });

  it("says nothing with a sum, with no tax, with no product, and for a reason of a later gateway", () => {
    expect(taxWhy(quote(null))).toBe("");
    expect(taxWhy({ ...quote(null), tax: undefined })).toBe("");
    expect(taxWhy(quote("needs_price", { state: "empty", lines: [] }))).toBe("");
    expect(taxWhy(quote("new_reason" as TaxReason))).toBe("");
  });

  it("tells nobody to change a quote that does not change", () => {
    expect(taxWhy(quote("no_rate"))).toContain("save");
    expect(taxWhy(quote("no_rate"), true)).toBe("A product has no GST rate.");
  });

  it("names a tax with its rate and its value", () => {
    expect(taxLabel({ name: "CGST", rate: "0.125", value: "4720.64", amount: "5.90" }, "INR")).toMatch(/^CGST 0\.125% on .*4,720\.64$/);
  });
});

describe("the optional products", () => {
  const item = (name: string, optional?: boolean) => ({ kind: "item", name, optional });
  const text = (kind: string, name: string) => ({ kind, name });
  const names = (lines: { name: string }[]) => lines.map((l) => l.name);

  it("stand apart, and a section of optional products only goes with them in the PDF", () => {
    const lines = [item("A", true), text("section", "Machines"), item("B"), item("C", true), text("section", "Extras"), item("D", true), text("note", "N"), text("section", "More"), item("E"), item("F", true), text("section", "Empty")];
    expect([names(printed(lines).counted), names(printed(lines).optional)]).toEqual([["Machines", "B", "More", "E", "Empty"], ["A", "C", "F", "Extras", "D", "N"]]);
  });

  /** Every list of five lines: an optional one is in lower case, and a section has a star. */
  const all = (() => {
    const kinds = [(n: number) => item("ABCDE"[n]), (n: number) => item("abcde"[n], true), (n: number) => text("section", `*${n}`), (n: number) => text("note", `n${n}`)];
    return Array.from({ length: 4 ** 5 }, (_, n) => Array.from({ length: 5 }, (_, at) => kinds[Math.floor(n / 4 ** at) % 4](at)));
  })();
  type L = (typeof all)[number][number];
  const names2 = (lines: L[] | null) => lines && [names(printed(lines).counted).join(" "), names(printed(lines).optional).join(" ")];
  /** The heading over each optional product in the PDF. */
  const heads = (lines: L[]) => {
    let head = "";
    return Object.fromEntries(printed(lines).optional.flatMap((l) => (l.kind === "section" ? ((head = l.name), []) : l.kind === "item" ? [[l.name, head]] : [])));
  };

  it("moves one place in the part that the member sees, and back", () => {
    for (const lines of all) {
      for (const line of lines) {
        for (const step of [1, -1] as const) {
          const counts = printed(lines).counted.includes(line);
          const own = counts ? printed(lines).counted : printed(lines).optional;
          const after = movedLines(lines, line, step);
          const of = `${names(lines)}: ${line.name} ${step}`;
          if (counts) {
            // Only the first line and the last one of the part cannot go on.
            expect(after === null, of).toBe(own[own.indexOf(line) + step] === undefined);
            continue;
          }
          if (!after) continue;
          expect(new Set(after), of).toEqual(new Set(lines));
          // A move in the optional part changes no heading and nothing of the other part.
          expect(heads(after), of).toEqual(heads(lines));
          expect(names(printed(after).counted), of).toEqual(names(printed(lines).counted));
          expect(names(printed(after).optional), of).not.toEqual(names(printed(lines).optional));
          expect(names2(movedLines(after, line, step === 1 ? -1 : 1)), of).toEqual(names2(lines));
        }
      }
    }
  });

  it("a move of a line that counts puts no optional product under another heading", () => {
    for (const lines of all) {
      for (const line of printed(lines).counted) {
        const after = movedLines(lines, line, 1);
        if (!after) continue;
        const of = `${names(lines)}: ${line.name}`;
        const [before, now] = [heads(lines), heads(after)];
        // A section that loses its last line that counts takes its own optional products along.
        for (const [name, head] of Object.entries(now)) {
          if (head !== before[name]) expect(names(lines).indexOf(head), of).toBeLessThan(names(lines).indexOf(name));
        }
      }
    }
  });

  it("a new line goes into no section of optional products", () => {
    for (const lines of all) {
      const made = item("New");
      const after = printed(withLine(lines, made));
      expect(names(after.counted)).toEqual([...names(printed(lines).counted), "New"]);
      expect(names(after.optional)).toEqual(names(printed(lines).optional));
    }
  });

  it("give words of their own to a quote with no other product", () => {
    expect(stateWords({ state: "empty", optional_count: 1 })).toBe(ONLY_OPTIONAL);
    expect([stateWords({ state: "empty", optional_count: 0 }), stateWords({ state: "empty" }), stateWords({ state: "priced", optional_count: 1 })]).toEqual(["No products yet", "No products yet", "Priced"]);
  });
});
