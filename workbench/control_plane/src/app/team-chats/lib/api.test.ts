/** The client of Team chats (TC-4): the requests, the codes, and what stays private. */
import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  TeamChatError,
  bringInFile,
  changeGroup,
  closesGroup,
  codeOf,
  listTeamChats,
  newGroupForm,
  newestFirst,
  peopleChange,
  readDay,
  readInsights,
  readMessages,
  removeGroup,
  searchMessages,
  sendExportFile,
  type TeamChat,
} from "./api";
import { errorWords } from "./words";

const calls: { url: string; init: RequestInit }[] = [];
let answer: () => Response | Promise<Response>;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

beforeEach(() => {
  calls.length = 0;
  answer = () => json({});
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    calls.push({ url, init });
    return answer();
  });
});
afterEach(() => vi.unstubAllGlobals());

const chat = (over: Partial<TeamChat>): TeamChat => ({
  id: "c", title: "T", kind: "whatsapp_group", message_count: 1, first_at: null, last_at: null, can_read: true, live: false, ...over,
});

describe("the requests", () => {
  it("a search sends its words in the body, and never in a URL", async () => {
    answer = () => json({ messages: [], read_back_to: null, more: false });
    await searchMessages("c1", "salary ramesh");
    expect(calls[0].url).toBe("/api/team-chats/search");
    expect(calls[0].init.method).toBe("POST");
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ q: "salary ramesh", chat: "c1" });
  });

  it("the next older hits are the same search after the last hit", async () => {
    await searchMessages("c1", "ok", "m9");
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ q: "ok", chat: "c1", before_id: "m9" });
  });

  it("a page of messages names one place", async () => {
    await readMessages("c1", { around: "m1" });
    await readMessages("c1", null);
    expect(calls.map((c) => c.url)).toEqual(["/api/team-chats/c1/messages?around=m1", "/api/team-chats/c1/messages?"]);
  });

  it("what happened is one read that no cache keeps, and its 404 closes the group", async () => {
    answer = () => json({ insights: [{ id: "i1" }] });
    expect(await readInsights("c1")).toEqual([{ id: "i1" }]);
    expect(calls[0]).toMatchObject({ url: "/api/team-chats/c1/insights", init: { cache: "no-store" } });
    answer = () => json({ detail: { code: "no_chat", message: "x" } }, 404);
    const err = await readInsights("c1").catch((e: unknown) => e as TeamChatError);
    expect(closesGroup(err as TeamChatError)).toBe(true);
  });

  it("the day is one read with its window and no messages, and no cache keeps it", async () => {
    answer = () => json({ chats: [{ id: "c1" }] });
    expect(await readDay("2026-12-14T00:00:00+05:30", "2026-12-15T00:00:00+05:30")).toEqual([{ id: "c1" }]);
    expect(calls[0]).toMatchObject({
      url: "/api/team-chats/day?start=2026-12-14T00%3A00%3A00%2B05%3A30&end=2026-12-15T00%3A00%3A00%2B05%3A30",
      init: { cache: "no-store" },
    });
    expect(calls[0].url).not.toContain("messages");
    answer = () => json({});
    expect(await readDay("a", "b")).toEqual([]);
  });

  it("a new group sends one field for each person", () => {
    const form = newGroupForm(
      {
        file: new File(["x"], "a.txt"), title: " Dispatch ", emails: ["a@x.test", "b@x.test"], keep: "none",
        tz: "Asia/Kolkata", dateOrder: "dmy",
      },
    );
    expect([...form.entries()].filter(([k]) => k !== "file")).toEqual([
      ["title", "Dispatch"], ["readers", "a@x.test"], ["readers", "b@x.test"],
      ["keep_days", "none"], ["tz", "Asia/Kolkata"], ["date_order", "dmy"],
    ]);
  });

  it("a newer file goes to its group, and it sends no time zone", async () => {
    // The zone of the browser wins over the zone of the last file, and a wrong zone doubles the history.
    answer = () => json({ counts: {} });
    await bringInFile("c1", new File(["x"], "a.txt"), "dmy");
    expect([calls[0].url, calls[0].init.method]).toEqual(["/api/team-chats/c1/import", "POST"]);
    expect([...(calls[0].init.body as FormData).keys()]).toEqual(["file", "date_order"]);
  });

  it("a change sends one key, and a remove sends none", async () => {
    answer = () => json({ chat: {} });
    await changeGroup("c1", { keep_days: null });
    await removeGroup("c1");
    expect(calls.map((c) => [c.init.method, c.url, c.init.body])).toEqual([
      ["PATCH", "/api/team-chats/c1", '{"keep_days":null}'],
      ["DELETE", "/api/team-chats/c1", undefined],
    ]);
  });
});

describe("the people go as what the admin changed, never as the whole list", () => {
  it("names the people that came and the people that went", () => {
    expect(peopleChange(["a", "b"], ["b", "c"])).toEqual({ add_readers: ["c"], remove_readers: ["a"] });
    expect(peopleChange(["a"], ["a", "c"])).toEqual({ add_readers: ["c"] });
    expect(peopleChange(["a", "b"], ["a"])).toEqual({ remove_readers: ["b"] });
  });

  it("the last person may go", () => {
    expect(peopleChange(["a"], [])).toEqual({ remove_readers: ["a"] });
  });

  it("a person who came and went again changes nothing", () => {
    expect(peopleChange(["a", "b"], ["b", "a"])).toBeNull();
  });
});

describe("the list", () => {
  it("shows the newest group first, and a group with no message last", () => {
    const list = [chat({ id: "old", last_at: "2026-01-01T00:00:00Z" }), chat({ id: "none" }), chat({ id: "new", last_at: "2026-12-01T00:00:00Z" })];
    expect(newestFirst(list).map((c) => c.id)).toEqual(["new", "old", "none"]);
  });

  it("the 404 of the flag says that Team chats is not on", async () => {
    answer = () => json({ detail: { code: "not_found", message: "x" } }, 404);
    expect(await listTeamChats()).toEqual({ on: false, code: "off", words: errorWords("off") });
    answer = () => json({ chats: [chat({})], can_manage: true });
    expect(await listTeamChats()).toMatchObject({ on: true, canManage: true, filesOn: false });
    answer = () => json({ chats: [], can_manage: true, files_on: true });
    expect(await listTeamChats()).toMatchObject({ canManage: true, filesOn: true });
  });

  it("an answer that says no takes the place of the list, so no group stays on the screen", async () => {
    answer = () => json({ error: "x" }, 401);
    expect(await listTeamChats()).toEqual({ on: false, code: "signed_out", words: errorWords("signed_out") });
    answer = () => json({ detail: { code: "not_allowed", message: "x" } }, 403);
    expect(await listTeamChats()).toEqual({ on: false, code: "not_allowed", words: errorWords("no_access") });
  });

  it("a server that is down is no such answer", async () => {
    answer = () => json({ detail: { code: "db_busy", message: "x" } }, 503);
    await expect(listTeamChats()).rejects.toMatchObject({ code: "db_busy" });
  });
});

describe("a failed answer", () => {
  it("sorts the three 404s by their code", () => {
    expect(codeOf(404, { detail: { code: "not_found", message: "x" } }).code).toBe("off");
    expect(codeOf(404, { detail: "Not Found" }).code).toBe("off");
    expect(codeOf(404, { detail: { code: "no_chat", message: "x" } }).code).toBe("no_chat");
    expect(codeOf(404, { detail: { code: "no_message", message: "x" } }).code).toBe("no_message");
  });

  it("gives a code to an answer that has none", () => {
    expect([codeOf(401, null).code, codeOf(403, { detail: "no" }).code, codeOf(500, null).code]).toEqual([
      "signed_out", "not_allowed", "no_answer",
    ]);
    expect(codeOf(422, { detail: { code: "unknown_reader", emails: ["a@x.test", 4] } })).toEqual({
      code: "unknown_reader", emails: ["a@x.test"],
    });
  });

  it("shows our sentence, and never the one of the server", async () => {
    answer = () => json({ detail: { code: "import_failed", message: "The import did not finish." } }, 500);
    const err = await readMessages("c1", null).catch((e: unknown) => e as TeamChatError);
    expect(err).toBeInstanceOf(TeamChatError);
    expect((err as TeamChatError).message).toBe(errorWords("import_failed"));
  });

  it("a lost connection and a page of HTML are plain words too", async () => {
    answer = () => Promise.reject(new TypeError("Failed to fetch"));
    await expect(listTeamChats()).rejects.toMatchObject({ code: "offline" });
    answer = () => new Response("<html>", { status: 200 });
    await expect(listTeamChats()).rejects.toMatchObject({ code: "no_answer" });
  });

  it("an answer that closes a group takes its messages off the screen", () => {
    const closes = ["no_chat", "off", "not_allowed", "signed_out"];
    expect(closes.map((c) => closesGroup(new TeamChatError(c)))).toEqual([true, true, true, true]);
    expect(closesGroup(new TeamChatError("no_answer"))).toBe(false);
  });
});

describe("nothing of a message leaves the screen (§7.5)", () => {
  it("no file of the app writes to a store, a log or the title of the page", () => {
    const app = path.resolve(__dirname, "..");
    const files = ["lib", "components"].flatMap((d) =>
      readdirSync(path.join(app, d)).filter((f) => !f.includes(".test.")).map((f) => path.join(app, d, f)),
    );
    expect(files.length).toBeGreaterThan(8);
    const bad = files.filter((f) =>
      /\b(?:localStorage|sessionStorage|indexedDB|console\.|document\.title|dangerouslySetInnerHTML)\b/.test(
        readFileSync(f, "utf-8").replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, ""),
      ),
    );
    expect(bad).toEqual([]);
  });

  it("only the list goes through the read cache, and no message does", () => {
    const app = path.resolve(__dirname, "../components");
    const users = readdirSync(app).filter((f) => /useCachedResource|dataCache/.test(readFileSync(path.join(app, f), "utf-8")));
    expect(users).toEqual(["TeamChats.tsx"]);
  });
});

describe("one file of an export (FILES-6b, §7.15.9)", () => {
  it("goes byte for byte, with its name in the body only, and can stop", async () => {
    const bytes = new Uint8Array([0xff, 0xd8, 0x00, 0x80, 0x0d, 0x0a, 0xc3]);
    const stop = new AbortController();
    await sendExportFile("c1", "m1", "Salary Asha.jpg", bytes, stop.signal);
    const [{ url, init }] = calls;
    expect([url, init.method]).toEqual(["/api/team-chats/c1/files/m1", "POST"]);
    expect(init.signal).toBe(stop.signal);
    expect(init.headers).toBeUndefined();
    const form = init.body as FormData;
    expect([...form.keys()]).toEqual(["name", "file"]);
    expect(form.get("name")).toBe("Salary Asha.jpg");
    const file = form.get("file") as File;
    expect([file.name, file.type]).toEqual(["file", "application/octet-stream"]);
    expect(new Uint8Array(await file.arrayBuffer())).toEqual(bytes);
  });

  it("a refusal keeps its code", async () => {
    answer = () => json({ detail: { code: "org_full", message: "x" } }, 409);
    await expect(sendExportFile("c1", "m1", "a", new Uint8Array(1), new AbortController().signal)).rejects.toMatchObject({ code: "org_full" });
  });
});
