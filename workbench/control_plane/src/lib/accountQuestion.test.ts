/**
 * `accountQuestion.ts`: a page with unsaved text asks before a switch of the account or a
 * sign-out (task 7249).
 *
 * Mutations: run the act before the answer, drop the `try` around a check, or drop the
 * `hosts === 0` arm, and a case here is red.
 */
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  answerLeave,
  askToLeave,
  hasUnsaved,
  LEAVE_MS,
  leaveAgreed,
  leaveFirst,
  mountQuestion,
  onUnsaved,
  questionOpen,
  takeBackLeave,
} from "./accountQuestion";

import { leaveAccount, resetAccountLeft } from "./accountLeave";

let unmount: () => void;
let offForm: () => void;
beforeEach(() => {
  unmount = mountQuestion();
  offForm = onUnsaved(() => true);
});
afterEach(() => {
  offForm();
  unmount();
  takeBackLeave();
});

describe("the question before the account changes", () => {
  it("Stay runs nothing", async () => {
    const act = vi.fn(async () => true);
    const asked = leaveFirst(act);
    expect(questionOpen()).toBe(true);
    answerLeave(false);
    expect(await asked).toBe(false);
    expect(act).not.toHaveBeenCalled();
    expect(leaveAgreed()).toBe(false);
  });

  it("Leave runs the act once, and the browser asks nothing more", async () => {
    const act = vi.fn(async () => {
      expect(leaveAgreed()).toBe(true);
    });
    const asked = leaveFirst(act);
    expect(act).not.toHaveBeenCalled();
    answerLeave(true);
    expect(await asked).toBe(true);
    expect(act).toHaveBeenCalledTimes(1);
    expect(leaveAgreed()).toBe(true);
  });

  it("an act that did not take the page away takes the Leave back", async () => {
    const refused = leaveFirst(async () => false);
    answerLeave(true);
    await refused;
    expect(leaveAgreed()).toBe(false);
    const failed = leaveFirst(async () => {
      throw new Error("offline");
    });
    answerLeave(true);
    await expect(failed).rejects.toThrow("offline");
    expect(leaveAgreed()).toBe(false);
  });

  // Mutation: let a "Leave" count for ever -> red.
  it("an act that never answers keeps the Leave for a short time only", async () => {
    vi.useFakeTimers();
    try {
      void leaveFirst(() => new Promise(() => {}));
      answerLeave(true);
      expect(leaveAgreed()).toBe(true);
      vi.advanceTimersByTime(LEAVE_MS);
      expect(leaveAgreed()).toBe(false);
      // The next press asks again.
      void askToLeave();
      expect(questionOpen()).toBe(true);
      answerLeave(false);
    } finally {
      vi.useRealTimers();
    }
  });

  it("a second press during the question does nothing", async () => {
    const first = askToLeave();
    expect(await askToLeave()).toBe(false);
    answerLeave(true);
    expect(await first).toBe(true);
  });

  // Mutation: ask again after a "Leave" -> red. "Stay" could not stop the act that runs.
  it("a second press after a Leave asks nothing more", async () => {
    void leaveFirst(() => new Promise(() => {}));
    answerLeave(true);
    expect(await askToLeave()).toBe(true);
    expect(questionOpen()).toBe(false);
  });

  // Mutation: drop `accountHasLeft` from `leaveAgreed` -> red.
  it("a Leave counts until the page is gone, once the page left its account", async () => {
    vi.useFakeTimers();
    try {
      void leaveFirst(() => new Promise(() => {}));
      answerLeave(true);
      leaveAccount();
      vi.advanceTimersByTime(LEAVE_MS * 2);
      expect(leaveAgreed()).toBe(true);
    } finally {
      resetAccountLeft();
      vi.useRealTimers();
    }
  });

  it("asks nothing with no unsaved text", async () => {
    offForm();
    expect(await askToLeave()).toBe(true);
    expect(questionOpen()).toBe(false);
  });
});

describe("a sign-out is always possible", () => {
  it("a check that throws counts as nothing to lose, and the next form still counts", async () => {
    offForm();
    offForm = onUnsaved(() => {
      throw new Error("boom");
    });
    expect(hasUnsaved()).toBe(false);
    expect(await askToLeave()).toBe(true);
    const off = onUnsaved(() => true);
    expect(hasUnsaved()).toBe(true);
    off();
  });

  it("with no dialog on the page, the act runs", async () => {
    unmount();
    expect(await askToLeave()).toBe(true);
    unmount = mountQuestion();
  });

  it("a dialog that leaves the page answers Stay, so no press waits for ever", async () => {
    const asked = askToLeave();
    unmount();
    expect(await asked).toBe(false);
    unmount = mountQuestion();
  });
});

describe("each act of the account menus asks first", () => {
  const read = (rel: string) => readFileSync(fileURLToPath(new URL(`../${rel}`, import.meta.url)), "utf8");
  const switcher = read("components/AccountSwitcher.tsx");

  it("the switch and the sign-out ask before their cover", () => {
    expect(switcher).toMatch(/if \(!asked && !\(await askToLeave\(\)\)\) return;\s*setError\(null\);\s*setSwitching\(o\.email\);/);
    expect(switcher).toMatch(/const signOut = async \(\) => \{\s*if \(!\(await askToLeave\(\)\)\) return;\s*setLeaving\(true\);/);
  });

  it("no press calls signOutAll or addAccount without the question", () => {
    expect(switcher).not.toMatch(/void (signOutAll|addAccount)\(/);
    expect(switcher).toMatch(/function leaveAll\(\): void \{\s*void leaveFirst\(\(\) => signOutAll\(\)\);\s*\}/);
    expect(switcher).toMatch(/function leaveToAdd\(\): void \{\s*void leaveFirst\(\(\) => addAccount\(\)\);\s*\}/);
    expect(switcher.match(/onClick=\{leaveAll\}/g)).toHaveLength(3);
    expect(switcher.match(/onClick=\{leaveToAdd\}/g)).toHaveLength(3);
    expect(read("components/Sidebar.tsx")).toMatch(/void leaveFirst\(\(\) => \{\s*clearOutbox\(\);/);
    expect(read("components/OtherAccountNotice.tsx")).toMatch(/void leaveFirst\(async \(\) => \{\s*const press = await pressSwitch\(/);
  });

  // Mutation: pass `{ asked: true }` to `pick` in `AccountSwitcher.tsx` -> red.
  it("only the other-account notice says that it asked already", () => {
    const callers = readdirSync(fileURLToPath(new URL("../", import.meta.url)), { recursive: true, encoding: "utf8" })
      .map((f) => f.replaceAll("\\", "/"))
      .filter((f) => /\.tsx?$/.test(f) && !f.includes(".test."))
      .filter((f) => {
        const code = read(f);
        return code.includes("useSwitchAccount") && /\basked:\s*true\b/.test(code);
      });
    expect(callers).toEqual(["components/OtherAccountNotice.tsx"]);
  });
});
