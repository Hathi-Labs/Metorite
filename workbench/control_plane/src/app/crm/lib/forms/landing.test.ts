import { describe, expect, it } from "vitest";

import { blankModel } from "./editorState";
import { frameScale, frameWidth, previewInput } from "./livePreview";
import {
  addable,
  addPart,
  blankPart,
  firstPart,
  KIND_NAMES,
  landingProblems,
  LATE_PICTURE,
  movePart,
  nearLimit,
  NO_WORDS_YET,
  partNames,
  PARTS_MAX,
  patchPart,
  PICTURE_BYTES,
  pictureIssue,
  placePicture,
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
    expect(addable(startLanding())).toEqual(["points", "text", "quote", "questions", "picture"]);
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
    const shown = publishWords({ ...form, landing: { parts: [{ kind: "picture", id: "x", alt: "The NL-1200" }, { kind: "form" }] } } as never, true);
    expect(shown).toContain("with 2 parts: A picture (The NL-1200), The form.");
  });
});

describe("a picture of a landing page (LP-3)", () => {
  const picture = (over = {}) => ({ ...blankPart("picture"), id: "p-1", alt: "The printer", ...over });
  const page = (...parts: unknown[]) => ({ parts: [...parts, { kind: "form" }] }) as Landing;
  it("offers three pictures and no fourth", () => {
    expect(addable(page(picture(), picture()))).toContain("picture");
    const three = page(picture(), picture(), picture());
    expect(addable(three)).not.toContain("picture");
    expect(addPart(three, "picture")).toBe(three);
  });
  it("needs a picture, then the words of it", () => {
    expect(landingProblems(page(blankPart("picture")))).toEqual(["A picture: choose a picture."]);
    expect(landingProblems(page(picture({ alt: " " })))).toEqual(["A picture: write what it shows."]);
    expect(landingProblems(page(picture()))).toEqual([]);
  });
  it("shows in the preview before the words are written, and a save still needs them", () => {
    const l = page(picture({ alt: "" }));
    expect(readyLanding(l)?.parts[0]).toMatchObject({ kind: "picture", id: "p-1", alt: NO_WORDS_YET });
    expect(l.parts[0].alt).toBe("");
    expect(readyLanding(page(blankPart("picture")))).toEqual(startLanding());
    expect(landingProblems(l)).not.toEqual([]);
  });
  it("moves to the top, beside the headline", () => {
    const l = page(blankPart("text"), picture());
    expect(firstPart(l, 1).parts.map((p) => p.kind)).toEqual(["picture", "text", "form"]);
    expect(firstPart(l, 0)).toBe(l);
    expect(firstPart(l, 9)).toBe(l);
  });
  it("comes back whole with Undo", () => {
    const l = page(picture());
    const gone = removePart(l, 0);
    expect(undoAfterRemove(null, l, ["a", "b"], gone, l.parts[0]).before).toBe(l);
    expect(patchPart(l, 0, { id: "p-2" }).parts[0]).toEqual(picture({ id: "p-2" }));
  });
  it("lands a late picture where its part is now, or says that it has no place", () => {
    // A save makes the page a new object, with a new order too when the member moved a part.
    const saved = page(blankPart("text"), picture({ id: "old" }), picture({ id: "two" }));
    expect(placePicture(saved, "old", "new")?.parts.map((p) => p.id ?? p.kind)).toEqual(["text", "new", "two", "form"]);
    expect(placePicture(page(picture({ id: "two" }), picture({ id: "old" })), "old", "new")?.parts[1].id).toBe("new");
    expect(placePicture(page(blankPart("picture")), "", "new")?.parts[0].id).toBe("new");
    expect(saved.parts[1].id).toBe("old");
    for (const gone of [page(picture({ id: "two" })), page(), null, undefined]) expect(placePicture(gone, "old", "new")).toBeNull();
    expect(placePicture(page({ kind: "text", id: "old" }), "old", "new")).toBeNull();
    expect(LATE_PICTURE).toContain("Add it again.");
  });
  it("refuses a file in words before it is sent", () => {
    const file = (over = {}) => ({ name: "a.jpg", type: "image/jpeg", size: 10, ...over });
    expect(pictureIssue(file())).toBeNull();
    expect(pictureIssue(file({ type: "", name: "A.PNG" }))).toBeNull();
    expect(pictureIssue(file({ size: PICTURE_BYTES }))).toBeNull();
    expect(pictureIssue(file({ size: PICTURE_BYTES + 1 }))).toContain("larger than 5 MB");
    for (const bad of [{ type: "image/heic" }, { type: "image/svg+xml" }, { type: "application/pdf" }, { type: "", name: "a.webp" }]) {
      expect(pictureIssue(file(bad))).toBe("Use a PNG or a JPEG picture.");
    }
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
