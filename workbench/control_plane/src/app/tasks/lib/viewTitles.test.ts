/**
 * The six view names of `/tasks` and of Projects · My work come from one
 * source (WS-64 OP-2 fix round 2), and My work hides the list's own heading.
 */
import fs from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { MY_WORK_VIEWS } from "@/app/projects/lib/myWork";

import { DISPOSITION_ACT_LABEL, DISPOSITION_LABEL, myListLabel } from "./utils";
import { DISPOSITION_ACTS, DISPOSITION_WORDS, TASK_WORDS, VIEW_TITLES, dispositionWord, shortDispositionWord } from "./viewTitles";

const read = (rel: string) => fs.readFileSync(path.join(__dirname, "..", rel), "utf8");

describe("VIEW_TITLES", () => {
  it("holds the /tasks wording", () => {
    expect(VIEW_TITLES).toEqual({
      inbox: "To sort",
      today: "Today",
      next: "My tasks",
      waiting: "Waiting on someone",
      someday: "Maybe later",
      done: "Done",
    });
  });

  it("names every My work entry, in the same case", () => {
    // WS-64 OP-11: My tasks draws no store view. It keeps the name of the
    // "next" list, which the owner renamed "My tasks" on 2026-10-27.
    for (const v of MY_WORK_VIEWS) {
      const key = (v.view ?? "next") as keyof typeof VIEW_TITLES;
      expect(v.label).toBe(VIEW_TITLES[key]);
    }
  });

  it("is read by the list title and the /tasks sidebar", () => {
    expect(read("components/ItemList.tsx")).toMatch(/title: VIEW_TITLES\.waiting/);
    expect(read("components/ListsSidebar.tsx")).toMatch(/label: VIEW_TITLES\.waiting/);
  });
});

describe("the plain words of §9f.4", () => {
  it("holds each word of the table that is not a view name", () => {
    expect(TASK_WORDS).toMatchObject({
      captureLine: "Write it down now. Sort it later.",
      sort: "Sort",
      sortNow: "Sort now",
      toSort: "to sort",
      addMany: "Add many at once",
      comesBack: "Comes back on a date",
      isItATask: "Is this something to do?",
      doItNow: "Do it now",
      aTask: "A task",
      keepAsNote: "Keep as a note",
      delete: "Delete",
      details: "Details",
      whatFirst: "What do you do first?",
      looksRight: "Looks right",
      change: "Change",
    });
  });

  it("maps a stored disposition, in any case, and keeps any other value", () => {
    expect(["INBOX", "next", "WAITING", "SOMEDAY", "reference", "TRASH"].map((d) => dispositionWord(d))).toEqual([
      "To sort", "Next action", "Waiting on someone", "Maybe later", "Kept as a note", "Deleted",
    ]);
    expect(["CALENDAR", "DONE", "none", "constructor"].map((d) => dispositionWord(d))).toEqual(["CALENDAR", "DONE", "none", "constructor"]);
    expect(["NEXT", "SOMEDAY", "DONE"].map((d) => shortDispositionWord(d))).toEqual(["Next", "Maybe later", "Done"]);
  });

  it("says a state as a state, and an act as an act", () => {
    // "Your triage now: Delete" reads as an order. It says "Deleted".
    expect([DISPOSITION_WORDS.REFERENCE, DISPOSITION_WORDS.TRASH]).toEqual(["Kept as a note", "Deleted"]);
    expect([DISPOSITION_ACTS.REFERENCE, DISPOSITION_ACTS.TRASH]).toEqual(["Keep as a note", "Delete"]);
    expect(shortDispositionWord("TRASH")).toBe("Deleted");
    expect(myListLabel("REFERENCE")).toBe("My list: Kept as a note");
    expect(DISPOSITION_LABEL.TRASH).toBe("Deleted");
    expect(DISPOSITION_ACT_LABEL.REFERENCE).toBe("Keep as a note");
    expect(DISPOSITION_ACT_LABEL.DONE).toBe("Done");
    // The chip of the Projects panel drew the stored id: "REFERENCE · @computer".
    expect(read("../projects/components/TaskPanel.tsx")).toMatch(/shortDispositionWord\(shownMine\.disposition, place\)/);
    expect(read("components/ItemDetail.tsx")).toMatch(/\{DISPOSITION_ACT_LABEL\[d\]\}/);
  });

  it("never says that a board task is deleted", () => {
    // The board keeps the task. Only my lists lost it (`removal.ts`).
    expect(dispositionWord("trash", "board")).toBe("Removed from my lists");
    expect(shortDispositionWord("TRASH", "board")).toBe("Removed from my lists");
    expect(myListLabel("TRASH", "board")).toBe("My list: Removed from my lists");
    expect(myListLabel("TRASH", "mine")).toBe("My list: Deleted");
    expect(dispositionWord("REFERENCE", "board")).toBe("Kept as a note");
    expect(read("../projects/components/TaskPanel.tsx")).toMatch(/place = personalTask === false \? "board" : "mine"/);
    expect(read("components/ItemDetail.tsx")).toMatch(/place=\{removal\.canPurge\(item\) \? "mine" : "board"\}/);
  });

  it("no screen types an old name again", () => {
    const src = path.join(__dirname, "../../..");
    const roots = ["app/tasks", "app/projects", "app/calendar", "lib/shell", "components/tasks", "components/projects", "app/email/components/TaskCaptureModal.tsx"];
    const files = (p: string): string[] =>
      fs.statSync(p).isFile() ? [p] : fs.readdirSync(p).flatMap((f) => files(path.join(p, f)));
    // The two facts for the model say "To sort" and name the task inbox beside it.
    // "Waiting For" is the old list name. "Waiting for your reply" is a plain sentence.
    const OLD = /[Mm]y task inbox|[Mm]ind sweep|Clarify next|Re-clarify|Someday \/ [Mm]aybe|Waiting[ -]For\b|Accept & next|2 min"|next physical|\bTickler&|Filed to your Inbox/;
    const bad = roots
      .flatMap((r) => files(path.join(src, r)))
      .filter((f) => /\.tsx?$/.test(f) && !/\.test\./.test(f))
      .filter((f) => OLD.test(fs.readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\/|(^|\s)\/\/.*$/gm, "")));
    expect(bad.map((f) => path.relative(src, f))).toEqual([]);
  });
});

describe("embedded lists", () => {
  it("ItemList and InboxView take an `embedded` prop that hides their heading", () => {
    expect(read("components/ItemList.tsx")).toMatch(/embedded = false/);
    expect(read("components/ItemList.tsx")).toMatch(/\{!embedded && meta\.title\}/);
    expect(read("components/ItemList.tsx")).toMatch(/\{!embedded && <Icon/);
    expect(read("components/InboxView.tsx")).toMatch(/embedded = false/);
    expect(read("components/InboxView.tsx")).toMatch(/embedded \? " hidden"/);
  });

  it("My work mounts the inbox embedded, and /tasks mounts neither", () => {
    const host = fs.readFileSync(
      path.join(__dirname, "../../projects/components/MyWorkHost.tsx"),
      "utf8",
    );
    expect(host).toMatch(/<InboxView embedded \/>/);
    // WS-64 OP-11: the other lists are chips of My tasks (`MyTasksSpace`).
    expect(host).not.toMatch(/<ItemList embedded \/>/);
    const page = read("../page.tsx");
    expect(page).not.toMatch(/embedded/);
  });
});
