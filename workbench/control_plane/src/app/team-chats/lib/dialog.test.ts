/** The steps of "Add a group" (TC-4, `team_chats.md` §7.5 items 1 and 2). */
import { describe, expect, it } from "vitest";

import type { TeamChat } from "./api";
import { dialogStep, groupOfFile, mayClose, missing, placeOf, ranOutOfTime, startDialog, startShared, stepNumber, type DialogAction, type DialogState } from "./dialog";
import { MAX_FILE_BYTES, MAX_ZIP_BYTES, groupNameFromFile, opensHere, refuseFile } from "./fileName";
import { errorWords } from "./words";

const ME = { email: "vijay@x.test", name: "Vijay" };
const ARUN = { email: "arun@x.test", name: "Arun" };
const COUNTS = { added: 12, too_old: 0, first_at: null, last_at: null };
const CHAT: TeamChat = {
  id: "c1", title: "Dispatch", kind: "whatsapp_group", message_count: 12, first_at: null, last_at: null, can_read: true, live: false,
  readers: [{ ...ME, active: true }],
};

const run = (actions: DialogAction[], adding = true, from: DialogState = startDialog(ME)) =>
  actions.reduce(dialogStep(adding), from);
const picked: DialogAction = { type: "picked", fileName: "WhatsApp Chat with Dispatch.txt" };

describe("the name from the file", () => {
  it.each([
    ["WhatsApp Chat with Dispatch.txt", "Dispatch"],
    ["WhatsApp Chat - Dispatch.zip", "Dispatch"],
    ["WhatsApp Chat with Dispatch (1).txt", "Dispatch"],
    ["WhatsApp Chat with Sales - North.txt", "Sales - North"],
    ["whatsapp chat with कारखाना.TXT", "कारखाना"],
    ["_chat.txt", ""],
    ["chat.txt", ""],
    ["Dispatch.zip", "Dispatch"],
    [`WhatsApp Chat with ${"x".repeat(300)}.txt`, "x".repeat(120)],
  ])("%s gives %s", (file, name) => {
    expect(groupNameFromFile(file)).toBe(name);
  });

  it("refuses a file that no phone made, before it goes", () => {
    expect(refuseFile({ name: "a.pdf", size: 10 }, false)).toBe("not_a_chat_file");
    expect(refuseFile({ name: "a.txt", size: 0 }, false)).toBe("no_messages");
    expect(refuseFile({ name: "a.zip", size: MAX_FILE_BYTES + 1 }, false)).toBe("too_large");
    expect(refuseFile({ name: "A.ZIP", size: MAX_FILE_BYTES }, false)).toBeNull();
  });

  it("takes a zip of 256 MB where the page opens it, and a .txt of 30 MB as before", () => {
    expect(MAX_ZIP_BYTES).toBe(256 * 1024 * 1024);
    expect(refuseFile({ name: "A.ZIP", size: MAX_ZIP_BYTES }, true)).toBeNull();
    expect(refuseFile({ name: "a.zip", size: MAX_ZIP_BYTES + 1 }, true)).toBe("too_large");
    expect(refuseFile({ name: "a.txt", size: MAX_FILE_BYTES + 1 }, true)).toBe("too_large");
    expect([opensHere({ name: "a.zip" }, true), opensHere({ name: "a.txt" }, true), opensHere({ name: "a.zip" }, false)]).toEqual([true, false, false]);
  });
});

describe("the steps", () => {
  it("file, details, sending, done", () => {
    const steps = [picked, { type: "send" }, { type: "sent", counts: COUNTS, chat: CHAT }] as DialogAction[];
    const seen = steps.map((_, i) => run(steps.slice(0, i + 1)).step);
    expect(seen).toEqual(["details", "sending", "done"]);
    expect(run(steps).result).toEqual({ counts: COUNTS, readers: CHAT.readers, chatId: "c1" });
    expect(["file", "details", "sending", "date", "done"].map((s) => stepNumber(s as DialogState["step"]))).toEqual([1, 2, 2, 2, 3]);
  });

  it("starts with me on the list, the name of the file, and one year", () => {
    const state = run([picked]);
    expect([state.people, state.title, state.keep]).toEqual([[ME], "Dispatch", "365"]);
  });

  it("starts with the zone of this browser, and the person can change it", () => {
    expect(run([picked]).zone).toBe(Intl.DateTimeFormat().resolvedOptions().timeZone);
    expect(run([picked, { type: "zone", value: "Asia/Dubai" }, { type: "send" }]).zone).toBe("Asia/Dubai");
  });

  it("keeps the name that the person typed when the file changes", () => {
    const state = run([picked, { type: "title", value: "Loading" }, { type: "back" }, { type: "picked", fileName: "WhatsApp Chat with Sales.txt" }]);
    expect(state.title).toBe("Loading");
  });

  it("my name arrives later, and changes the label only", () => {
    const state = run([picked, { type: "people", value: [{ ...ME, name: "" }, ARUN] }, { type: "named", person: ME }]);
    expect(state.people).toEqual([ME, ARUN]);
    expect(run([picked, { type: "people", value: [ARUN] }, { type: "named", person: ME }]).people).toEqual([ARUN]);
  });

  it("does not send with no name or with no people, and says why", () => {
    const noName = run([picked, { type: "title", value: "  " }, { type: "send" }]);
    expect([noName.step, noName.error?.place]).toEqual(["details", "title"]);
    const nobody = run([picked, { type: "people", value: [] }, { type: "send" }]);
    expect(nobody.error).toEqual({ place: "people", words: errorWords("no_readers") });
    expect(missing(run([picked]))).toBeNull();
  });

  it("a newer file asks for no name and no people", () => {
    const state = run([picked, { type: "title", value: "" }, { type: "people", value: [] }, { type: "send" }], false);
    expect(state.step).toBe("sending");
  });

  it("a second send does nothing", () => {
    const sending = run([picked, { type: "send" }]);
    expect(run([{ type: "send" }], true, sending)).toBe(sending);
  });
});

describe("a refusal goes back to the step that repairs it", () => {
  const refused = (code: string) => run([picked, { type: "send" }, { type: "refused", code }]);

  it("asks for the date order, and sends again with the answer", () => {
    const asked = refused("date_order_unknown");
    expect([asked.step, asked.error, asked.fileName]).toEqual(["date", null, "WhatsApp Chat with Dispatch.txt"]);
    expect(run([{ type: "send" }], true, asked).step).toBe("sending");
  });

  it("a bad file goes back to the file", () => {
    for (const code of ["no_messages", "too_large", "zip_bad", "zip_many_chats", "too_many_messages"]) {
      const state = refused(code);
      expect([state.step, state.fileName, state.error?.place], code).toEqual(["file", null, "file"]);
    }
  });

  it("a name or a person goes back to its field, and keeps the rest", () => {
    expect([refused("title_taken").step, refused("title_taken").error?.place]).toEqual(["details", "title"]);
    expect(placeOf("inactive_reader")).toBe("people");
    expect(refused("busy").error).toEqual({ place: "form", words: errorWords("busy") });
    expect(refused("title_taken").fileName).toBe("WhatsApp Chat with Dispatch.txt");
  });

  it("a busy server says that another file runs", () => {
    expect(refused("db_busy").error?.words).toBe("We are busy with another file. Try again in a minute.");
  });

  it.each(["timeout", "import_timeout"])("a send that ran out of time (%s) can have worked, so it does not go again", (code) => {
    const state = refused(code);
    expect([state.mayFinish, state.step, state.error?.place]).toEqual([true, "details", "form"]);
    expect(state.error?.words).toContain("check the list before you try again");
    expect(run([{ type: "send" }], true, state)).toBe(state);
    expect(run([{ type: "picked", fileName: "new.txt" }], true, state).mayFinish).toBe(false);
    expect(ranOutOfTime(code)).toBe(true);
  });

  it("a server that is busy did not start, so the person can send again", () => {
    expect([refused("db_busy").mayFinish, ranOutOfTime("db_busy"), ranOutOfTime("search_timeout")]).toEqual([false, false, false]);
  });
});

describe("a stray click", () => {
  it("does not close the dialog while a file is held or sent", () => {
    const closes = (step: DialogState["step"], mayFinish = false) => mayClose({ step, mayFinish });
    expect([closes("file"), closes("details"), closes("sending"), closes("date"), closes("done")]).toEqual([true, false, false, false, true]);
    expect(closes("details", true)).toBe(true);
  });
});

// TC-L7 (`team_chats.md` §7.14).
describe("a file from the share sheet", () => {
  it("opens on the details, with the name of the file and me as the reader", () => {
    const s = startShared(true, ME, "WhatsApp Chat with Dispatch.txt", null);
    expect(s).toMatchObject({ step: "details", title: "Dispatch", people: [ME], error: null });
    expect(mayClose(s)).toBe(false);
  });
  it("asks for the file when it did not arrive, or when it is no chat", () => {
    expect(startShared(true, ME, "", "share_lost")).toMatchObject({
      step: "file",
      fileName: null,
      error: { place: "file", words: errorWords("share_lost") },
    });
    expect(startShared(false, ME, "a.pdf", "not_a_chat_file").step).toBe("file");
  });
  it("goes to the one group with that name that I read", () => {
    const other = { ...CHAT, id: "c2", title: "Sales" };
    expect(groupOfFile([other, CHAT], "WhatsApp Chat with dispatch (1).txt")?.id).toBe("c1");
  });
  it("makes a new group when the name fits no group, two groups, or one that I cannot read", () => {
    const file = "WhatsApp Chat with Dispatch.txt";
    expect(groupOfFile([], file)).toBeNull();
    expect(groupOfFile([CHAT, { ...CHAT, id: "c2" }], file)).toBeNull();
    expect(groupOfFile([{ ...CHAT, can_read: false }], file)).toBeNull();
    expect(groupOfFile([{ ...CHAT, title: "" }], "_chat.txt")).toBeNull();
  });
});
