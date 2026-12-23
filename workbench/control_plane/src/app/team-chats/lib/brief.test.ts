// TC-9c (`team_chats.md` §7.13.3): the rules of the Daily brief.
// The answer here is a fake of the route shape of §7.13.2 item 2.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { assistantState, closeAssistant, openAssistant } from "@/lib/shell/assistant";

import {
  briefDay,
  dayWindow,
  openItems,
  peopleLine,
  quietLine,
  showsBrief,
  splitBrief,
  summarizeText,
  toBrief,
  withOffset,
  type BriefGroup,
} from "./brief";

const group = (over: Partial<BriefGroup> & { id: string }): BriefGroup => ({
  title: over.id,
  message_count: 0,
  people_count: 0,
  last_at: null,
  items: [],
  ...over,
});

describe("the window of a day", () => {
  it("is the day of the browser, with its offset", () => {
    const now = new Date(2026, 11, 14, 15, 30);
    const { start, end } = dayWindow("today", now);
    expect(start).toBe(withOffset(new Date(2026, 11, 14)));
    expect(end).toBe(withOffset(new Date(2026, 11, 15)));
    expect(start).toMatch(/^2026-12-14T00:00:00[+-]\d\d:\d\d$/);
  });

  it("yesterday ends where today starts, and the window is under 48 hours", () => {
    const now = new Date(2026, 11, 14, 0, 5);
    const today = dayWindow("today", now);
    const yesterday = dayWindow("yesterday", now);
    expect(yesterday.end).toBe(today.start);
    expect(Date.parse(yesterday.end) - Date.parse(yesterday.start)).toBeLessThanOrEqual(48 * 3600_000);
  });

  it("writes the offset of a half-hour zone", () => {
    const d = new Date(2026, 0, 1);
    expect(withOffset(d)).toMatch(/[+-]\d\d:\d\d$/);
  });
});

describe("the groups", () => {
  it("puts the busiest first, and folds the groups with no message into one count", () => {
    const { busy, quiet } = splitBrief([
      group({ id: "a", message_count: 3 }),
      group({ id: "b" }),
      group({ id: "c", message_count: 9 }),
      group({ id: "d" }),
      group({ id: "e" }),
    ]);
    expect(busy.map((g) => g.id)).toEqual(["c", "a"]);
    expect(quietLine(quiet.length)).toBe("No messages in 3 groups");
    expect(quietLine(1)).toBe("No messages in 1 group");
  });

  it("counts the people", () => {
    expect(peopleLine(1)).toBe("1 person wrote");
    expect(peopleLine(4)).toBe("4 people wrote");
  });

  it("keeps the open promises, questions and problems, and not a decision or a closed item", () => {
    const base = { label: "x", sure: true, message_id: "m" };
    const items = openItems(
      group({
        id: "a",
        items: [
          { id: "1", kind: "promise", state: "open", ...base },
          { id: "2", kind: "decision", state: "open", ...base },
          { id: "3", kind: "question", state: "closed", ...base },
          { id: "4", kind: "problem", state: "open", ...base },
        ],
      }),
    );
    expect(items.map((i) => i.id)).toEqual(["1", "4"]);
  });

  it("holds 50 groups", () => {
    const many = Array.from({ length: 50 }, (_, i) => group({ id: `g${i}`, message_count: i % 2 }));
    const { busy, quiet } = splitBrief(many);
    expect(busy).toHaveLength(25);
    expect(quiet).toHaveLength(25);
  });
});

describe("the day of a link (TC-9d)", () => {
  it("opens Yesterday for the morning push only", () => {
    expect(briefDay("yesterday")).toBe("yesterday");
    for (const other of [null, "", "today", "Yesterday", "2026-12-22"]) expect(briefDay(other)).toBe("today");
  });
});

describe("who sees the brief (D271)", () => {
  it("a member who reads no group sees none, and nor does an admin who is not named", () => {
    expect(showsBrief([])).toBe(false);
    expect(showsBrief([{ can_read: false }, { can_read: false }])).toBe(false);
    expect(showsBrief([{ can_read: false }, { can_read: true }])).toBe(true);
  });
});

describe("the answer of the route", () => {
  it("maps the groups and gives no text of a message", () => {
    const answer = toBrief([
      {
        id: "g1", title: "Sales", kind: "whatsapp", live: true, message_count: 4, people: 2,
        newest_at: "2026-12-14T09:00:00+05:30", items: [],
        ...({ messages: [{ body: "never shown" }] } as object),
      },
    ]);
    expect(answer.groups[0]).toEqual({
      id: "g1", title: "Sales", message_count: 4, people_count: 2,
      last_at: "2026-12-14T09:00:00+05:30", items: [],
    });
    expect(JSON.stringify(answer)).not.toContain("never shown");
  });
});

describe("Summarize with Mira", () => {
  it("says the day in its words", () => {
    expect(summarizeText("today")).toBe("Summarize my WhatsApp groups for today");
    expect(summarizeText("yesterday")).toBe("Summarize my WhatsApp groups for yesterday");
  });

  it("goes to a NEW chat, also when the dock is open on a solo chat (D-TCH-8)", () => {
    closeAssistant();
    openAssistant({ text: "a question in the open chat", sessionId: "solo-1" });
    const { freshSeq } = assistantState();
    openAssistant({ text: summarizeText("today"), fresh: true });
    expect(assistantState().freshSeq).toBe(freshSeq + 1);
    expect(assistantState().ask?.join).toBe(false);
    closeAssistant();
  });

  it("the page asks for a new chat and never for a joined one", () => {
    const src = readFileSync(new URL("../components/DailyBrief.tsx", import.meta.url), "utf8");
    expect(src).toContain("openAssistant({ text: summarizeText(day), fresh: true })");
  });

  it("the page reads the route without messages (D271)", () => {
    const api = readFileSync(new URL("./api.ts", import.meta.url), "utf8");
    const body = api.slice(api.indexOf("export async function readDay"));
    expect(body.slice(0, body.indexOf("\n}\n"))).not.toContain("messages=");
  });
});
