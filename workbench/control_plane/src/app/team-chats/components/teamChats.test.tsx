/**
 * What a key and a click do in the dialogs of Team chats (TC-4), as far as the
 * markup and the source can say it. `e2e/team-chats.spec.ts` does it in a
 * browser.
 */
import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { ChatFile, ChatMessage, Insight, TeamChat } from "../lib/api";
import { MAX_FILE_BYTES, refuseFile } from "../lib/fileName";
import { END_LINE, FileLoader, endLine } from "../lib/files";
import { CREDITS_LINE } from "../lib/words";
import { FileStep, Files } from "./FileDialog";
import MessageFile, { type FileWorld } from "./MessageFile";
import PeoplePicker, { keepEnter } from "./PeoplePicker";
import { Groups, PickForm, RiskStep, StateBlock, TeamMessages } from "./WhatsAppDialog";
import { Hit } from "./SearchResults";
import { Item } from "./WhatHappened";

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

describe("an item of What happened (team_chats.md §7.7)", () => {
  const item: Insight = {
    id: "i1", kind: "promise", label: "Will send the quote", sure: true, state: "open",
    message_id: "m1", sent_at: "2026-12-09T12:00:00Z", sender: "Arun", body: "kal bhej dunga",
  };
  const html = (over: Partial<Insight> = {}) =>
    renderToStaticMarkup(<Item item={{ ...item, ...over }} href="/team-chats/c1?message=m1" onPick={() => {}} />);

  it("shows the heading, the person, the time, the words and the link", () => {
    for (const part of ["Promised", "Arun", "9 Dec", "Will send the quote", "“kal bhej dunga”", 'href="/team-chats/c1?message=m1"']) {
      expect(html()).toContain(part);
    }
  });

  it("says Maybe for an item that is not sure, and for no other one", () => {
    expect(html({ sure: false })).toContain(">Maybe<");
    expect(html()).not.toContain("Maybe");
  });

  it("a voice note has a label and no quote", () => {
    expect(html({ body: "" })).toContain("Will send the quote");
    expect(html({ body: "" })).not.toContain("“");
    expect(html({ body: "<Media omitted>" })).not.toContain("“");
  });
});

describe("the file of a message (team_chats.md §7.15.8)", () => {
  const world: FileWorld = { chatId: "c1", loader: new FileLoader("c1"), root: { current: null }, shown: true };
  const html = (file: Partial<ChatFile>, media_name: string | null = "Offer.pdf") => {
    const message: ChatMessage = {
      id: "m1", sent_at: "2026-12-09T12:00:00Z", kind: "media", sender: "Arun", body: "", media_name, edited: false,
    };
    const whole: ChatFile = { id: "f1", state: "stored", kind: "document", mime: "application/pdf", size: 2048, ...file };
    return renderToStaticMarkup(<MessageFile world={world} message={message} file={whole} />);
  };

  it("a photo is a box of one size, and no picture has the address of the route", () => {
    const out = html({ kind: "image", mime: "image/jpeg" }, null);
    expect(out).toContain("size-60");
    expect(out).not.toContain("/api/team-chats");
  });

  it("a PDF is a link to a new tab, with its name and its size", () => {
    const out = html({});
    expect(out).toMatch(/^<span[^>]*><a\b/);
    for (const part of [
      'href="/api/team-chats/c1/files/f1/content"', 'target="_blank"', 'rel="noopener noreferrer"',
      'aria-label="Open Offer.pdf in a new tab"', "Offer.pdf", "2 KB",
    ]) expect(out).toContain(part);
  });

  it("each other type downloads, with a word for a file that has no name", () => {
    const heic = html({ kind: "image", mime: "image/heic" }, null);
    expect(heic).toContain('aria-label="Download Photo"');
    expect(html({ mime: "application/msword" }, "Rates.doc")).toContain('aria-label="Download Rates.doc"');
    expect(html({ kind: "video", mime: "video/mp4" }, null)).toContain('aria-label="Download Video"');
    expect(heic).not.toContain("href=");
  });

  it("a file that did not come has its line, and no button", () => {
    for (const state of ["too_large", "org_full", "failed"] as const) {
      const out = html({ state, kind: null, mime: null, size: null });
      expect(out).toContain("WhatsApp.");
      expect(out).not.toMatch(/<(?:button|a)\b/);
    }
    const lost = { state: "failed", kind: null, mime: null, size: null } as const;
    expect(html(lost, "Film.mp4")).toContain("Film.mp4: This file did not arrive.");
    expect(html(lost, null)).toContain(">This file did not arrive.");
  });

  it("a search result names a file that has no caption, and shows a caption alone", () => {
    const hit = (media_name: string | null, body: string) => {
      const file: ChatFile = { id: "f1", state: "stored", kind: "image", mime: "image/jpeg", size: 9 };
      const message: ChatMessage = {
        id: "m1", sent_at: "2026-12-09T12:00:00Z", kind: "media", sender: "Arun", body, media_name, edited: false, file,
      };
      return renderToStaticMarkup(<Hit message={message} words="zz" onPick={() => {}} />);
    };
    expect(hit("Offer.pdf", "")).toContain(">Offer.pdf<");
    expect(hit(null, "")).toContain(">Photo<");
    expect(hit("Offer.pdf", "sign this")).toContain(">sign this<");
    expect(hit("Offer.pdf", "sign this")).not.toContain("Offer.pdf");
  });

  it("a message with no file keeps its label, and a hidden tab loads no photo", () => {
    expect(read("MessageThread.tsx")).toMatch(/\{file \? \(\s*<MessageFile[^>]*\/>\s*\) : view\.quiet \? \(/);
    expect(read("GroupPane.tsx")).toContain('shown={!showResults && view === "messages"}');
  });
});

describe("the tab What happened", () => {
  it("gives way to a link to a message", () => {
    expect(read("TeamChats.tsx")).toContain('const happened = messageId === null && query.get("view") === "happened";');
  });

  it("the tab Files gives way to it too", () => {
    expect(read("TeamChats.tsx")).toContain('const inFiles = messageId === null && query.get("view") === "files";');
  });

  it("leaves the screen when the person may not read the group any more", () => {
    expect(read("WhatHappened.tsx")).toMatch(/if \(closesGroup\(error\)\) onGone\(\);\s*else setFailure/);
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

describe("the copies of files that a person saved (FILES-3c, D275 point 3)", () => {
  it("both erase confirms show the words that name them", () => {
    const dialog = read("GroupDialogs.tsx");
    const [keep, remove] = [
      dialog.slice(dialog.indexOf("function KeepDialog"), dialog.indexOf("function RemoveDialog")),
      dialog.slice(dialog.indexOf("function RemoveDialog")),
    ];
    expect(keep).toMatch(/<ConfirmDialog[\s\S]*body=\{erases\}/);
    expect(remove).toMatch(/<ConfirmDialog[\s\S]*body=\{removeWords\(chat\.message_count\)\}/);
  });
});

describe("the cost of What happened (TC-L5, task 6165)", () => {
  it("the details step says that Mira reads the messages and that it uses AI credits", () => {
    expect(CREDITS_LINE).toBe(
      "Mira reads new messages to find what happened in the group. This uses your company's AI credits.",
    );
    const dialog = read("FileDialog.tsx");
    expect(dialog).toMatch(/<p className="text-xs text-muted-foreground">\{CREDITS_LINE\}<\/p>/);
    // The line sits in the details form, before the error of the form.
    const form = dialog.slice(dialog.indexOf('id="team-chat-details"'), dialog.indexOf("// ── The first step"));
    expect(form.indexOf("{CREDITS_LINE}")).toBeGreaterThan(0);
    expect(form.indexOf("{CREDITS_LINE}")).toBeLessThan(form.indexOf('error("form")'));
  });

  it("a file over 30 MiB is refused before the upload, and the words say what to do", () => {
    expect(refuseFile({ name: "a.zip", size: MAX_FILE_BYTES + 1 }, false)).toBe("too_large");
    expect(read("FileDialog.tsx")).toMatch(/const code = refuseFile\(picked, filesOn\);\s*if \(code\) \{\s*dispatch\(\{ type: "refused", code \}\)/);
    expect(read("../lib/words.ts")).toContain("Export the chat again, and choose Without media.");
  });
});

describe("Connect WhatsApp (team_chats.md §7.12.6)", () => {
  const wa = {
    state: "pairing" as const, name: "", last_message_at: null, pairing_by_other: true,
    holes: { count: 0, oldest_from: null, shown: [] },
  };

  it("a second admin sees that a connection is in progress, and no QR code", () => {
    const html = renderToStaticMarkup(<StateBlock screen="by_other" status={wa} />);
    expect(html).toContain("A connection is in progress");
    expect(html).not.toContain("<canvas");
  });

  it("the risk step shows the words and the box before any code", () => {
    const html = renderToStaticMarkup(<RiskStep read={false} onRead={() => {}} />);
    for (const part of ["not WhatsApp&#x27;s official connection", "Never use the number of a person", "I read this"]) {
      expect(html).toContain(part);
    }
    expect(html).toContain('type="checkbox"');
    expect(html).not.toContain("<canvas");
  });

  it("the messages to the team start off, and the words and the tick come before Turn on (WN-10)", () => {
    const off = renderToStaticMarkup(<TeamMessages on={false} busy={false} onSet={() => {}} />);
    for (const part of ["Off. This number sends no message", "WhatsApp can block a number", 'type="checkbox"']) {
      expect(off).toContain(part);
    }
    expect(off).toMatch(/<button[^>]*disabled[^>]*>(?:(?!<\/button>).)*Turn on/);
    expect(off).not.toContain("Turn off");
    const on = renderToStaticMarkup(<TeamMessages on busy={false} onSet={() => {}} />);
    expect(on).toContain("Turn off");
    expect(on).not.toContain("Turn on");
  });

  it("a connected number shows its name, the last message and each hole", () => {
    const html = renderToStaticMarkup(
      <StateBlock
        screen="connected"
        status={{
          ...wa, state: "connected", pairing_by_other: false, name: "Shop front",
          holes: { count: 1, oldest_from: "2026-12-11T05:00:00Z", shown: [{ from: "2026-12-11T05:00:00Z", to: "2026-12-11T06:00:00Z" }] },
        }}
      />,
    );
    for (const part of ["Connected", "Shop front", "No message yet.", "Messages may be missing from"]) {
      expect(html).toContain(part);
    }
  });
});

describe("the words of the files (team_chats.md §7.15.9)", () => {
  const line = (on: boolean) => renderToStaticMarkup(<Groups filesOn={on} onPick={() => {}} />);

  it("the line of Unlink says what it deletes, on the flag only", () => {
    const today = "Unlink stops new messages. The messages that are here stay until you remove the group.";
    expect(line(false)).toContain(`<p class="text-xs text-muted-foreground">${today}</p>`);
    expect(line(true)).toContain(
      `${today} The photos and files that the number brought to the group are deleted. The ones from an exported ` +
        "file stay. Copies of files that a person saved stay with that person.</p>",
    );
  });

  it("each notice and each question gets the flag of the list", () => {
    const page = read("TeamChats.tsx");
    expect(page).toContain("const filesOn = list.data?.on === true && list.data.filesOn;");
    for (const dialog of ["FileDialog", "WhatsAppDialog"]) {
      expect(page).toMatch(new RegExp(`<${dialog}\\b[^>]*?filesOn=\\{filesOn\\}`));
    }
    expect(read("FileDialog.tsx")).toContain("groupNotice(result.readers, me, filesOn)");
    const wa = read("WhatsAppDialog.tsx");
    expect(wa).toMatch(/<PickForm\b[^>]*?filesOn=\{filesOn\}/);
    expect(wa).toContain("<Groups filesOn={filesOn}");
    expect(wa).toContain("pickNotice(allReaders(stay, people), me, filesOn)");
    expect(wa).toMatch(/<ConfirmDialog[\s\S]*body=\{disconnectWords\(filesOn\)\}/);
  });
});

describe("the pick form of a WhatsApp group (TC-WA-3)", () => {
  it("shows the short line, no notice, and a Link group that is off, with no reader", () => {
    const html = renderToStaticMarkup(
      <PickForm
        group={{ id: "g1@g.us", title: "Dispatch team", size: 4, linked: false, file_channel_id: null }}
        me={{ email: "asha@x.test", name: "Asha Rao" }}
        filesOn={false}
        chats={[]}
        onBack={() => {}}
        onLinked={() => {}}
      />,
    );
    expect(html).toContain("Pick at least one reader first");
    expect(html).not.toContain("These people can look it up");
    expect(html).not.toContain("I posted this notice");
    const link = html.slice(html.lastIndexOf("<button", html.indexOf("Link group")), html.indexOf("Link group"));
    expect(link).toContain('disabled=""');
  });

  const again = (chats: TeamChat[]) =>
    renderToStaticMarkup(
      <PickForm
        group={{ id: "g1@g.us", title: "Dispatch team", size: 4, linked: false, file_channel_id: null, kept_channel_id: "c1" }}
        me={{ email: "asha@x.test", name: "Asha Rao" }}
        filesOn={false}
        chats={chats}
        onBack={() => {}}
        onLinked={() => {}}
      />,
    );

  it("names the readers of an earlier link, and asks for no period", () => {
    const html = again([
      {
        id: "c1", title: "Dispatch team", kind: "whatsapp_group", message_count: 3, first_at: null,
        last_at: null, can_read: true, live: false, keep_days: 90,
        readers: [{ email: "ravi@x.test", name: "", active: true }, { email: "gone@x.test", name: "Gone", active: false }],
      },
    ]);
    expect(html).toContain("ravi can read it too, because they read this group before.");
    expect(html).toContain("This group was linked before.");
    expect(html).not.toContain("Gone");
    expect(html).not.toContain("Keep messages for");
  });

  it("links nothing while the readers of the earlier link are not known", () => {
    const html = again([]);
    expect(html).toContain("did not load");
    expect(html).not.toContain("Pick at least one reader first");
  });
});

describe("the files of an export (FILES-6b, team_chats.md §7.15.9)", () => {
  const step = (on: boolean) => renderToStaticMarkup(<FileStep filesOn={on} error={null} onPick={() => {}} />);

  it("off the flag, the first step says what it says today", () => {
    expect(step(false)).toContain("Choose Without media, and send the file to yourself.");
    expect(step(false)).toContain("It ends in .txt or .zip. You do not need the photos.");
    expect(step(false)).not.toMatch(/Include media|256/);
  });

  it("on the flag, it asks for the media and says the two limits", () => {
    expect(step(true)).toContain("Choose Include media, and send the file to yourself.");
    expect(step(true)).toContain("It ends in .txt or .zip. A zip can have 256 MB. A photo or file over 16 MB does not come in.");
    expect(step(true)).not.toMatch(/Without media|You do not need/);
  });

  it("shows the count to the eye, and speaks a quarter at a time", () => {
    const html = renderToStaticMarkup(<Files run={{ done: 25, total: 80, waiting: false }} ended={null} heard />);
    expect(html).toContain("Files: 25 of 80");
    const status = html.slice(html.indexOf('role="status"'));
    expect(status).toContain("Files: 20 of 80");
    expect(status).not.toContain("Files: 25 of 80");
    expect(html).toContain("Keep this window open.");
    expect(html).not.toContain("Waiting to try again.");
    expect(renderToStaticMarkup(<Files run={{ done: 25, total: 80, waiting: true }} ended={null} heard />)).toContain("Waiting to try again.");
  });

  it("the spoken region stands empty first, so a screen reader hears the start", () => {
    const run = { done: 0, total: 80, waiting: false };
    expect(renderToStaticMarkup(<Files run={run} ended={null} heard={false} />)).toMatch(/<div role="status"[^>]*><\/div>/);
    expect(renderToStaticMarkup(<Files run={null} ended={["1 file came in."]} heard={false} />)).toMatch(/<div role="status"[^>]*><\/div>/);
    expect(read("FileDialog.tsx")).toContain("<LiveFiles run={run} ended={ended} />");
  });

  it("speaks the end from the same region", () => {
    const html = renderToStaticMarkup(<Files run={null} ended={["2 files came in.", "You stopped it."]} heard />);
    expect(html).toMatch(/role="status"[^>]*><p[^>]*>2 files came in\.<\/p><p[^>]*>You stopped it\.<\/p>/);
  });

  it("the tab Files tells an admin on the flag how older files come in, and nobody else", () => {
    expect(endLine(false)).toBe(END_LINE);
    expect(endLine(true)).toBe(
      "An export with media can bring in older photos and files. Choose “Bring in a newer file” in the menu of the group.",
    );
    expect(read("TeamChats.tsx")).toMatch(/<GroupPane\b[\s\S]*?filesOn=\{filesOn\}/);
    expect(read("GroupPane.tsx")).toMatch(/<GroupFiles\b[^>]*?filesOn=\{filesOn\}/);
  });

  it("the dialog sends the text of the chat, and never the zip it opened", () => {
    const code = read("FileDialog.tsx");
    expect(code).toContain("const open = opensHere(file, filesOn) ? await openExport(file) : null;");
    expect(code).toContain("bringInFile(chat.id, open?.text ?? file, dateOrder)");
    expect(code).toContain("file: open?.text ?? file,");
  });
});
