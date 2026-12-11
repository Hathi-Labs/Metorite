// CAL-UX-3 (task 6016): one line of notices above the grid.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { NOTICE_ORDER, inviteNotice, moreWords, overdueWords, splitNotices, type Notice } from "./notices";

const read = (f: string) => readFileSync(new URL(f, import.meta.url), "utf8");
const n = (id: Notice["id"]): Notice => ({ id, text: id });

describe("the order of the notices", () => {
  it("puts a waiting invite first, then unfinished tasks, start your day and connect a calendar", () => {
    expect([...NOTICE_ORDER]).toEqual(["invite", "overdue", "start", "connect", "note"]);
    const { first, more } = splitNotices([n("connect"), n("start"), n("note"), n("invite"), n("overdue")]);
    expect(first?.id).toBe("invite");
    expect(more.map((m) => m.id)).toEqual(["overdue", "start", "connect", "note"]);
  });

  it("has no first notice for an empty list", () => {
    expect(splitNotices([])).toEqual({ first: null, more: [] });
  });

  it("says how many more", () => {
    expect(moreWords(2)).toBe("2 more");
  });
});

describe("the words", () => {
  it("names one invite, and counts several", () => {
    expect(inviteNotice([])).toBeNull();
    expect(inviteNotice([{ title: "Design review", when: "tomorrow at 3 PM" }])).toEqual({
      text: "New invite: ",
      strong: "Design review",
      rest: ", tomorrow at 3 PM",
    });
    expect(inviteNotice([{ title: "a", when: "b" }, { title: "c", when: "d" }])?.text).toBe("2 new invites wait for your answer");
  });

  it("counts the unfinished tasks", () => {
    expect(overdueWords(1)).toContain("1 unfinished task from earlier is still");
    expect(overdueWords(3)).toContain("3 unfinished tasks from earlier are still");
  });
});

describe("the page", () => {
  const page = read("../CalendarView.tsx");

  it("draws at most two lines above the grid: now and next, and ONE line of notices", () => {
    // The strips that stacked above the grid are gone. Each one is a notice now.
    for (const gone of ["<NewInvites", "<CalendarConnectPrompt", "Begin (5 min)</button>", "Move to my list\n", 'role="status"']) {
      expect(page, gone).not.toContain(gone);
    }
    expect(page.match(/<NoticeLine /g)).toHaveLength(1);
    expect(page.match(/<NowNextBar/g)).toHaveLength(1);
    // Between the title bar and the grid there are only those two.
    const between = page.slice(page.indexOf("<NowNextBar"), page.indexOf('<div className="flex min-h-0 flex-1">'));
    expect(between.match(/<[A-Z][A-Za-z]+/g)?.filter((t) => !["<NowNextBar", "<NoticeLine"].includes(t))).toEqual([]);
  });

  it("moves Show declined meetings to the Calendars tab", () => {
    expect(page).not.toContain("declined.toggle");
    expect(read("../components/CalendarsTab.tsx")).toContain("Show declined meetings");
  });
});
