import { describe, expect, it } from "vitest";
import { keywordRowCount, moreToLoad, msgsLabel, totalShare } from "./relatedHits";

/** `n` keyword rows, then `r` related rows, as one list. */
function rows(n: number, r: number): { related?: boolean }[] {
  return [
    ...Array.from({ length: n }, () => ({})),
    ...Array.from({ length: r }, () => ({ related: true })),
  ];
}

describe("MIQ-5a: the related rows never stop the paging early", () => {
  it("counts the keyword rows only", () => {
    expect(keywordRowCount(rows(3, 2))).toBe(3);
    expect(keywordRowCount([{ related: false }, {}])).toBe(2);
  });

  it("loads every keyword hit when T = 205, 10 related rows, pages of 100", () => {
    // The gateway sends total = 205 (keyword hits) on every page, and the 10
    // related rows on page 1 only.
    const total = 205;
    let list = rows(100, 10); // page 1
    expect(moreToLoad(list, total)).toBe(true);
    list = [...list, ...rows(100, 0)]; // page 2: 210 rows, 200 keyword hits
    // A check of every row (210 >= 205) would stop here and lose hits 201-205.
    expect(list.length >= total).toBe(true);
    expect(moreToLoad(list, total)).toBe(true);
    list = [...list, ...rows(5, 0)]; // page 3
    expect(keywordRowCount(list)).toBe(205);
    expect(moreToLoad(list, total)).toBe(false);
  });

  it("a page of related rows only, with no keyword hit, loads nothing more", () => {
    expect(moreToLoad(rows(0, 4), 0)).toBe(false);
  });
});

describe("MIQ-5a: the count line counts keyword rows against total", () => {
  it("T = 205, 10 related rows, pages of 100", () => {
    expect(msgsLabel(rows(100, 10), 205)).toBe("100 of 205 msgs +10 related");
    // After page 2 the old line read "210 msgs", with no "of".
    expect(msgsLabel(rows(200, 10), 205)).toBe("200 of 205 msgs +10 related");
    expect(msgsLabel(rows(205, 10), 205)).toBe("205 msgs +10 related");
  });

  it("a list with no related row reads as before", () => {
    expect(msgsLabel(rows(3, 0), 7)).toBe("3 of 7 msgs");
    expect(msgsLabel(rows(3, 0), 3)).toBe("3 msgs");
    expect(msgsLabel(rows(3, 0))).toBe("3 msgs");
  });

  it("a related row has no share in total", () => {
    expect(totalShare({ related: true })).toBe(0);
    expect(totalShare({})).toBe(1);
    expect(totalShare(undefined)).toBe(1);
  });
});
