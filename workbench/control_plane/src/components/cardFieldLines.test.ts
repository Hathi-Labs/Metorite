/**
 * WS-AP AP-9c (task 4658), P1-2: the choices on the `ask_person` card ran
 * together ("Warm white with brass flecks Sage green Charcoal, large chips").
 * A list of the `words` kind now draws each phrase on its own line.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

import CardFieldValue from "@/components/CardFieldValue";
import { CARD_FIELDS, fieldSpec } from "@/lib/cardFields";

const draw = (value: string, key: string) => {
  const spec = fieldSpec(key);
  return renderToStaticMarkup(createElement(CardFieldValue, { value, kind: spec.kind, many: spec.many }));
};

/** The text of each line in a `data-card-lines` box. */
const lines = (html: string) => {
  const box = /<span[^>]*data-card-lines=""[^>]*>([\s\S]*)<\/span>$/.exec(html.replace(/<\/span>\s*$/, ""));
  if (!box) return [];
  return [...box[1].matchAll(/<span class="block[^"]*">([\s\S]*?)<\/span>(?=<span class="block|<\/span>|$)/g)].map(
    (m) => m[1].replace(/<[^>]*>/g, ""),
  );
};

describe("P1-2: each choice of an ask on its own line", () => {
  const OPTIONS = "«Warm white with brass flecks», «Sage green», «Charcoal, large chips»";

  // Mutation caught: the `words` branch removed from `Side`, so the three
  // phrases sit in one wrapping row with no mark between them.
  it("draws the three choices as three lines, and keeps the comma inside a choice", () => {
    expect(fieldSpec("options")).toMatchObject({ kind: "words", many: true });
    const html = draw(OPTIONS, "options");
    expect(html).toContain('data-card-lines=""');
    expect(lines(html)).toEqual(["Warm white with brass flecks", "Sage green", "Charcoal, large chips"]);
  });

  it("leaves one value of the words kind as one run of text", () => {
    const html = draw("«at_risk»", "health");
    expect(html).not.toContain("data-card-lines");
    expect(html).toContain("At risk");
  });

  it("does not stack a list of chips", () => {
    expect(draw("«ops», «design»", "tags")).not.toContain("data-card-lines");
    expect(draw("«a@x.test», «b@x.test»", "assignees")).not.toContain("data-card-lines");
  });

  // Only `options` is a list of the words kind today. A new one stacks too.
  it("names each list of the words kind", () => {
    const lists = Object.entries(CARD_FIELDS)
      .filter(([, s]) => s.kind === "words" && s.many)
      .map(([k]) => k);
    expect(lists).toEqual(["options"]);
  });
});
