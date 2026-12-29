/**
 * WS-64 PF-4 — the sort card (`one_projects_app.md` §9f.7).
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { type CaptureLineState, type GuessAnswer, filingBody, lineOf } from "./captureLine";
import { FIRST_CARD, cardIndex, cardSays, stepCard, undoOf, whyWords } from "./sortCard";

const PM = { id: "p1", name: "Website redesign" };
const line = (over: Partial<CaptureLineState> = {}): CaptureLineState => ({
  title: "Fix the pricing page", project: { ...PM, kind: "project" }, offers: [], person: null, day: null,
  waitingPerson: null, filed: "kept", ...over,
});

describe("the walk", () => {
  it("starts at the first card", () => {
    expect(cardIndex(["a", "b"], FIRST_CARD)).toBe(0);
  });

  it("the next card takes the place of a sorted one, and an Undo brings that one back", () => {
    const spot = { id: "b", index: 1 };
    expect(["a", "c", "d"][cardIndex(["a", "c", "d"], spot)]).toBe("c");
    expect(["a", "b", "c", "d"][cardIndex(["a", "b", "c", "d"], spot)]).toBe("b");
  });

  it("a new capture does not move the card", () => {
    expect(cardIndex(["z", "a", "b"], { id: "b", index: 1 })).toBe(2);
  });

  it("after the last card it starts again with the skipped ones", () => {
    expect(cardIndex(["a", "b"], { id: "c", index: 2 })).toBe(0);
  });

  it("Skip goes round, and Back stops at the first card", () => {
    expect(stepCard(["a", "b"], 0, 1)).toEqual({ id: "b", index: 1 });
    expect(stepCard(["a", "b"], 1, 1)).toEqual({ id: "a", index: 0 });
    expect(stepCard(["a", "b"], 0, -1)).toEqual({ id: "a", index: 0 });
    expect(stepCard([], 0, 1)).toEqual(FIRST_CARD);
  });

  it("ten tasks sort with ten presses", () => {
    let ids = Array.from({ length: 10 }, (_, i) => `t${i}`);
    let spot = FIRST_CARD;
    const seen: string[] = [];
    while (ids.length) {
      const index = cardIndex(ids, spot);
      const id = ids[index];
      seen.push(id);
      spot = { id, index };
      ids = ids.filter((x) => x !== id);
    }
    expect(seen).toEqual(["t0", "t1", "t2", "t3", "t4", "t5", "t6", "t7", "t8", "t9"]);
  });
});

describe("the sentence", () => {
  it("a project wins, then the member's pick of none, then the wait", () => {
    expect(cardSays({ looking: true, line: line(), pickedNone: false })).toBe("placed");
    expect(cardSays({ looking: true, line: line({ project: null }), pickedNone: true })).toBe("mine");
    expect(cardSays({ looking: true, line: line({ project: null }), pickedNone: false })).toBe("looking");
    expect(cardSays({ looking: false, line: line({ project: null }), pickedNone: false })).toBe("unsure");
  });

  const strong: GuessAnswer = { strength: "strong", project: PM, why: { kind: "name", words: ["pricing", "page"] }, others: [] };
  it("says why only for the project of a strong guess", () => {
    expect(whyWords(strong, "p1")).toBe("It mentions “pricing page”.");
    expect(whyWords({ ...strong, why: { kind: "similar", words: ["pricing"] } }, "p1")).toBe("Other tasks there mention “pricing”.");
    expect(whyWords(strong, "p2")).toBeNull();
    expect(whyWords(strong, undefined)).toBeNull();
    expect(whyWords({ ...strong, strength: "weak" }, "p1")).toBeNull();
    expect(whyWords(null, "p1")).toBeNull();
  });
});

describe("the one request", () => {
  it("keeps the due instant of the task when the day did not change", () => {
    expect(filingBody(line({ day: "2027-01-04", dueAt: "2027-01-04T09:30:00Z" }))?.due_at).toBe("2027-01-04T09:30:00Z");
    expect(filingBody(line({ day: "2027-01-04" }))?.due_at).toBeTruthy();
    expect(filingBody(line())).not.toHaveProperty("due_at");
  });

  it("carries the steps, and none when there are none", () => {
    expect(filingBody(line({ steps: ["Find it", "Fix it"] }))?.subtasks).toEqual(["Find it", "Fix it"]);
    expect(filingBody(line({ steps: [] }))).not.toHaveProperty("subtasks");
  });
});

describe("the day in an old title", () => {
  const day = (written: number, today: string) =>
    lineOf({ title: "Fix it tomorrow", asked: "", hash: null, guess: null, pick: {}, named: null, me: null, now: new Date(2026, 11, written, 9), today }).day;
  it("counts from the day that the member wrote it", () => {
    expect(day(26, "2026-12-26")).toBe("2026-12-27");
    expect(day(26, "2026-12-27")).toBe("2026-12-27");
  });
  it("a day that is past names no due day", () => {
    expect(day(20, "2026-12-27")).toBeNull();
  });
});

describe("Ctrl+Z takes back the last act only", () => {
  const [a, b] = [{}, {}];
  it("cancels a filing that waits", () => {
    expect(undoOf({ act: null, actBefore: null, filed: true, waits: true })).toBe("filing");
    expect(undoOf({ act: a, actBefore: a, filed: true, waits: true })).toBe("filing");
  });
  it("a later saved act goes first", () => {
    expect(undoOf({ act: b, actBefore: a, filed: true, waits: true })).toBe("act");
    expect(undoOf({ act: a, actBefore: null, filed: false, waits: false })).toBe("act");
  });
  it("a sent filing has no Undo, and the act before it stays", () => {
    expect(undoOf({ act: a, actBefore: a, filed: true, waits: false })).toBe("nothing");
    expect(undoOf({ act: null, actBefore: null, filed: false, waits: false })).toBe("nothing");
  });
});

describe("the card", () => {
  const src = readFileSync(join(process.cwd(), "src/app/tasks/components/SortCard.tsx"), "utf8");
  it("binds no letter key", () => {
    const keys = [...src.matchAll(/e\.key [!=]== "([^"]+)"/g)].map((m) => m[1]);
    expect([...new Set(keys)].sort()).toEqual(["ArrowLeft", "ArrowRight", "Enter", "Escape"]);
  });
  it("asks the model only on a press", () => {
    expect(src.match(/apiClarifyPropose\(/g)).toHaveLength(1);
    expect(src).toContain("onClick={() => void ask()}");
  });
});
