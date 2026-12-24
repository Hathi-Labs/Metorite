// IN-9b: the browser model makes the same card as connector_result_card.py.
import fs from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { resultCardView } from "./apiConnect";
import { connectResultCard } from "./connectResult";

type Want = { label: string; apps: string[]; templates: string[]; mira: string; build_offer: boolean };
const FILE = path.join(__dirname, "../../../../../../tests/fixtures/connector_result_card_cases.json");
const CASES: { name: string; provider: string; apps: string[]; templates: string[]; expect: Want | "null" }[] =
  JSON.parse(fs.readFileSync(FILE, "utf-8")).cases;

describe("the card matches the shared cases of the Python model", () => {
  it("reads the cases", () => expect(CASES.length).toBeGreaterThanOrEqual(8));
  for (const c of CASES) {
    it(c.name, () => {
      const card = connectResultCard(c.provider, { apps: c.apps, templates: c.templates });
      if (c.expect === "null") {
        expect(card).toBeNull();
        return;
      }
      expect(card).not.toBeNull();
      expect(card!.label).toBe(c.expect.label);
      expect(card!.works_now.apps).toEqual(c.expect.apps);
      expect(card!.templates).toEqual(c.expect.templates);
      expect(card!.works_now.mira).toBe(c.expect.mira);
      expect(card!.build_offer).toBe(c.expect.build_offer);
      expect(resultCardView(card!).lines.join(" ")).not.toContain("No app or chat tool");
    });
  }
});
