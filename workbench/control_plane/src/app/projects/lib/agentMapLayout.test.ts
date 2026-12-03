/**
 * AMR-21 (task 4379): Map or List is kept for each ACCOUNT, under the member
 * scope `<email>|<orgId>` of `chatScope`, and a sign-out clears it.
 */
import { readFileSync } from "node:fs";

import { afterEach, describe, expect, it, vi } from "vitest";

import { chatScope } from "@/lib/sessions";

import {
  BY_MACHINE_PREFIX,
  DEFAULT_BY_MACHINE,
  DEFAULT_LAYOUT,
  LAYOUT_PREFIX,
  byMachineKey,
  clearMapLayouts,
  layoutKey,
  readByMachine,
  readLayout,
  writeByMachine,
  writeLayout,
} from "./agentMapLayout";

/** A store of the browser, in memory. */
function memoryStore() {
  const data = new Map<string, string>();
  return {
    data,
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
    removeItem: (k: string) => void data.delete(k),
    key: (i: number) => [...data.keys()][i] ?? null,
    get length() {
      return data.size;
    },
    clear: () => data.clear(),
  };
}

const ANA = chatScope("Ana@X.test", "org-1");
const ANA_OTHER_ORG = chatScope("ana@x.test", "org-2");
const BEN = chatScope("ben@x.test", "org-1");

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Map or List, kept for each account (AMR-21)", () => {
  it("keys the choice by the scope of chatScope, the per-account key of the shell", () => {
    expect(ANA).toBe("ana@x.test|org-1");
    expect(layoutKey(ANA)).toBe(`${LAYOUT_PREFIX}ana@x.test|org-1`);
    // No account to name: no key, so nothing is read and nothing is kept.
    expect(layoutKey(null)).toBeNull();
    expect(layoutKey("ana@x.test")).toBeNull();
  });

  it("starts on Map, and a bad value reads as Map", () => {
    const store = memoryStore();
    expect(DEFAULT_LAYOUT).toBe("map");
    expect(readLayout(ANA, store)).toBe("map");
    store.setItem(layoutKey(ANA) as string, "graph");
    expect(readLayout(ANA, store)).toBe("map");
  });

  it("survives a reload, and never leaks to another account", () => {
    const store = memoryStore();
    writeLayout(ANA, "list", store);
    // A reload reads the same store again.
    expect(readLayout(ANA, store)).toBe("list");
    // Another member on the same browser, and the same member in another organization.
    expect(readLayout(BEN, store)).toBe("map");
    expect(readLayout(ANA_OTHER_ORG, store)).toBe("map");
    writeLayout(null, "list", store);
    expect(store.data.size).toBe(1);
  });

  it("never throws on a blocked store", () => {
    const blocked = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    };
    expect(readLayout(ANA, blocked)).toBe("map");
    expect(() => writeLayout(ANA, "list", blocked)).not.toThrow();
  });

  it("goes with a sign-out, for every organization of that email only", () => {
    const store = memoryStore();
    vi.stubGlobal("window", { localStorage: store });
    writeLayout(ANA, "list");
    writeLayout(ANA_OTHER_ORG, "list");
    writeLayout(BEN, "list");
    clearMapLayouts(["Ana@X.test"]);
    expect(readLayout(ANA)).toBe("map");
    expect(readLayout(ANA_OTHER_ORG)).toBe("map");
    expect(readLayout(BEN)).toBe("list");
    // Both sign-out paths of `lib/sessions.ts` call it.
    const sessions = readFileSync(new URL("../../../lib/sessions.ts", import.meta.url), "utf-8");
    expect(sessions.match(/clearMapLayouts\(/g)?.length).toBe(2);
  });
});

describe("Group by machine, ON by default and kept for each account (AMR-20d, task 4597)", () => {
  it("keys the choice by the same scope as Map or List, under its own prefix", () => {
    expect(byMachineKey(ANA)).toBe(`${BY_MACHINE_PREFIX}ana@x.test|org-1`);
    expect(BY_MACHINE_PREFIX).not.toBe(LAYOUT_PREFIX);
    expect(byMachineKey(null)).toBeNull();
    expect(byMachineKey("ana@x.test")).toBeNull();
  });

  it("is ON when the account keeps no choice, and a bad value reads as ON", () => {
    const store = memoryStore();
    expect(DEFAULT_BY_MACHINE).toBe(true);
    expect(readByMachine(ANA, store)).toBe(true);
    expect(readByMachine(null, store)).toBe(true);
    store.setItem(byMachineKey(ANA) as string, "maybe");
    expect(readByMachine(ANA, store)).toBe(true);
  });

  it("lets a kept OFF win on a reload, and never leaks to another account", () => {
    const store = memoryStore();
    writeByMachine(ANA, false, store);
    expect(store.data.get(byMachineKey(ANA) as string)).toBe("off");
    expect(readByMachine(ANA, store)).toBe(false);
    expect(readByMachine(BEN, store)).toBe(true);
    expect(readByMachine(ANA_OTHER_ORG, store)).toBe(true);
    writeByMachine(ANA, true, store);
    expect(readByMachine(ANA, store)).toBe(true);
    // Map or List and Group by machine are two choices: one never reads the other.
    expect(readLayout(ANA, store)).toBe("map");
    writeByMachine(null, false, store);
    expect(store.data.size).toBe(1);
  });

  it("never throws on a blocked store", () => {
    const blocked = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    };
    expect(readByMachine(ANA, blocked)).toBe(true);
    expect(() => writeByMachine(ANA, false, blocked)).not.toThrow();
  });

  it("goes with a sign-out, for every organization of that email only", () => {
    const store = memoryStore();
    vi.stubGlobal("window", { localStorage: store });
    writeByMachine(ANA, false);
    writeByMachine(ANA_OTHER_ORG, false);
    writeByMachine(BEN, false);
    clearMapLayouts(["Ana@X.test"]);
    expect(readByMachine(ANA)).toBe(true);
    expect(readByMachine(ANA_OTHER_ORG)).toBe(true);
    expect(readByMachine(BEN)).toBe(false);
  });
});
