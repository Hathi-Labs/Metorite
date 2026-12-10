import { describe, expect, it } from "vitest";

import { blankModel } from "./editorState";
import { frameScale, frameWidth, previewInput } from "./livePreview";
import {
  addable,
  addPart,
  blankPart,
  KIND_NAMES,
  landingProblems,
  movePart,
  nearLimit,
  partNames,
  PARTS_MAX,
  readyLanding,
  removePart,
  restorePart,
  startLanding,
} from "./landing";
import { publishWords } from "./publishWords";
import { createFormsStub, seedForms } from "./__fixtures__/formsStub";
import type { Landing } from "./types";

void createFormsStub;
const full = (): Landing => ({
  parts: [blankPart("points"), blankPart("text"), blankPart("quote"), blankPart("questions"), { kind: "form" }, blankPart("text"), blankPart("text"), blankPart("text")],
});

describe("the parts of a landing page", () => {
  it("starts with the form alone, and offers each other kind", () => {
    expect(startLanding()).toEqual({ parts: [{ kind: "form" }] });
    expect(addable(startLanding())).toEqual(["points", "text", "quote", "questions"]);
  });
  it("offers no second form, and nothing at 8 parts", () => {
    expect(addable(full())).toEqual([]);
    expect(full().parts).toHaveLength(PARTS_MAX);
    expect(addable({ parts: [{ kind: "form" }, blankPart("text")] })).not.toContain("form");
    expect(addPart(full(), "text")).toEqual(full());
  });
  it("moves a part, and stops at the ends", () => {
    const l = { parts: [blankPart("text"), { kind: "form" }, blankPart("quote")] } as Landing;
    expect(movePart(l, 1, -1).parts.map((p) => p.kind)).toEqual(["form", "text", "quote"]);
    expect(movePart(l, 0, -1)).toBe(l);
    expect(movePart(l, 2, 1)).toBe(l);
  });
  it("never removes the form, and puts a removed part back", () => {
    const l = { parts: [blankPart("text"), { kind: "form" }] } as Landing;
    expect(removePart(l, 1)).toBe(l);
    const gone = removePart(l, 0);
    expect(gone.parts).toHaveLength(1);
    expect(restorePart(gone, l.parts[0] as never, 0)).toEqual(l);
  });
  it("names each part in plain words", () => {
    expect(partNames(full()).slice(0, 5)).toEqual(["Key points", "Text", "What a customer says", "Questions", "The form"]);
    expect(Object.values(KIND_NAMES)).not.toContain("quote");
  });
  it("says what stops a part, and keeps an unready part out of the preview", () => {
    const l = startLanding();
    expect(landingProblems(l)).toEqual([]);
    const withText = addPart(l, "text");
    expect(landingProblems(withText)).toEqual(["Text: write the text."]);
    expect(readyLanding(withText)).toEqual(l);
    const ready = { parts: [{ kind: "text", title: "", text: "Hello" }, { kind: "form" }] } as Landing;
    expect(readyLanding(ready)).toEqual(ready);
    expect(landingProblems(addPart(l, "points"))[0]).toContain("give each point a title");
  });
  it("shows a limit only when it is close", () => {
    expect(nearLimit(10, 80)).toBe(false);
    expect(nearLimit(64, 80)).toBe(true);
  });
  it("sends the ready page to the preview, and widens the frame for a page", () => {
    const m = { ...blankModel({ owners: [] }), landing: addPart(startLanding(), "text") };
    expect(previewInput(m).landing).toEqual(startLanding());
    expect(frameWidth("desktop")).toBe(720);
    expect(frameWidth("desktop", true)).toBe(1040);
    expect(frameWidth("phone", true)).toBe(360);
    expect(1040 * frameScale(500, "desktop", false, true)).toBeLessThanOrEqual(500 + 1e-9);
  });
  it("names each part in the publish confirm", () => {
    const form = { ...seedForms()[0], landing: { parts: [{ kind: "points", title: "Why us", items: [] }, { kind: "form" }] } };
    const words = publishWords(form as never, true);
    expect(words).toContain("This is a landing page with 2 parts: Key points (Why us), The form. Read it in the preview first.");
    expect(publishWords(form as never)).toContain("with 2 parts. Read it");
    expect(publishWords({ ...form, landing: null } as never)).not.toContain("landing page");
  });
});
