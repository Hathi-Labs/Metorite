import { describe, expect, it } from "vitest";

import {
  DEFAULT_PREFS,
  adviceDismissKey,
  adviceDismissValue,
  readAdviceDismiss,
  writeAdviceDismiss,
  FOLDS_KEPT_MAX,
  foldsKey,
  prefsKey,
  readPrefs,
  minimapKey,
  readMinimap,
  readTreeFolds,
  writeMinimap,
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
  const A = "proj-a";
  const B = "proj-b";
  it("keeps the folds for each member and each scope, under a key of their own", () => {
    const s = store();
    writeTreeFolds("Ana@x.test", A, { base: "folded", flip: new Set(["p:ben@x.test", "u:s1"]) }, s);
    const got = readTreeFolds("ana@x.test", A, s);
    expect(got.base).toBe("folded");
    expect([...got.flip].sort()).toEqual(["p:ben@x.test", "u:s1"]);
    expect(readTreeFolds("ben@x.test", A, s)).toEqual(OPEN_TREE);
    expect(readTreeFolds("ana@x.test", B, s)).toEqual(OPEN_TREE);
    // The People choice and the switch never write over the folds.
    writePrefs("ana@x.test", { person: "me", mode: "all" }, s);
    expect(readTreeFolds("ana@x.test", A, s).base).toBe("folded");
    expect(foldsKey("a@x.test", A)).not.toBe(prefsKey("a@x.test"));
    expect(foldsKey("a@x.test", A)).not.toBe(foldsKey("a@x.test", B));
  });
  it("never lets the folds of project B erase those of project A", () => {
    const s = store();
    writeTreeFolds("ana@x.test", A, { base: "open", flip: new Set(["p:ana@x.test", "s:a-orch"]) }, s, new Set(["root", "p:ana@x.test", "s:a-orch"]));
    // B's tree holds none of A's nodes: its prune keeps only B's folds, in B's key.
    writeTreeFolds("ana@x.test", B, { base: "open", flip: new Set(["p:ana@x.test", "s:b-orch"]) }, s, new Set(["root", "s:b-orch"]));
    expect([...readTreeFolds("ana@x.test", A, s).flip]).toEqual(["p:ana@x.test", "s:a-orch"]);
    expect([...readTreeFolds("ana@x.test", B, s).flip]).toEqual(["s:b-orch"]);
  });
  it("reads a bad value as every node open, and keeps the newest past the cap", () => {
    for (const text of ["not json", "7", "null", '{"base":"tiles","flip":[1,null]}']) {
      const got = readTreeFolds("a@x.test", A, store({ [foldsKey("a@x.test", A)]: text }));
      expect(got.base).toBe("open");
      expect(got.flip.size).toBe(0);
    }
    const many = JSON.stringify({ base: "open", flip: Array.from({ length: FOLDS_KEPT_MAX + 5 }, (_, i) => `p:${i}`) });
    const kept = readTreeFolds("a@x.test", A, store({ [foldsKey("a@x.test", A)]: many }));
    expect(kept.flip.size).toBe(FOLDS_KEPT_MAX);
    // The newest folds stay: the store keeps them at the end.
    expect(kept.flip.has(`p:${FOLDS_KEPT_MAX + 4}`)).toBe(true);
    expect(kept.flip.has("p:0")).toBe(false);
  });
  it("drops the folds of nodes that are gone on each write, and keeps the newest past the cap", () => {
    const s = store();
    const flip = new Set(["p:gone@x.test", ...Array.from({ length: FOLDS_KEPT_MAX + 3 }, (_, i) => `p:${i}`)]);
    const valid = new Set(Array.from({ length: FOLDS_KEPT_MAX + 3 }, (_, i) => `p:${i}`));
    writeTreeFolds("a@x.test", A, { base: "open", flip }, s, valid);
    const got = readTreeFolds("a@x.test", A, s);
    expect(got.flip.has("p:gone@x.test")).toBe(false);
    expect(got.flip.size).toBe(FOLDS_KEPT_MAX);
    expect(got.flip.has(`p:${FOLDS_KEPT_MAX + 2}`)).toBe(true);
    expect(got.flip.has("p:0")).toBe(false);
  });
  it("works with a store that the browser blocks", () => {
    expect(readTreeFolds("a@x.test", A, blocked)).toEqual(OPEN_TREE);
    expect(() => writeTreeFolds("a@x.test", A, OPEN_TREE, blocked)).not.toThrow();
  });
});

describe("the minimap choice (AMR-7)", () => {
  it("starts hidden, shows after the toggle, and keeps the choice for each member", () => {
    const s = store();
    expect(readMinimap("ana@x.test", s)).toBe(false);
    writeMinimap("Ana@x.test", true, s);
    expect(readMinimap("ana@x.test", s)).toBe(true);
    expect(readMinimap("ben@x.test", s)).toBe(false);
    writeMinimap("ana@x.test", false, s);
    expect(readMinimap("ana@x.test", s)).toBe(false);
  });
  it("reads a bad value as hidden, and works with a store that the browser blocks", () => {
    expect(readMinimap("a@x.test", store({ [minimapKey("a@x.test")]: "maybe" }))).toBe(false);
    expect(readMinimap("a@x.test", blocked)).toBe(false);
    expect(() => writeMinimap("a@x.test", true, blocked)).not.toThrow();
  });
});

describe("AMR-18: the dismiss of the one suggestion", () => {
  const advice = { kind: "route_approvals", subject: "ann@x.test" };
  it("a dismiss of kind and subject holds after a reload", () => {
    const held: Record<string, string> = {};
    writeAdviceDismiss("Ana@X.test", "p1", adviceDismissValue(advice), store(held));
    expect(held).toEqual({ "metorite.agents-map-advice:ana@x.test:p1": "route_approvals:ann@x.test" });
    expect(adviceDismissKey("ana@x.test", "p1")).toBe("metorite.agents-map-advice:ana@x.test:p1");
    // A reload reads a new store object over the same data.
    expect(readAdviceDismiss("ana@x.test", "p1", store(held))).toBe(adviceDismissValue(advice));
    // Another project keeps its own value.
    expect(readAdviceDismiss("ana@x.test", "p2", store(held))).toBeNull();
  });
  it("a new kind or subject draws again", () => {
    const held: Record<string, string> = {};
    writeAdviceDismiss("ana@x.test", "p1", adviceDismissValue(advice), store(held));
    const kept = readAdviceDismiss("ana@x.test", "p1", store(held));
    expect(adviceDismissValue({ ...advice, subject: "bob@x.test" })).not.toBe(kept);
    expect(adviceDismissValue({ ...advice, kind: "quota_blocked" })).not.toBe(kept);
    expect(adviceDismissValue({ ...advice })).toBe(kept);
  });
  it("a blocked store does not throw", () => {
    expect(() => writeAdviceDismiss("ana@x.test", "p1", "k:s", blocked)).not.toThrow();
    expect(readAdviceDismiss("ana@x.test", "p1", blocked)).toBeNull();
  });
});
