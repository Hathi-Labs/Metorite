import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { railLabel } from "@/components/AppTopBar";
import {
  BOARD_RAIL_PREFIX,
  boardRailKey,
  readBoardRail,
  railOpenFor,
  writeBoardRail,
} from "../lib/boardRail";

function memStore(seed: Record<string, string> = {}) {
  const m = { ...seed };
  return {
    m,
    getItem: (k: string) => (k in m ? m[k] : null),
    setItem: (k: string, v: string) => void (m[k] = v),
  };
}

describe("CRM-UX-3 the rail on the Deals board", () => {
  it("folds on the board with no stored choice, at every width", () => {
    expect(railOpenFor(true, null, true)).toBe(false);
    expect(railOpenFor(true, null, false)).toBe(false);
  });
  it("opens on the board when the member opened it", () => {
    expect(railOpenFor(true, true, false)).toBe(true);
  });
  it("stays folded on the board when the member folded it", () => {
    expect(railOpenFor(true, false, true)).toBe(false);
  });
  it("leaves the normal rule alone off the board", () => {
    expect(railOpenFor(false, null, true)).toBe(true);
    expect(railOpenFor(false, true, false)).toBe(false);
    expect(railOpenFor(false, false, true)).toBe(true);
  });
  it("keeps the choice for each member and organization", () => {
    const s = memStore();
    writeBoardRail("a@x.io|org1", true, s);
    expect(s.m[`${BOARD_RAIL_PREFIX}a@x.io|org1`]).toBe("open");
    expect(readBoardRail("a@x.io|org1", s)).toBe(true);
    expect(readBoardRail("a@x.io|org2", s)).toBeNull();
    writeBoardRail("a@x.io|org1", false, s);
    expect(readBoardRail("a@x.io|org1", s)).toBe(false);
  });
  it("names no key without a member scope", () => {
    expect(boardRailKey(null)).toBeNull();
    expect(boardRailKey("nobar")).toBeNull();
  });
  it("never throws when the store throws", () => {
    const bad = {
      getItem: () => { throw new Error("blocked"); },
      setItem: () => { throw new Error("blocked"); },
    };
    expect(readBoardRail("a@x.io|o", bad)).toBeNull();
    expect(() => writeBoardRail("a@x.io|o", true, bad)).not.toThrow();
  });

  it("is wired into the page: the bar and the column read the board rule", () => {
    const page = readFileSync(new URL("../page.tsx", import.meta.url), "utf-8");
    expect(page).toMatch(/railOpenFor\(dealBoard, boardRailChoice, rail\.open\)/);
    expect(page).toMatch(/rail=\{\{ open: railOpen, onToggle: toggleRail, noun: "the views" \}\}/);
    expect(page).toMatch(/!isMobile && railOpen \? \(/);
  });
  it("gives the focus to the toggle when the rail folds under it", () => {
    const page = readFileSync(new URL("../page.tsx", import.meta.url), "utf-8");
    expect(page).toMatch(/railLabel\(\{ open: false, noun: "the views" \}\)/);
    expect(page).toMatch(/focusInRail\.current = true/);
    expect(railLabel({ open: false, noun: "the views" })).toBe("Show the views");
  });
});
