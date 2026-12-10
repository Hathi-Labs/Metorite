import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { blankPart, startLanding } from "../../lib/forms/landing";
import type { Landing } from "../../lib/forms/types";
import { OWNERS, PIPELINES, seedForms, TARGETS } from "../../lib/forms/__fixtures__/formsStub";
import FormEditor from "./FormEditor";
import LandingCard, { FULL_LINE, LANDING_OFF_LINE } from "./LandingCard";

const html = (el: React.ReactElement) => renderToStaticMarkup(el);
const noop = () => {};
const card = (landing: Landing | null) => html(createElement(LandingCard, { landing, onChange: noop }));

describe("the Page card", () => {
  it("is one quiet line and a button while off", () => {
    const out = card(null);
    expect(out).toContain(LANDING_OFF_LINE);
    expect(out).toContain("Make a landing page");
    expect(out).not.toContain("Add a part");
  });
  it("lists the parts in order with the controls of each", () => {
    const out = card({ parts: [blankPart("points"), { kind: "form" }] } as Landing);
    expect(out.indexOf("Key points")).toBeLessThan(out.indexOf("The form"));
    for (const w of ["Move Key points down", "Edit Key points", "Remove Key points", "Move The form up", "Edit The form", "Add a part"]) expect(out).toContain(w);
    expect(out).not.toContain("Remove The form");
  });
  it("offers only the kinds that fit", () => {
    const out = card(startLanding());
    expect(out).toContain("Questions");
    expect(card({ parts: Array.from({ length: 8 }, (_, i) => (i === 0 ? { kind: "form" } : blankPart("text"))) } as Landing)).toContain(FULL_LINE);
  });
});

describe("the Page card in the editor", () => {
  const props = { lists: { pipelines: PIPELINES, owners: OWNERS, targets: TARGETS }, tab: "edit" as const, onTab: noop, onSave: async () => seedForms()[0], onStatus: async () => seedForms()[0], onReload: async () => seedForms()[0], onRotate: async () => seedForms()[0], onBack: noop };
  it("is absent when the flag is off, and there when it is on", () => {
    const form = seedForms()[0];
    expect(html(createElement(FormEditor, { ...props, form }))).not.toContain("data-forms-landing");
    expect(html(createElement(FormEditor, { ...props, form, landingOn: true }))).toContain("data-forms-landing");
  });
});

describe("the Page card keeps focus and keys (review of LP-2)", () => {
  const src = readFileSync(new URL("./LandingCard.tsx", import.meta.url), "utf-8");
  it("keys a row by a stable id, never by its place", () => {
    expect(src).toContain("<li key={id}");
    expect(src).not.toMatch(/<li key=\{i\}/);
  });
  it("moves the focus with the part, and to Undo after a remove", () => {
    expect(src).toContain('data-move="up"');
    expect(src).toContain('setFocus({ id: ids[i], dir: by === -1 ? "up" : "down" })');
    expect(src.match(/setFocus\("undo"\)/g)?.length).toBe(2);
  });
});
