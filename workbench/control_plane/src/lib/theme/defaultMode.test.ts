import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { themeBootScript } from "./boot";
import { LIGHT_DEFAULT_SINCE, asksModeQuestion, defaultModeFor, joinedAfterCutover } from "./defaultMode";
import { clearAppearanceForAccounts, reconcileAppearanceScope, type FirstMode } from "./scope";
import {
  MODE_CHOICE_KEY,
  MODE_STORAGE_KEY,
  __newAppearanceTabForTests,
  saveModeChoice,
  themeStorage,
} from "./storage";
import type { ThemeMode } from "./types";

/**
 * THEME-1 (task 4966): the default colour mode keys on the join date.
 *
 * This is the fence that `defaultMode.ts` names. It proves the owner's rule 3:
 * an existing member with no saved mode still opens in dark when the design
 * refresh flag is on. A new member opens in light. With the flag off,
 * nothing changes.
 */

function memoryStorage(): Storage {
  const m = new Map<string, string>();
  return {
    get length() {
      return m.size;
    },
    clear: () => m.clear(),
    getItem: (k) => (m.has(k) ? m.get(k)! : null),
    key: (i) => [...m.keys()][i] ?? null,
    removeItem: (k) => void m.delete(k),
    setItem: (k, v) => void m.set(k, String(v)),
  };
}

const g = globalThis as { localStorage?: Storage; window?: unknown };
let ls: Storage;

const EMAIL = "m@one.test";
const ORG = "org-1";
const SCOPE = `${EMAIL}|${ORG}`;
const BEFORE = "2025-06-01T10:00:00+00:00";
const AFTER = "2026-12-10T10:00:00+00:00";

beforeEach(() => {
  ls = memoryStorage();
  g.localStorage = ls;
  g.window = globalThis;
  __newAppearanceTabForTests();
});
afterEach(() => {
  delete g.localStorage;
  delete g.window;
});

/**
 * Open the app as `ThemeProvider` does: bind the account, with the member's
 * default when the flag is on. Returns the mode the page shows and the first
 * mode the bind reported.
 */
function open(joinedAt: string | null, refresh: boolean): { shown: ThemeMode | null; first: FirstMode | null } {
  let shown: ThemeMode | null = null;
  let first: FirstMode | null = null;
  reconcileAppearanceScope(EMAIL, ORG, {
    rehydrate: () => {},
    setMode: (m) => (shown = m),
    ...(refresh ? { fallbackMode: defaultModeFor(joinedAt, refresh), onFirstMode: (f: FirstMode) => (first = f) } : {}),
  });
  return { shown, first };
}

describe("the default mode keys on the join date", () => {
  it("the cut-over is a valid time", () => {
    expect(Number.isFinite(Date.parse(LIGHT_DEFAULT_SINCE))).toBe(true);
  });

  it("flag on: a member who joined before the cut-over gets dark, a new one gets light", () => {
    expect(defaultModeFor(BEFORE, true)).toBe("dark");
    expect(defaultModeFor(AFTER, true)).toBe("light");
    expect(defaultModeFor(LIGHT_DEFAULT_SINCE, true)).toBe("light");
  });

  it("flag on: a missing or bad join date gets dark, the safe side", () => {
    expect(defaultModeFor(null, true)).toBe("dark");
    expect(defaultModeFor(undefined, true)).toBe("dark");
    expect(defaultModeFor("not a date", true)).toBe("dark");
    expect(joinedAfterCutover("")).toBe(false);
  });

  it("flag off: every member gets dark, as before", () => {
    expect(defaultModeFor(BEFORE, false)).toBe("dark");
    expect(defaultModeFor(AFTER, false)).toBe("dark");
    expect(asksModeQuestion(AFTER, false)).toBe(false);
  });

  it("only a new member gets the question, and only with the flag on", () => {
    expect(asksModeQuestion(AFTER, true)).toBe(true);
    expect(asksModeQuestion(BEFORE, true)).toBe(false);
    expect(asksModeQuestion(null, true)).toBe(false);
  });
});

describe("the bind applies the default to an account with no saved mode", () => {
  it("flag on: an existing member with no saved mode still opens in dark", () => {
    const { shown, first } = open(BEFORE, true);
    expect(shown).toBe("dark");
    expect(ls.getItem(`${MODE_STORAGE_KEY}:${SCOPE}`)).toBe("dark");
    expect(first).toEqual({ mode: "dark", chosen: false });
  });

  it("flag on: a new member with no saved mode opens in light", () => {
    const { shown, first } = open(AFTER, true);
    expect(shown).toBe("light");
    expect(ls.getItem(`${MODE_STORAGE_KEY}:${SCOPE}`)).toBe("light");
    expect(first).toEqual({ mode: "light", chosen: false });
  });

  it("flag off: a new member with no saved mode opens in dark, as before", () => {
    const { shown, first } = open(AFTER, false);
    expect(shown).toBe("dark");
    expect(first).toBeNull();
  });

  it("flag on: a saved mode always wins over the default", () => {
    ls.setItem(`${MODE_STORAGE_KEY}:${SCOPE}`, "dark");
    const { shown, first } = open(AFTER, true);
    expect(shown).toBe("dark");
    expect(first).toBeNull();
  });

  it("flag on: a second load of the same account changes nothing", () => {
    open(AFTER, true);
    __newAppearanceTabForTests();
    const again = open(AFTER, true);
    expect(again.first).toBeNull();
    expect(themeStorage.getMode()).toBe("light");
  });
});

describe("the sign-up answer", () => {
  it("the first bind takes the answer into the account, and deletes it", () => {
    saveModeChoice("dark");
    const { shown, first } = open(AFTER, true);
    expect(shown).toBe("dark");
    expect(first).toEqual({ mode: "dark", chosen: true });
    expect(ls.getItem(`${MODE_STORAGE_KEY}:${SCOPE}`)).toBe("dark");
    expect(ls.getItem(MODE_CHOICE_KEY)).toBeNull();
  });

  it("the boot script paints the answer when no pointer names an account", () => {
    saveModeChoice("dark");
    const documentElement = { style: { setProperty: () => {} } };
    new Function("window", "document", themeBootScript())({ localStorage: ls }, { documentElement });
    expect(ls.getItem(MODE_STORAGE_KEY)).toBe("dark");
  });

  it("a sign-out deletes an answer that no bind took", () => {
    saveModeChoice("dark");
    clearAppearanceForAccounts([EMAIL]);
    expect(ls.getItem(MODE_CHOICE_KEY)).toBeNull();
  });
});
