import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { __resetWelcomeForTests, welcomeOpen } from "@/lib/shell/welcomeSteps";

import { themeBootScript } from "./boot";
import { LIGHT_DEFAULT_SINCE, asksModeQuestion, defaultModeFor, joinedAfterCutover } from "./defaultMode";
import {
  MODE_HOLD_MS,
  __resetModeQuestionForTests,
  answerModeQuestion,
  holdModeQuestion,
  modeQuestionOpen,
  modeQuestionPending,
  settleModeQuestion,
} from "./modeQuestion";
import { clearAppearanceForAccounts, reconcileAppearanceScope } from "./scope";
import {
  MODE_ASKED_PREFIX,
  MODE_CHOICE_PAINTED_KEY,
  MODE_FALLBACK_KEY,
  MODE_CHOICE_PREFIX,
  MODE_STORAGE_KEY,
  __newAppearanceTabForTests,
  emailMark,
  markModeAsked,
  modeAnswerHere,
  modeAskedHere,
  saveModeChoice,
  themeStorage,
} from "./storage";
import { useAppearanceStore } from "./store";
import { __resetAppearanceSyncForTests, noteMemberMode, startAppearanceSync } from "./syncAppearance";
import type { ThemeMode } from "./types";

/**
 * THEME-1 (task 4966): the default colour mode keys on the join date, and
 * "Light or dark?" asks only a member who never answered.
 *
 * This is the fence that `defaultMode.ts` names. It proves the owner's rule 3:
 * an existing member with no saved mode still opens in dark when the design
 * refresh flag is on. A new member opens in light. With the flag off,
 * nothing changes. It also fences the rule of `modeQuestion.ts`.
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
const OTHER = "x@two.test";
const ORG = "org-1";
const SCOPE = `${EMAIL}|${ORG}`;
const BEFORE = "2025-06-01T10:00:00+00:00";
const AFTER = "2026-12-10T10:00:00+00:00";
const STAMP = "2026-12-11T10:00:00.000Z";
const saved = (scope = SCOPE) => ls.getItem(`${MODE_STORAGE_KEY}:${scope}`);

type Call = { method: string; body: unknown };
let calls: Call[];

/** Stub `fetch`: the GET answers `reply()`, a PUT answers 200. */
function stubFetch(reply: () => Promise<Response> | Response) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      if (method === "PUT") return new Response("{}", { status: 200 });
      return reply();
    }),
  );
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const puts = () => calls.filter((c) => c.method === "PUT");
const NO_COPY = { mode: null, density: null, accent: null, updated_at: null };

/** A new page: storage stays, the module state of the page goes. */
function newPage(): void {
  __newAppearanceTabForTests();
  __resetAppearanceSyncForTests();
  __resetModeQuestionForTests();
  __resetWelcomeForTests();
  useAppearanceStore.setState({ userDensity: null, accent: null, orgDensity: "default", allowUserOverride: true });
}

beforeEach(() => {
  ls = memoryStorage();
  g.localStorage = ls;
  g.window = globalThis;
  stubFetch(() => json(NO_COPY));
  newPage();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  newPage();
  delete g.localStorage;
  delete g.window;
});

type Page = { shown: ThemeMode | null; painted: boolean; chosen: ThemeMode | null };

/**
 * The bind, as `ThemeProvider` does it: bind the account, with the member's
 * default when the flag is on, and hold the question.
 */
function bind(joinedAt: string | null, refresh: boolean, email = EMAIL): Page {
  const page: Page = { shown: null, painted: false, chosen: null };
  reconcileAppearanceScope(email, ORG, {
    rehydrate: () => {},
    setMode: (m) => (page.shown = m),
    ...(refresh
      ? {
          fallbackMode: defaultModeFor(joinedAt, refresh),
          paintMode: (m: ThemeMode) => {
            page.shown = m;
            page.painted = true;
          },
          onChosen: (m: ThemeMode) => {
            page.chosen = m;
            noteMemberMode(m);
          },
        }
      : {}),
  });
  if (refresh) holdModeQuestion({ email, organizationId: ORG, joinedAt, refresh });
  return page;
}

/** The server read after the bind, as `ThemeProvider` does it. */
async function read(page: Page, joinedAt: string | null, refresh = true, email = EMAIL): Promise<boolean> {
  const got = await startAppearanceSync(email, ORG, { setMode: (m) => (page.shown = m) });
  return settleModeQuestion({ email, organizationId: ORG, joinedAt, refresh }, got, (m) => (page.shown = m));
}

/** A whole page load: the bind, then the read. */
async function load(joinedAt: string | null, refresh = true, email = EMAIL): Promise<Page & { asked: boolean }> {
  const page = bind(joinedAt, refresh, email);
  const asked = await read(page, joinedAt, refresh, email);
  return { ...page, asked };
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

  it("only a new member can get the question, and only with the flag on", () => {
    expect(asksModeQuestion(AFTER, true)).toBe(true);
    expect(asksModeQuestion(BEFORE, true)).toBe(false);
    expect(asksModeQuestion(null, true)).toBe(false);
  });
});

describe("the bind applies the default to an account with no saved mode", () => {
  it("flag on: an existing member with no saved mode still opens in dark", () => {
    const page = bind(BEFORE, true);
    expect(page.shown).toBe("dark");
    // P2-4: the default paints, and is not saved as the member's mode.
    expect(saved()).toBeNull();
    expect(page.chosen).toBeNull();
  });

  it("flag on: a new member with no saved mode opens in light, and the default is not saved", () => {
    const page = bind(AFTER, true);
    expect(page.shown).toBe("light");
    expect(page.painted).toBe(true);
    expect(saved()).toBeNull();
  });

  it("flag off: a new member with no saved mode opens in dark, as before", () => {
    const page = bind(AFTER, false);
    expect(page.shown).toBe("dark");
    expect(page.painted).toBe(false);
  });

  it("flag on: a saved mode always wins over the default", () => {
    ls.setItem(`${MODE_STORAGE_KEY}:${SCOPE}`, "dark");
    const page = bind(AFTER, true);
    expect(page.shown).toBe("dark");
    expect(page.painted).toBe(false);
  });

  it("P2-4: a failed join-date read saves no dark, and a later good read gets light and the question", async () => {
    const lost = await load(null);
    expect(lost.shown).toBe("dark");
    expect(lost.asked).toBe(false);
    expect(saved()).toBeNull();
    newPage();
    const next = await load(AFTER);
    expect(next.shown).toBe("light");
    expect(next.asked).toBe(true);
  });
});

describe("the mirror saves a choice, never a default (P2-4)", () => {
  beforeEach(() => {
    ls.setItem("cc-appearance-scope", SCOPE);
  });

  it("with choiceOnly, the default of next-themes with an empty bare key is not saved", () => {
    themeStorage.mirrorMode("dark", { choiceOnly: true });
    expect(saved()).toBeNull();
    ls.setItem(MODE_STORAGE_KEY, "dark");
    themeStorage.mirrorMode("dark", { choiceOnly: true });
    expect(saved()).toBe("dark");
  });

  it("a paint of a default is not saved, and the next choice is", () => {
    ls.setItem(MODE_STORAGE_KEY, "light");
    themeStorage.paintOnly("light");
    themeStorage.mirrorMode("light", { choiceOnly: true });
    expect(saved()).toBeNull();
    themeStorage.mirrorMode("light", { choiceOnly: true });
    expect(saved()).toBe("light");
  });

  it("flag off: the mirror saves as before", () => {
    themeStorage.mirrorMode("dark");
    expect(saved()).toBe("dark");
  });
});

describe("the sign-up answer is keyed to the email (P2-6)", () => {
  it("the first bind of that email takes the answer into the account, and deletes it", () => {
    saveModeChoice(EMAIL, "dark");
    const page = bind(AFTER, true);
    expect(page.shown).toBe("dark");
    expect(page.chosen).toBe("dark");
    expect(saved()).toBe("dark");
    expect(ls.getItem(`${MODE_CHOICE_PREFIX}${EMAIL}`)).toBeNull();
    expect(modeAskedHere(EMAIL)).toBe(true);
  });

  it("the email matches in any case", () => {
    saveModeChoice(" M@One.Test ", "dark");
    expect(bind(AFTER, true).chosen).toBe("dark");
  });

  it("a bind of another email never takes the answer, and leaves it in place", () => {
    saveModeChoice(OTHER, "dark");
    const page = bind(AFTER, true);
    expect(page.chosen).toBeNull();
    expect(page.shown).toBe("light");
    expect(ls.getItem(`${MODE_CHOICE_PREFIX}${OTHER}`)).toBe("dark");
  });

  it("the boot script paints the one answer when no pointer names an account", () => {
    saveModeChoice(EMAIL, "dark");
    const documentElement = { style: { setProperty: () => {} } };
    new Function("window", "document", themeBootScript(true))({ localStorage: ls }, { documentElement });
    expect(ls.getItem(MODE_STORAGE_KEY)).toBe("dark");
  });

  it("the boot script paints no answer when two emails left one", () => {
    saveModeChoice(EMAIL, "dark");
    saveModeChoice(OTHER, "dark");
    const documentElement = { style: { setProperty: () => {} } };
    new Function("window", "document", themeBootScript(true))({ localStorage: ls }, { documentElement });
    expect(ls.getItem(MODE_STORAGE_KEY)).toBeNull();
  });

  it("a sign-out deletes the answer of that email only", () => {
    saveModeChoice(EMAIL, "dark");
    saveModeChoice(OTHER, "light");
    clearAppearanceForAccounts([EMAIL]);
    expect(ls.getItem(`${MODE_CHOICE_PREFIX}${EMAIL}`)).toBeNull();
    expect(ls.getItem(`${MODE_CHOICE_PREFIX}${OTHER}`)).toBe("light");
  });
});

describe("the question asks only a member who never answered (P1-A)", () => {
  it("a new member who never answered gets it once the read settles, not before", async () => {
    let answer: (r: Response) => void = () => {};
    stubFetch(() => new Promise<Response>((r) => (answer = r)));
    const page = bind(AFTER, true);
    expect(modeQuestionOpen()).toBe(false);
    expect(modeQuestionPending()).toBe(true);
    const asked = read(page, AFTER);
    await Promise.resolve();
    expect(modeQuestionOpen()).toBe(false);
    answer(json(NO_COPY));
    expect(await asked).toBe(true);
    expect(modeQuestionOpen()).toBe(true);
  });

  it("the feature off (404) settles the read, and a new member gets it", async () => {
    stubFetch(() => new Response("", { status: 404 }));
    expect((await load(AFTER)).asked).toBe(true);
  });

  it("a failed read asks nothing in this page, and lets the hold go", async () => {
    stubFetch(() => new Response("", { status: 500 }));
    expect((await load(AFTER)).asked).toBe(false);
    expect(modeQuestionPending()).toBe(false);
  });

  it("no question when the server copy has a mode, and the copy shows and saves", async () => {
    stubFetch(() => json({ mode: "dark", density: null, accent: null, updated_at: STAMP }));
    const page = await load(AFTER);
    expect(page.asked).toBe(false);
    expect(page.shown).toBe("dark");
    expect(saved()).toBe("dark");
    expect(puts()).toHaveLength(0);
  });

  it("no question after an answer, a sign-out and a new sign-in", async () => {
    const first = await load(AFTER);
    expect(first.asked).toBe(true);
    themeStorage.setMode("dark");
    answerModeQuestion("dark");
    clearAppearanceForAccounts([EMAIL]);
    expect(saved()).toBeNull();
    newPage();
    const again = await load(AFTER);
    expect(again.asked).toBe(false);
    expect(modeQuestionPending()).toBe(false);
  });

  it("a sign-out keeps the marker, and the marker holds no address", () => {
    markModeAsked(EMAIL, "light");
    clearAppearanceForAccounts([EMAIL]);
    expect(modeAskedHere(EMAIL)).toBe(true);
    const keys = Array.from({ length: ls.length }, (_, i) => ls.key(i) ?? "");
    expect(keys).toContain(`${MODE_ASKED_PREFIX}${emailMark(EMAIL)}`);
    expect(keys.some((k) => k.includes(EMAIL))).toBe(false);
  });

  it("a founder who answered at sign-up never sees it", async () => {
    saveModeChoice(EMAIL, "light");
    markModeAsked(EMAIL, "light");
    const page = await load(AFTER);
    expect(page.asked).toBe(false);
    expect(page.chosen).toBe("light");
    expect(modeQuestionPending()).toBe(false);
  });

  it("a founder who lost the page before the bind still never sees it", async () => {
    markModeAsked(EMAIL, "light");
    expect((await load(AFTER)).asked).toBe(false);
  });

  it("an existing member never gets it", async () => {
    expect((await load(BEFORE)).asked).toBe(false);
  });

  it("flag off: nobody gets it", async () => {
    expect((await load(AFTER, false)).asked).toBe(false);
    expect(modeQuestionPending()).toBe(false);
  });

  it("an answer in this browser stops the question at the next load", async () => {
    await load(AFTER);
    themeStorage.setMode("light");
    answerModeQuestion("light");
    newPage();
    expect((await load(AFTER)).asked).toBe(false);
  });

  it("held or open, it counts in the one first sign-in signal", async () => {
    let answer: (r: Response) => void = () => {};
    stubFetch(() => new Promise<Response>((r) => (answer = r)));
    const page = bind(AFTER, true);
    expect(welcomeOpen()).toBe(true);
    const asked = read(page, AFTER);
    answer(json(NO_COPY));
    await asked;
    expect(welcomeOpen()).toBe(true);
    answerModeQuestion("light");
    expect(welcomeOpen()).toBe(false);
  });

  it("a read that hangs lets the hold go, and the late answer opens nothing", async () => {
    vi.useFakeTimers();
    let answer: (r: Response) => void = () => {};
    stubFetch(() => new Promise<Response>((r) => (answer = r)));
    const page = bind(AFTER, true);
    const asked = read(page, AFTER);
    vi.advanceTimersByTime(MODE_HOLD_MS);
    expect(modeQuestionPending()).toBe(false);
    answer(json(NO_COPY));
    expect(await asked).toBe(false);
    expect(modeQuestionOpen()).toBe(false);
  });
});

describe("a slow server read cannot lose a saved mode (P1-B)", () => {
  it("the dialog stays shut while the read is out, and the server copy's mode wins", async () => {
    let answer: (r: Response) => void = () => {};
    stubFetch(() => new Promise<Response>((r) => (answer = r)));
    const page = bind(AFTER, true);
    expect(page.shown).toBe("light");
    const asked = read(page, AFTER);
    // No dialog, so no close can write light before the read lands.
    expect(modeQuestionOpen()).toBe(false);
    answer(json({ mode: "dark", density: null, accent: null, updated_at: STAMP }));
    expect(await asked).toBe(false);
    expect(page.shown).toBe("dark");
    expect(saved()).toBe("dark");
    expect(puts()).toHaveLength(0);
  });
});

/** Run the boot script against `ls`, as the page does before paint. */
function boot(refresh: boolean): void {
  const documentElement = { style: { setProperty: () => {} } };
  new Function("window", "document", themeBootScript(refresh))({ localStorage: ls }, { documentElement });
}

const MARK = () => `${MODE_ASKED_PREFIX}${emailMark(EMAIL)}`;

describe("the marker keeps the answer over a sign-out (review round 2, P1)", () => {
  it("PKG-20 off: an answer in the dialog survives a sign-out, and the next load saves and shows it", async () => {
    stubFetch(() => new Response("", { status: 404 }));
    const first = await load(AFTER);
    expect(first.asked).toBe(true);
    themeStorage.setMode("dark");
    answerModeQuestion("dark");
    expect(modeAnswerHere(EMAIL)).toBe("dark");
    clearAppearanceForAccounts([EMAIL]);
    expect(saved()).toBeNull();
    newPage();
    const again = await load(AFTER);
    expect(again.asked).toBe(false);
    expect(again.shown).toBe("dark");
    expect(again.painted).toBe(false);
    expect(saved()).toBe("dark");
    // The next boot paints dark before next-themes, so no light or dark flash.
    newPage();
    boot(true);
    expect(ls.getItem(MODE_STORAGE_KEY)).toBe("dark");
  });

  it("PKG-20 off: a sign-up answer survives a sign-out too", async () => {
    stubFetch(() => new Response("", { status: 404 }));
    saveModeChoice(EMAIL, "dark");
    markModeAsked(EMAIL, "dark");
    expect((await load(AFTER)).chosen).toBe("dark");
    clearAppearanceForAccounts([EMAIL]);
    newPage();
    const again = await load(AFTER);
    expect(again.shown).toBe("dark");
    expect(saved()).toBe("dark");
  });

  it("a marker with a mode restores it at the bind, and sends nothing to the server", async () => {
    markModeAsked(EMAIL, "dark");
    const page = await load(AFTER);
    expect(page.shown).toBe("dark");
    expect(page.painted).toBe(false);
    expect(page.chosen).toBeNull();
    expect(page.asked).toBe(false);
    expect(saved()).toBe("dark");
    expect(puts()).toHaveLength(0);
  });

  it("a saved mode wins over the marker", () => {
    markModeAsked(EMAIL, "dark");
    ls.setItem(`${MODE_STORAGE_KEY}:${SCOPE}`, "light");
    expect(bind(AFTER, true).shown).toBe("light");
    expect(saved()).toBe("light");
  });

  it("a server copy with a mode wins over the marker", async () => {
    markModeAsked(EMAIL, "dark");
    stubFetch(() => json({ mode: "light", density: null, accent: null, updated_at: STAMP }));
    const page = await load(AFTER);
    expect(page.shown).toBe("light");
    expect(puts()).toHaveLength(0);
  });

  it("an old marker of \"1\" still stops the question, and paints the default", async () => {
    ls.setItem(MARK(), "1");
    expect(modeAskedHere(EMAIL)).toBe(true);
    expect(modeAnswerHere(EMAIL)).toBeNull();
    const page = await load(AFTER);
    expect(page.asked).toBe(false);
    expect(page.shown).toBe("light");
    expect(page.painted).toBe(true);
    expect(saved()).toBeNull();
  });

  it("the marker of another email restores nothing", () => {
    markModeAsked(OTHER, "dark");
    const page = bind(AFTER, true);
    expect(page.shown).toBe("light");
    expect(saved()).toBeNull();
  });

  it("flag off: the bind ignores the marker", () => {
    markModeAsked(EMAIL, "light");
    expect(bind(AFTER, false).shown).toBe("dark");
    expect(saved()).toBeNull();
  });

  it("a later choice in this browser replaces the answer in the marker", () => {
    ls.setItem("cc-appearance-scope", SCOPE);
    markModeAsked(EMAIL, "dark");
    ls.setItem(MODE_STORAGE_KEY, "light");
    themeStorage.mirrorMode("light", { choiceOnly: true });
    expect(modeAnswerHere(EMAIL)).toBe("light");
  });

  it("a choice of a member with no marker makes no marker", () => {
    ls.setItem("cc-appearance-scope", SCOPE);
    ls.setItem(MODE_STORAGE_KEY, "light");
    themeStorage.mirrorMode("light", { choiceOnly: true });
    expect(saved()).toBe("light");
    expect(modeAskedHere(EMAIL)).toBe(false);
  });

  it("flag off: the mirror never writes the marker", () => {
    ls.setItem("cc-appearance-scope", SCOPE);
    markModeAsked(EMAIL, "dark");
    themeStorage.mirrorMode("light");
    expect(ls.getItem(MARK())).toBe("dark");
  });
});

describe("a sign-up answer is never adopted into another email (review round 2, P2-6)", () => {
  it("the first bind of another email does not adopt the answer that the boot script copied", async () => {
    saveModeChoice(OTHER, "dark");
    boot(true);
    expect(ls.getItem(MODE_STORAGE_KEY)).toBe("dark");
    expect(ls.getItem(MODE_CHOICE_PAINTED_KEY)).toBe("1");
    const page = await load(AFTER);
    expect(saved()).toBeNull();
    expect(page.shown).toBe("light");
    expect(page.asked).toBe(true);
    expect(ls.getItem(MODE_CHOICE_PAINTED_KEY)).toBeNull();
    expect(ls.getItem(`${MODE_CHOICE_PREFIX}${OTHER}`)).toBe("dark");
  });

  it("the first bind of the same email still takes its own answer", () => {
    saveModeChoice(EMAIL, "dark");
    boot(true);
    const page = bind(AFTER, true);
    expect(page.chosen).toBe("dark");
    expect(saved()).toBe("dark");
  });

  it("a legacy bare mode with no copy mark is still adopted, as before", () => {
    ls.setItem(MODE_STORAGE_KEY, "light");
    bind(BEFORE, true);
    expect(saved()).toBe("light");
  });

  it("a boot with a pointer deletes the copy mark", () => {
    ls.setItem(MODE_CHOICE_PAINTED_KEY, "1");
    ls.setItem("cc-appearance-scope", SCOPE);
    boot(true);
    expect(ls.getItem(MODE_CHOICE_PAINTED_KEY)).toBeNull();
  });
});

describe("flag off: the boot script is the same as before THEME-1 (review round 2, P2)", () => {
  it("it holds no THEME-1 key", () => {
    const off = themeBootScript(false);
    expect(off).not.toContain(MODE_CHOICE_PREFIX);
    expect(off).not.toContain(MODE_CHOICE_PAINTED_KEY);
    expect(off).not.toContain(MODE_FALLBACK_KEY);
    // The bytes of main: no brace around the removal.
    expect(off).toContain('if(m)ls.setItem("theme",m);else ls.removeItem("theme");}catch(e){}');
  });

  it("it is the flag-on script with the two THEME-1 parts taken out", () => {
    const on = themeBootScript(true)
      .split("\n")
      .filter((line) => !line.startsWith("else{"))
      .join("\n")
      .replace(`ls.removeItem(${JSON.stringify(MODE_CHOICE_PAINTED_KEY)});`, "")
      .replace(/else\{var f=ls\.getItem\([^;]*\);if\(f==="light"\)\{[^}]*\}else (ls\.removeItem\([^)]*\);)\}/, "else $1");
    expect(themeBootScript(false)).toBe(on);
  });

  it("it does not copy a sign-up answer, and does not touch the copy mark", () => {
    saveModeChoice(EMAIL, "dark");
    boot(false);
    expect(ls.getItem(MODE_STORAGE_KEY)).toBeNull();
    expect(ls.getItem(MODE_CHOICE_PAINTED_KEY)).toBeNull();
    ls.setItem(MODE_CHOICE_PAINTED_KEY, "1");
    ls.setItem("cc-appearance-scope", SCOPE);
    boot(false);
    expect(ls.getItem(MODE_CHOICE_PAINTED_KEY)).toBe("1");
  });
});

describe("THEME-1b: a new member who has not answered paints light on the first frame", () => {
  const FALLBACK = `${MODE_FALLBACK_KEY}:${SCOPE}`;

  it("the bind of a new member remembers the light default, and does not save it as a mode", () => {
    bind(AFTER, true);
    expect(ls.getItem(FALLBACK)).toBe("light");
    expect(saved()).toBeNull();
  });

  it("the fence: the bind of an existing member remembers nothing, so it opens in dark", () => {
    bind(BEFORE, true);
    expect(ls.getItem(FALLBACK)).toBeNull();
    ls.setItem("cc-appearance-scope", SCOPE);
    boot(true);
    expect(ls.getItem(MODE_STORAGE_KEY)).toBeNull();
  });

  it("the boot script paints the remembered light default before React", () => {
    ls.setItem("cc-appearance-scope", SCOPE);
    ls.setItem(FALLBACK, "light");
    boot(true);
    expect(ls.getItem(MODE_STORAGE_KEY)).toBe("light");
    // It is still no saved mode of the account.
    expect(saved()).toBeNull();
  });

  it("a saved mode wins over the remembered default", () => {
    ls.setItem("cc-appearance-scope", SCOPE);
    ls.setItem(FALLBACK, "light");
    ls.setItem(`${MODE_STORAGE_KEY}:${SCOPE}`, "dark");
    boot(true);
    expect(ls.getItem(MODE_STORAGE_KEY)).toBe("dark");
  });

  it("a default that turns dark forgets the remembered light", () => {
    ls.setItem(FALLBACK, "light");
    bind(BEFORE, true);
    expect(ls.getItem(FALLBACK)).toBeNull();
  });

  it("flag off: the boot script ignores the remembered default", () => {
    ls.setItem("cc-appearance-scope", SCOPE);
    ls.setItem(FALLBACK, "light");
    boot(false);
    expect(ls.getItem(MODE_STORAGE_KEY)).toBeNull();
  });

  it("a sign-out clears the remembered default with the account", () => {
    ls.setItem(FALLBACK, "light");
    clearAppearanceForAccounts([EMAIL]);
    expect(ls.getItem(FALLBACK)).toBeNull();
  });

  it("the first mirror after the boot paint saves nothing, and a later choice saves", () => {
    ls.setItem("cc-appearance-scope", SCOPE);
    ls.setItem(FALLBACK, "light");
    boot(true);
    themeStorage.mirrorMode("light", { choiceOnly: true });
    expect(saved()).toBeNull();
    themeStorage.mirrorMode("dark", { choiceOnly: true });
    expect(saved()).toBe("dark");
  });
});

/**
 * AROH-10b (task 6046, aroh_look.md §2, decision 7): an Aroh build starts in
 * light mode. Metorite stays dark. A saved mode always wins. This is the
 * fence that `defaultModeOf` in `storage.ts` names.
 */
describe("AROH-10b: the default mode of the brand", () => {
  /** The theme modules of a build with `BRAND=<raw>`. */
  async function build(raw: string) {
    vi.resetModules();
    vi.stubEnv("NEXT_PUBLIC_BRAND", raw);
    const storage = await import("./storage");
    const mode = await import("./defaultMode");
    const scope = await import("./scope");
    return { storage, mode, scope };
  }
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.resetModules();
  });

  it("Metorite, an empty value and an unknown value stay dark", async () => {
    const { brandFor } = await import("../brand");
    const { defaultModeOf } = await import("./storage");
    for (const raw of [undefined, "", "metorite", "Metorite", "dewin"]) expect(defaultModeOf(brandFor(raw))).toBe("dark");
    expect(defaultModeOf(brandFor("aroh"))).toBe("light");
  });

  it("a Metorite build keeps the dark default at every seam", async () => {
    const { storage, mode } = await build("");
    expect(storage.DEFAULT_MODE).toBe("dark");
    expect(mode.defaultModeFor(null, false)).toBe("dark");
    expect(mode.defaultModeFor(BEFORE, true)).toBe("dark");
    expect(mode.defaultModeFor(AFTER, true)).toBe("light");
  });

  it("an Aroh build starts in light mode, with the refresh flag off or on, for a new and an old member", async () => {
    const { storage, mode } = await build("aroh");
    expect(storage.DEFAULT_MODE).toBe("light");
    for (const refresh of [false, true]) {
      for (const joined of [null, BEFORE, AFTER]) expect(mode.defaultModeFor(joined, refresh)).toBe("light");
    }
  });

  it("an Aroh build shows light to an account with no saved mode, and saves nothing", async () => {
    const { scope } = await build("aroh");
    let shown: ThemeMode | null = null;
    scope.reconcileAppearanceScope(EMAIL, ORG, { rehydrate: () => {}, setMode: (m) => (shown = m) });
    expect(shown).toBe("light");
    expect(saved()).toBeNull();
  });

  it("a member's saved mode still wins in an Aroh build", async () => {
    ls.setItem(`${MODE_STORAGE_KEY}:${SCOPE}`, "dark");
    const { scope } = await build("aroh");
    let shown: ThemeMode | null = null;
    scope.reconcileAppearanceScope(EMAIL, ORG, { rehydrate: () => {}, setMode: (m) => (shown = m) });
    expect(shown).toBe("dark");
    expect(saved()).toBe("dark");
  });

  it("next-themes reads the same default: Providers passes DEFAULT_MODE and names no mode itself", async () => {
    const { readFileSync } = await import("node:fs");
    const { fileURLToPath } = await import("node:url");
    const text = readFileSync(fileURLToPath(new URL("../../components/Providers.tsx", import.meta.url)), "utf8");
    expect(text).toContain("defaultTheme={DEFAULT_MODE}");
    expect(text).not.toMatch(/defaultTheme="(dark|light)"/);
  });
});
