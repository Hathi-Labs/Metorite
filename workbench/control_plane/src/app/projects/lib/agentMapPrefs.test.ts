import { describe, expect, it } from "vitest";

import {
  DEFAULT_PREFS,
  FOLDS_KEPT_MAX,
  foldsKey,
  prefsKey,
  readPrefs,
  readTreeFolds,
  writePrefs,
  writeTreeFolds,
} from "./agentMapPrefs";
import { OPEN_TREE } from "./agentTree";

/** A `localStorage` that lives in a variable: this runner has no DOM. */
const store = (held: Record<string, string> = {}) => ({
  getItem: (key: string) => held[key] ?? null,
  setItem: (key: string, value: string) => {
    held[key] = value;
  },
});
const blocked = {
  getItem: (): string | null => {
    throw new Error("blocked");
  },
  setItem: () => {
    throw new Error("blocked");
  },
};

describe("the remembered filters of the Agents map (decision G5)", () => {
  it("gives the defaults for an empty store", () => {
    expect(readPrefs("ana@x.test", store())).toEqual(DEFAULT_PREFS);
    expect(DEFAULT_PREFS).toEqual({ person: "", mode: "active" });
  });
  it("keeps People and Active or All for each member", () => {
    const s = store();
    writePrefs("Ana@x.test", { person: "me", mode: "all" }, s);
    expect(readPrefs("ana@x.test", s)).toEqual({ person: "me", mode: "all" });
    expect(readPrefs("ben@x.test", s)).toEqual(DEFAULT_PREFS);
  });
  it("reads a bad value as the default", () => {
    for (const text of ["not json", "7", "null", '{"person":4,"mode":"tiles"}']) {
      expect(readPrefs("a@x.test", store({ [prefsKey("a@x.test")]: text }))).toEqual(DEFAULT_PREFS);
    }
  });
  it("works with a store that the browser blocks", () => {
    expect(readPrefs("a@x.test", blocked)).toEqual(DEFAULT_PREFS);
    expect(() => writePrefs("a@x.test", DEFAULT_PREFS, blocked)).not.toThrow();
  });
});

describe("the folds of the whole map (AMR-7)", () => {
  it("keeps the folds for each member, under a key of their own", () => {
    const s = store();
    writeTreeFolds("Ana@x.test", { base: "folded", flip: new Set(["p:ben@x.test", "u:s1"]) }, s);
    const got = readTreeFolds("ana@x.test", s);
    expect(got.base).toBe("folded");
    expect([...got.flip].sort()).toEqual(["p:ben@x.test", "u:s1"]);
    expect(readTreeFolds("ben@x.test", s)).toEqual(OPEN_TREE);
    // The People choice and the switch never write over the folds.
    writePrefs("ana@x.test", { person: "me", mode: "all" }, s);
    expect(readTreeFolds("ana@x.test", s).base).toBe("folded");
    expect(foldsKey("a@x.test")).not.toBe(prefsKey("a@x.test"));
  });
  it("reads a bad value as every node open, and caps the list", () => {
    for (const text of ["not json", "7", "null", '{"base":"tiles","flip":[1,null]}']) {
      const got = readTreeFolds("a@x.test", store({ [foldsKey("a@x.test")]: text }));
      expect(got.base).toBe("open");
      expect(got.flip.size).toBe(0);
    }
    const many = JSON.stringify({ base: "open", flip: Array.from({ length: FOLDS_KEPT_MAX + 5 }, (_, i) => `p:${i}`) });
    const kept = readTreeFolds("a@x.test", store({ [foldsKey("a@x.test")]: many }));
    expect(kept.flip.size).toBe(FOLDS_KEPT_MAX);
    // The newest folds stay: the store keeps them at the end.
    expect(kept.flip.has(`p:${FOLDS_KEPT_MAX + 4}`)).toBe(true);
    expect(kept.flip.has("p:0")).toBe(false);
  });
  it("drops the folds of nodes that are gone on each write, and keeps the newest past the cap", () => {
    const s = store();
    const flip = new Set(["p:gone@x.test", ...Array.from({ length: FOLDS_KEPT_MAX + 3 }, (_, i) => `p:${i}`)]);
    const valid = new Set(Array.from({ length: FOLDS_KEPT_MAX + 3 }, (_, i) => `p:${i}`));
    writeTreeFolds("a@x.test", { base: "open", flip }, s, valid);
    const got = readTreeFolds("a@x.test", s);
    expect(got.flip.has("p:gone@x.test")).toBe(false);
    expect(got.flip.size).toBe(FOLDS_KEPT_MAX);
    expect(got.flip.has(`p:${FOLDS_KEPT_MAX + 2}`)).toBe(true);
    expect(got.flip.has("p:0")).toBe(false);
  });
  it("works with a store that the browser blocks", () => {
    expect(readTreeFolds("a@x.test", blocked)).toEqual(OPEN_TREE);
    expect(() => writeTreeFolds("a@x.test", OPEN_TREE, blocked)).not.toThrow();
  });
});
