import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, it } from "vitest";

import { sumText } from "./quotes";

/** The same file binds the PDF: `tests/unit/test_crm_quote_document.py` (task 7296). */
const { currencies, cases } = JSON.parse(
  readFileSync(fileURLToPath(new URL("../../../../../../tests/fixtures/crm_quote_money_cases.json", import.meta.url)), "utf-8"),
) as { currencies: string[]; cases: [string, string][] };

it.each(currencies)("the screen groups an amount in %s as the PDF does", (currency) => {
  for (const [amount, figures] of cases) {
    // The screen leaves out the decimals of a whole amount, and the PDF prints them.
    const said = sumText(amount, currency).replace(/[^\d.,]/g, "");
    expect([amount, said]).toEqual([amount, figures.replace(/\.00$/, "")]);
  }
});
