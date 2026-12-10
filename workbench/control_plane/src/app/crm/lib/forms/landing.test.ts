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
  pageSize,
  TOO_LONG,
  undoAfterPlain,
  undoAfterRemove,
  undoShown,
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

describe("Undo, ids, length and numbers (review of LP-2)", () => {
  const three = (): Landing => ({ parts: [blankPart("text"), blankPart("quote"), { kind: "form" }] });
  const ids = ["a", "b", "c"];
  it("brings back both parts of a double remove with one Undo", () => {
    const l = three();
    const one = removePart(l, 0);
    const u1 = undoAfterRemove(null, l, ids, one, l.parts[0]);
    const two = removePart(one, 0);
    const u2 = undoAfterRemove(undoShown(u1, one), one, ["b", "c"], two, one.parts[0]);
    expect(u2.before).toBe(l);
    expect(u2.beforeIds).toEqual(ids);
    expect(u2.what).toBe("Removed 2 parts.");
    expect(u2.before?.parts).toHaveLength(3);
  });
  it("shows Undo only while the page is the object that the change made", () => {
    const l = three();
    const next = removePart(l, 0);
    const u = undoAfterRemove(null, l, ids, next, l.parts[0]);
    expect(undoShown(u, next)).toBe(u);
    expect(undoShown(u, l)).toBeNull();
    expect(undoShown(u, { parts: [...next.parts] })).toBeNull();
  });
  it("holds the whole page for the plain form", () => {
    const l = three();
    const u = undoAfterPlain(l, ids);
    expect(undoShown(u, null)).toBe(u);
    expect(u.before).toBe(l);
    expect(undoShown(u, l)).toBeNull();
  });
  it("says one plain line before a save when the page is too long", () => {
    const long = (n: number) => ({ kind: "questions", title: "", items: Array.from({ length: 8 }, () => ({ question: "q".repeat(120), answer: "a".repeat(n) })) });
    const l = { parts: [long(600), long(600), long(600), { kind: "form" }] } as Landing;
    expect(pageSize(l)).toBeGreaterThan(16000);
    expect(landingProblems(l)).toEqual([TOO_LONG]);
    expect(landingProblems({ parts: [long(10), { kind: "form" }] } as Landing)).toEqual([]);
  });
  it("numbers a kind that the page holds twice", () => {
    const l = { parts: [blankPart("text"), blankPart("text"), { kind: "form" }] } as Landing;
    expect(landingProblems(l)).toEqual(["Text 1: write the text.", "Text 2: write the text."]);
  });
});
