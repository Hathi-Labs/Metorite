/**
 * The words of Team chats (TC-4, `team_chats.md` §7.2 and §7.5): each code of
 * the contract has a sentence of ours, and no sentence holds a word that a
 * person outside this team does not use.
 */
import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import {
  COPIES_STAY,
  ERROR_CODES,
  FILES_NOT_BACK,
  SOMETHING_WRONG,
  cameInLine,
  dateRange,
  dayLine,
  erasesWords,
  errorWords,
  groupNotice,
  insightHeading,
  isShorter,
  joinNames,
  keepDays,
  keepLine,
  keepOf,
  leftOutLine,
  messageCount,
  removeWords,
  shortDate,
  whatIsKept,
  whoReads,
  zoneLine,
} from "./words";
import { UNLINK_LINE, disconnectWords, unlinkQuestion } from "./connect";

const APP = path.resolve(__dirname, "..");
const SPEC = path.resolve(__dirname, "../../../../../../project-docs/specs/team_chats.md");

/** A local time, so each test reads the same in each time zone. */
const at = (y: number, m: number, d: number, h = 10) => new Date(y, m - 1, d, h).toISOString();
const NOW = new Date(2026, 11, 11, 12);

describe("the sentence of each code", () => {
  /** The codes of "The answers" and of "The browser" of §7.2, from the spec itself. */
  function contractCodes(): string[] {
    const spec = readFileSync(SPEC, "utf-8");
    const part = spec.slice(spec.indexOf("**The answers.**"), spec.indexOf("1. Each route answers 404"));
    const lines = part.split("\n").filter((l) => /^- 4|^- 5|^The proxy|^\*\*The browser|proxy is/.test(l));
    const codes = lines.flatMap((l) => [...l.matchAll(/`([a-z][a-z_]+)`/g)].map((m) => m[1]));
    return [...new Set(codes)].filter((c) => !["emails", "zip_"].includes(c));
  }

  it("covers each code of the contract", () => {
    const codes = contractCodes();
    expect(codes).toEqual(expect.arrayContaining(["busy", "no_chat", "too_large", "search_timeout", "timeout"]));
    expect(codes.filter((c) => !ERROR_CODES.includes(c))).toEqual([]);
  });

  it("gives a sentence to a code that it does not know", () => {
    expect(errorWords("a_new_code")).toBe(SOMETHING_WRONG);
  });

  it("names the one person that a refusal is about", () => {
    expect(errorWords("unknown_reader", ["Priya"])).toBe(
      "Priya is not in your company. Take them off the list, and try again.",
    );
    expect(errorWords("unknown_reader", ["Priya", "Arun"])).toBe(
      "Someone on the list is not in your company. Take them off, and try again.",
    );
  });

  it("shows no code, no status and no id", () => {
    for (const code of ERROR_CODES) {
      const words = errorWords(code);
      expect(words, code).not.toContain("_");
      expect(words, code).not.toMatch(/\b[45]\d\d\b/);
      expect(words, code).toMatch(/[.]$/);
    }
  });
});

describe("plain words only (§7.5)", () => {
  const BANNED = /\b(?:channels?|import(?:s|ed|ing)?|pars(?:e|er|ing)|ingest\w*|retention|readers?|org|organi[sz]ation)\b/i;

  it("no sentence of an error holds a banned word", () => {
    expect(ERROR_CODES.map((c) => errorWords(c)).filter((w) => BANNED.test(w))).toEqual([]);
  });

  it("no sentence about the files holds a banned word (FILES-6b)", () => {
    const me = { email: "asha@x.test", name: "Asha" };
    const questions = [0, 1, 3].flatMap((n) => [disconnectWords(true, n), ...Object.values(unlinkQuestion(n))]);
    const said = [COPIES_STAY, FILES_NOT_BACK, UNLINK_LINE, groupNotice([me], me, true), ...questions];
    expect(said.filter((w) => BANNED.test(w))).toEqual([]);
  });

  it("no text of a component holds a banned word", () => {
    const bad: string[] = [];
    for (const file of readdirSync(path.join(APP, "components"))) {
      if (!file.endsWith(".tsx")) continue;
      const code = readFileSync(path.join(APP, "components", file), "utf-8").replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "");
      // The text of a tag, and the string of a prop that a person reads.
      for (const m of code.matchAll(/>\s*([^<>{}=;]+?)\s*<|(?:label|title|message|hint|placeholder|aria-label|body)[=:]\s*"([^"]+)"/g)) {
        const text = m[1] ?? m[2] ?? "";
        if (/\s/.test(text) && BANNED.test(text)) bad.push(`${file}: ${text}`);
      }
    }
    expect(bad).toEqual([]);
  });
});

describe("dates and counts", () => {
  it("writes the month as a word, and the year only when it helps", () => {
    expect(shortDate(at(2026, 3, 3), NOW)).toBe("3 Mar");
    expect(shortDate(at(2025, 3, 3), NOW)).toBe("3 Mar 2025");
    expect(dateRange(at(2026, 3, 3), at(2026, 12, 9), NOW)).toBe("3 Mar to 9 Dec");
    expect(dateRange(at(2025, 11, 3), at(2026, 2, 9), NOW)).toBe("3 Nov 2025 to 9 Feb 2026");
    expect(dateRange(at(2026, 3, 3, 8), at(2026, 3, 3, 18), NOW)).toBe("3 Mar");
  });

  it("says Today and Yesterday, and then the day", () => {
    expect(dayLine(at(2026, 12, 11, 1), NOW)).toBe("Today");
    expect(dayLine(at(2026, 12, 10, 23), NOW)).toBe("Yesterday");
    expect(dayLine(at(2026, 12, 8), NOW)).toBe("Tue 8 Dec");
    expect(dayLine(at(2025, 12, 8), NOW)).toBe("Mon 8 Dec 2025");
  });

  it("counts one message as one", () => {
    expect(messageCount(1)).toBe("1 message");
    expect(messageCount(4213)).toMatch(/^4.?213 messages$/);
  });

  it("says what is kept", () => {
    const chat = { message_count: 12, first_at: at(2026, 3, 3), last_at: at(2026, 12, 9) };
    expect(whatIsKept(chat, NOW)).toBe("12 messages, 3 Mar to 9 Dec.");
    expect(whatIsKept({ message_count: 0, first_at: null, last_at: null }, NOW)).toBe("No messages yet.");
  });
});

describe("who can read it", () => {
  const person = (name: string) => ({ email: `${name.toLowerCase()}@x.test`, name });
  const me = person("Vijay");

  it("names the people, with You first", () => {
    expect(whoReads([person("Arun"), person("Meena"), me], me.email)).toBe("You, Arun and Meena can read this.");
    expect(whoReads([me], me.email)).toBe("Only you can read this.");
    expect(whoReads([person("Arun")], me.email)).toBe("Only Arun can read this.");
    expect(whoReads([person("Arun"), person("Meena")], me.email)).toBe("Arun and Meena can read this.");
    expect(whoReads([], me.email)).toBe("Nobody can read this now.");
  });

  it("counts a long list", () => {
    const many = [me, ...Array.from({ length: 19 }, (_, i) => person(`P${i}`))];
    expect(whoReads(many, me.email)).toBe("You, P0, P1 and 17 others can read this.");
  });

  it("never shows an email address as a name", () => {
    expect(whoReads([{ email: "arun@x.test", name: "arun@x.test" }], me.email)).toBe("Only arun can read this.");
  });

  it("writes the notice for the group (team_chats.md §8)", () => {
    expect(groupNotice([person("Arun"), me], me, false)).toBe(
      "Our AI, Mira, reads this group for the company. These people can look it up: Arun and Vijay. " +
        "Ask Vijay if you have a question.",
    );
    // On TEAM_CHATS_FILES_ORGS (§7.15.9).
    expect(groupNotice([person("Arun"), me], me, true)).toBe(
      "Our AI, Mira, reads this group for the company. We keep the messages, the photos and the files. " +
        "These people can look them up: Arun and Vijay. Ask Vijay if you have a question.",
    );
    expect(joinNames(["A", "B", "C"])).toBe("A, B and C");
  });
});

describe("what a file brought in", () => {
  const counts = { added: 12, too_old: 0, first_at: at(2026, 3, 3), last_at: at(2026, 12, 9) };

  it("says how many, and from when to when", () => {
    expect(cameInLine(counts, true, NOW)).toBe("12 messages brought in, from 3 Mar to 9 Dec.");
    expect(cameInLine(counts, false, NOW)).toBe("12 new messages brought in.");
    expect(cameInLine({ ...counts, added: 1 }, false, NOW)).toBe("1 new message brought in.");
  });

  it("says plainly that nothing came in", () => {
    expect(cameInLine({ ...counts, added: 0 }, false)).toBe("Nothing new in this file.");
    expect(cameInLine({ ...counts, added: 0, too_old: 9 }, true)).toContain("older than the time that you keep");
  });

  it("says what was too old to keep", () => {
    expect(leftOutLine({ ...counts, too_old: 87 })).toBe("87 messages were too old to keep, so we left them out.");
    expect(leftOutLine({ ...counts, too_old: 1 })).toBe("1 message was too old to keep, so we left it out.");
    expect(leftOutLine(counts)).toBeNull();
  });
});

describe("what happened (team_chats.md §6.2)", () => {
  it("gives each kind its heading, and no open heading to an answered question", () => {
    const kinds = ["decision", "promise", "question", "problem"] as const;
    expect(kinds.map((k) => insightHeading(k, "open"))).toEqual(["Decided", "Promised", "No answer yet", "Problem"]);
    expect(kinds.map((k) => insightHeading(k, "closed"))).toEqual(["Decided", "Promised", "Asked", "Problem"]);
  });
});

describe("the time zone of the phone", () => {
  it("says the zone in plain words", () => {
    expect(zoneLine("Asia/Kolkata")).toBe("The times in the file are in India time.");
    expect(zoneLine("America/New_York")).toBe("The times in the file are in Eastern time.");
    expect(zoneLine("Not/AZone")).toBe("The times in the file are in Not/AZone.");
  });
});

describe("the time to keep, and the remove", () => {
  it("goes to the server and back", () => {
    for (const days of [30, 90, 365, null]) expect(keepDays(keepOf(days))).toBe(days);
    expect(keepLine("365")).toBe("Messages are kept for 1 year.");
    expect(keepLine("none")).toBe("Messages are kept until you remove the group.");
  });

  it("a shorter time is one that erases more", () => {
    expect([isShorter("30", "90"), isShorter("365", "none"), isShorter("90", "90")]).toEqual([true, true, false]);
    expect([isShorter("90", "30"), isShorter("none", "365")]).toEqual([false, false]);
  });

  it("says what a shorter time erases", () => {
    expect(erasesWords("30", at(2026, 3, 3), NOW)).toBe(
      "This erases the messages before 11 Nov. It cannot be undone. Copies of files that a person saved stay with that person.",
    );
  });

  it("says nothing when no message is that old, so the save asks nothing", () => {
    expect(erasesWords("30", at(2026, 12, 1), NOW)).toBeNull();
    expect(erasesWords("90", null, NOW)).toBeNull();
    expect(erasesWords("none", at(2020, 1, 1), NOW)).toBeNull();
  });

  it("says what a remove erases", () => {
    expect(removeWords(12)).toBe(
      "This erases 12 messages. It cannot be undone. Copies of files that a person saved stay with that person.",
    );
  });

  it("a group with no message holds no file, so the remove names no copy", () => {
    expect(removeWords(0)).toBe("This removes the group. It cannot be undone.");
  });
});
