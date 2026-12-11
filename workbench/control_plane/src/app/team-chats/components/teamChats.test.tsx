/**
 * What a key and a click do in the dialogs of Team chats (TC-4), as far as the
 * markup and the source can say it. `e2e/team-chats.spec.ts` does it in a
 * browser.
 */
import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import PeoplePicker, { keepEnter } from "./PeoplePicker";

const read = (file: string) =>
  readFileSync(path.join(__dirname, file), "utf-8").replace(/\r\n/g, "\n").replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "");
const people = [
  { email: "arun@x.test", name: "Arun" },
  { email: "meena@x.test", name: "Meena" },
];
const picker = (list = people, titled = false) =>
  renderToStaticMarkup(<PeoplePicker people={list} onChange={() => {}} me="meena@x.test" titled={titled} />);

describe("Enter in a form takes nobody off the list", () => {
  it("each button of the list of people is a plain button", () => {
    // A button of a form with no type is its submit button. Enter in a field presses the first one.
    const buttons = picker().match(/<button[^>]*>/g) ?? [];
    expect(buttons.length).toBe(people.length);
    expect(buttons.filter((b) => !b.includes('type="button"'))).toEqual([]);
  });

  it("no button that can stand in a form goes without a type", () => {
    const bare: string[] = [];
    for (const file of readdirSync(__dirname).filter((f) => f.endsWith(".tsx") && !f.includes(".test."))) {
      const code = read(file);
      // A part that a form holds: a file with a form, and the pickers that one draws.
      if (!/<form\b|PeoplePicker\(|ZoneLine\(/.test(code)) continue;
      for (const m of code.matchAll(/<Button\b(?:[^>{]|\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\})*>/g)) {
        if (!/\btype=/.test(m[0])) bare.push(`${file}: ${m[0].replace(/\s+/g, " ").slice(0, 80)}`);
      }
    }
    expect(bare).toEqual([]);
  });

  it("Enter in the search for a person never sends the form", () => {
    const press = (key: string) => {
      let stopped = false;
      keepEnter({ key, preventDefault: () => (stopped = true) });
      return stopped;
    };
    expect([press("Enter"), press("a"), press("Escape"), press("Tab")]).toEqual([true, false, false, false]);
    expect(read("PeoplePicker.tsx")).toMatch(/<div onKeyDown=\{keepEnter\}>\s*<SearchPicker/);
  });
});

describe("who can read a group", () => {
  it("the last person may go, and the dialog of a group does not refuse it", () => {
    const dialog = read("GroupDialogs.tsx");
    expect(dialog.slice(dialog.indexOf("function PeopleDialog"))).not.toContain("no_readers");
    expect(picker([], true)).toContain("Nobody can read this group until you add a person.");
    expect(picker([], false)).toContain("Only these people can read it, not even other admins.");
  });
});

describe("an idle page", () => {
  it("reads its list again while it is open", () => {
    expect(read("TeamChats.tsx")).toMatch(/useEffect\(\s*\(\) =>\s*startListPoll\(\{\s*doc: document,\s*read: readList,/);
    expect(read("TeamChats.tsx")).toContain("const readList = list.refresh;");
  });
});

describe("the time zone of the phone", () => {
  it("shows in the dialog of a new group, and goes with its file", () => {
    const dialog = read("FileDialog.tsx");
    expect(dialog).toMatch(/\{adding \? \(\s*<ZoneLine zone=\{state\.zone\}/);
    expect(dialog).toContain("tz: state.zone,");
  });
});

describe("a long message keeps its place when a person opens it", () => {
  it("the thread says when the person opened it, and not never", () => {
    const thread = read("MessageThread.tsx");
    expect(thread).toContain("lastManualToggleAt: () => toggledAt.current");
    expect(thread).toMatch(/onClickCapture=[\s\S]{0,120}data-show-more[\s\S]{0,60}toggledAt\.current = performance\.now\(\)/);
  });
});

describe("a shorter time to keep", () => {
  it("asks before it erases, and asks nothing when it erases nothing", () => {
    const dialog = read("GroupDialogs.tsx");
    const keep = dialog.slice(dialog.indexOf("function KeepDialog"), dialog.indexOf("function RemoveDialog"));
    expect(keep).toContain("const erases = isShorter(keep, now) ? erasesWords(keep, chat.first_at) : null;");
    expect(keep).toMatch(/else if \(erases\) setAsking\(true\);\s*else void send\(\)/);
    expect(keep).toMatch(/if \(asking && erases\)[\s\S]*<ConfirmDialog[\s\S]*defaultFocus="cancel"/);
  });
});
