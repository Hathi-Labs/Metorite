/**
 * The rules of the capture line (WS-64 PF-3, `one_projects_app.md` §9f.6):
 * the late answer, the pick that wins, the words of the line and the request.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { dueInstantForDay } from "@/app/projects/lib/quickAdd";

import {
  type GuessAnswer,
  type LineInput,
  GUESS_LIMIT_MS,
  GUESS_WAIT_MS,
  askGuess,
  dayChoices,
  dayInWords,
  dayLabel,
  filingBody,
  filingWords,
  guessText,
  isFragmentOf,
  linesOf,
  lineOf,
  personNamed,
  personWords,
  pickFor,
  typedDay,
} from "./captureLine";

// Wednesday, 30 December 2026.
const NOW = new Date(2026, 11, 30, 15, 0);
const SITE = { id: "p1", name: "Website redesign" };
const OPS = { id: "p2", name: "Ops" };
const HR = { id: "p3", name: "HR" };
const RAVI = { email: "ravi@x.test", name: "Ravi Kumar" };
const ASHA = { email: "asha@x.test", name: "Asha Rao" };
const guess = (over: Partial<GuessAnswer> = {}): GuessAnswer => ({
  strength: "strong", project: SITE, why: { kind: "name", words: ["website"] }, others: [], ...over,
});
const line = (over: Partial<LineInput> = {}) =>
  lineOf({ title: "fix the site", asked: "fix the site", hash: null, guess: null, pick: {}, named: null, me: "me@x.test", now: NOW, ...over });

describe("where the task goes", () => {
  it("a strong guess names the project, and no guess goes to To sort", () => {
    expect(line({ guess: { text: "fix the site", answer: guess() } }).project).toEqual({ ...SITE, kind: "project" });
    expect(line().project).toBeNull();
  });

  it("an answer for an older text is dropped", () => {
    const late = line({ guess: { text: "fix the", answer: guess() } });
    expect(late.project).toBeNull();
    expect(late.offers).toEqual([]);
  });

  it("a weak guess never files, and it offers two projects at most", () => {
    const weak = line({ guess: { text: "fix the site", answer: guess({ strength: "weak", others: [OPS, HR] }) } });
    expect(weak.project).toBeNull();
    expect(weak.offers).toEqual([SITE, OPS]);
    expect(filingBody(weak)).toBeNull();
  });

  it("the member's pick wins over the guess and the # token, also a pick of To sort", () => {
    const g = { text: "fix the site", answer: guess() };
    const ops = { ...OPS, kind: "project" as const };
    expect(line({ guess: g, pick: { project: ops } }).project).toEqual(ops);
    expect(line({ guess: g, hash: { ...HR, kind: "project" }, pick: { project: null } })).toMatchObject({ project: null, offers: [] });
    expect(line({ guess: g, hash: { ...HR, kind: "project" } }).project?.id).toBe("p3");
  });

  it("the log word says what the member did with a strong guess", () => {
    const g = { text: "fix the site", answer: guess() };
    const ops = { ...OPS, kind: "project" as const };
    expect(line({ guess: g }).filed).toBe("kept");
    expect(line({ guess: g, pick: { project: { ...SITE, kind: "project" } } }).filed).toBe("kept");
    expect(line({ guess: g, pick: { project: ops } }).filed).toBe("changed");
    expect(line({ guess: g, pick: { project: null } }).filed).toBe("changed");
    // The text changed after the pick, so the guess is gone. The pick still counts.
    expect(line({ pick: { project: ops, overruled: true } }).filed).toBe("changed");
    expect(line({ pick: { project: ops } }).filed).toBe("none");
    expect(line({ guess: { text: "fix the site", answer: guess({ strength: "weak" }) } }).filed).toBe("none");
  });

  it("the guess reads 500 characters", () => {
    expect(guessText(`  ${"x".repeat(600)}`)).toHaveLength(500);
  });
});

describe("asking for the guess (item 4)", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());
  const seen = () => ({ answer: vi.fn(), off: vi.fn(), isOff: (e: unknown) => e === 404 });

  it("waits for a pause, and a new key drops the wait", async () => {
    const send = vi.fn(async () => guess());
    const on = seen();
    const stop = askGuess("fix", send, on);
    await vi.advanceTimersByTimeAsync(GUESS_WAIT_MS - 1);
    stop();
    await vi.advanceTimersByTimeAsync(5000);
    expect(send).not.toHaveBeenCalled();
    askGuess("fix the site", send, on);
    await vi.advanceTimersByTimeAsync(GUESS_WAIT_MS);
    expect(on.answer).toHaveBeenCalledTimes(1);
    expect(on.answer).toHaveBeenCalledWith({ text: "fix the site", answer: guess() });
  });

  it("an answer after the stop or after the limit never lands, and the request is cancelled", async () => {
    for (const end of ["stop", "limit"]) {
      let done: (a: GuessAnswer) => void = () => {};
      let signal: AbortSignal | undefined;
      const on = seen();
      const stop = askGuess("fix", (_t, s) => { signal = s; return new Promise((r) => { done = r; }); }, on);
      await vi.advanceTimersByTimeAsync(GUESS_WAIT_MS);
      if (end === "stop") stop();
      else await vi.advanceTimersByTimeAsync(GUESS_LIMIT_MS);
      expect(signal?.aborted, end).toBe(true);
      done(guess());
      await vi.advanceTimersByTimeAsync(0);
      expect(on.answer, end).not.toHaveBeenCalled();
    }
  });

  it("only the flag turns the line off, and another failure is one lost guess", async () => {
    for (const [err, off] of [[404, 1], [500, 0]] as const) {
      const on = seen();
      askGuess("fix", () => Promise.reject(err), on);
      await vi.advanceTimersByTimeAsync(GUESS_WAIT_MS);
      expect(on.off, String(err)).toHaveBeenCalledTimes(off);
      expect(on.answer).not.toHaveBeenCalled();
    }
  });
});

describe("the person", () => {
  const who = (text: string, people: { email: string; name: string }[]) => personNamed(personWords(text), people);
  const at = { project: { ...SITE, kind: "project" as const } };

  it("reads a name after @, ask, tell or remind, and no other word", () => {
    expect(personWords("send the plan @Ravi today")).toEqual({ first: "Ravi", second: "today", strict: false });
    expect(personWords("Ask Ravi Kumar for the plan")).toEqual({ first: "Ravi", second: "Kumar", strict: true });
    expect(personWords("tell Asha")).toEqual({ first: "Asha", second: "", strict: true });
    for (const t of ["remind me to call", "ask the team", "mail a@b.com", "Ravi has the plan", "task Ravi", "Do not tell Ravi about the party", "don't remind Asha"]) {
      expect(personWords(t), t).toBeNull();
    }
  });

  it("names one person or nobody", () => {
    const two = [RAVI, { email: "r2@x.test", name: "Ravi Shah" }];
    expect(who("send it @Ravi today", [RAVI, ASHA])).toEqual(RAVI);
    expect(who("ask ravi kumar", two)).toEqual(RAVI);
    expect(who("ask Ravi", two)).toBeNull();
    expect(who("ask Rav", [RAVI])).toBeNull();
    expect(who("ask José", [{ email: "j@x.test", name: "Jose Luis" }])?.email).toBe("j@x.test");
  });

  it("a second name that is not the member's names nobody", () => {
    const patel = [{ email: "p@x.test", name: "Ravi Patel" }];
    for (const t of ["ask Ravi Shankar about it", "ask ravi shankar about it", "ask RAVI SHANKAR", "@Ravi Kumar check it", "ask Ravi S"]) {
      expect(who(t, patel), t).toBeNull();
    }
    for (const t of ["ask Ravi", "ask Ravi about it", "ASK RAVI ABOUT IT", "tell ravi Friday", "ask Ravi P", "@ravi patel", "@ravi check the pump",
      "remind Ravi next week", "tell Ravi we are late", "ask Ravi regarding the pump", "remind Ravi soon", "ask Ravi check the pump"]) {
      expect(who(t, patel)?.email, t).toBe("p@x.test");
    }
  });

  it("has an effect only in a company project, and I am never another person", () => {
    expect(line({ named: RAVI, pick: at })).toMatchObject({ person: RAVI, waitingPerson: null });
    expect(line({ named: RAVI })).toMatchObject({ person: null, waitingPerson: RAVI });
    expect(line({ named: RAVI, pick: { project: { id: "a1", name: "Home", kind: "area" } } }).person).toBeNull();
    expect(line({ named: { email: "ME@x.test", name: "Me" }, pick: at }).person).toBeNull();
    expect(line({ named: RAVI, pick: { ...at, person: null } }).person).toBeNull();
    expect(line({ named: RAVI, pick: { ...at, person: ASHA } }).person).toEqual(ASHA);
  });
});

describe("the date", () => {
  it.each([
    ["ship it today", "2026-12-30"], ["call tonight", "2026-12-30"], ["Tomorrow: the invoice", "2026-12-31"],
    ["day after tomorrow", "2027-01-01"], ["plan next week", "2027-01-04"], ["send it Friday", "2027-01-01"],
    ["send it on wednesday", "2027-01-06"], ["next Friday", "2027-01-08"], ["next monday", "2027-01-04"],
  ])("%s", (text, day) => expect(dayInWords(text, NOW)).toBe(day));

  it.each(["every Monday", "every other Monday standup", "last Friday", "the bug from previous Tuesday", "Send Monday's minutes", "Plan the Black Friday sale", "the Monday.com export", "move Friday to Monday", "Sundays", "no date"])(
    "%s names no day", (text) => expect(dayInWords(text, NOW)).toBeNull());

  it("a half-typed year is no day, and a far day shows its year", () => {
    for (const v of ["", "0002-01-15", "0020-01-15", "0202-01-15"]) expect(typedDay(v), v).toBeNull();
    expect(typedDay("2027-01-15")).toBe("2027-01-15");
    expect(dayLabel("2029-01-15", NOW)).toContain("2029");
    expect(dayLabel("2027-01-15", NOW)).not.toContain("2027");
  });

  it("offers each day once, also on a Sunday", () => {
    expect(dayChoices(NOW).map((c) => [c.label, c.day])).toEqual([["Today", "2026-12-30"], ["Tomorrow", "2026-12-31"], ["Next week", "2027-01-04"]]);
    expect(dayChoices(new Date(2026, 11, 27)).map((c) => c.label)).toEqual(["Today", "Tomorrow"]);
  });

  it("a pick wins over the words, also a pick of no date", () => {
    expect(line({ title: "ship it today" }).day).toBe("2026-12-30");
    expect(line({ title: "ship it today", pick: { day: null } }).day).toBeNull();
    expect(line({ title: "ship it today", pick: { day: "2027-02-01" } }).day).toBe("2027-02-01");
    expect([dayLabel("2026-12-30", NOW), dayLabel("2026-12-31", NOW)]).toEqual(["Today", "Tomorrow"]);
  });
});

describe("a pick belongs to its text", () => {
  it("an empty box drops the pick, so it never reaches the next capture", () => {
    const pick = { person: RAVI, day: null, overruled: true };
    expect(pickFor(pick, "fix it")).toBe(pick);
    expect(pickFor(pick, "  ")).toEqual({});
  });

  it("the pick of a fragment that was the whole text waits for the title", () => {
    const pick = { project: { ...SITE, kind: "project" as const }, waits: true };
    expect(pickFor(pick, "")).toBe(pick);
    const typed = pickFor(pick, "f");
    expect(typed).toEqual({ project: pick.project });
    expect(pickFor(typed, "")).toEqual({});
  });

  it("only a fragment that found the project leaves the text", () => {
    expect(isFragmentOf("web", "Website redesign")).toBe(true);
    expect(isFragmentOf("", "Website redesign")).toBe(true);
    expect(isFragmentOf("42 on the pump", "Pump upkeep")).toBe(false);
    expect(isFragmentOf("Pumps and order parts", "Pumps")).toBe(false);
    expect(isFragmentOf("web red", "Website redesign")).toBe(true);
  });
});

describe("the request and its words", () => {
  const at = { project: { ...SITE, kind: "project" as const } };

  it("my task is Next, and a task for another person is Waiting (D274)", () => {
    expect(filingBody(line({ pick: at }))).toEqual({ kind: "next", next_action: "fix the site", project_id: "p1", filed: "none" });
    expect(filingBody(line({ pick: { ...at, person: RAVI, day: "2027-01-01" } }))).toEqual({
      kind: "delegate", next_action: "fix the site", project_id: "p1", filed: "none",
      due_at: dueInstantForDay("2027-01-01"), assignee: { name: "Ravi Kumar", email: "ravi@x.test" },
    });
  });

  it("an Area takes no such request, because it stays private", () => {
    expect(filingBody(line({ pick: { project: { id: "a1", name: "Home", kind: "area" } } }))).toBeNull();
  });

  it("the toast says where it goes, for whom, and where Undo leaves it", () => {
    const w = filingWords(line({ pick: { ...at, person: RAVI } }), "A reminder is set for 3 pm today.");
    expect(w.waiting).toEqual({ title: "Goes to Website redesign for Ravi Kumar", description: "A reminder is set for 3 pm today. Undo keeps it in To sort." });
    expect(w.done.title).toBe("Added to Website redesign for Ravi Kumar");
  });
});

describe("many lines (item 9)", () => {
  it("takes the list marks off, and keeps a number that belongs to the title", () => {
    expect(linesOf("- Fix the pump\r\n\n* [ ] Call Asha\n1. Order parts\n2) Pay rent\n2 pumps to order\n#web hero\n  "))
      .toEqual(["Fix the pump", "Call Asha", "Order parts", "Pay rent", "2 pumps to order", "#web hero"]);
  });

  it("never asks more than 4 guesses at one time, and asks each one in the end", async () => {
    vi.useFakeTimers();
    const open: (() => void)[] = [];
    const send = vi.fn(() => new Promise<GuessAnswer>((r) => open.push(() => r({ strength: "none", project: null, why: "", others: [] } as never))));
    const on = { answer: vi.fn(), off: vi.fn(), isOff: () => false };
    const stops = Array.from({ length: 7 }, (_, i) => askGuess(`line ${i}`, send, on));
    await vi.advanceTimersByTimeAsync(300);
    expect(send).toHaveBeenCalledTimes(4);
    stops[4](); // A row that was removed asks nothing, and gives its place on.
    while (open.length) {
      open.shift()!();
      await vi.advanceTimersByTimeAsync(0);
    }
    expect(send).toHaveBeenCalledTimes(6);
    expect(on.answer).toHaveBeenCalledTimes(6);
    vi.useRealTimers();
  });
});
