/** The photos and files of an export (FILES-6b, `team_chats.md` §7.15.9). */
import { readFileSync } from "node:fs";
import path from "node:path";

import { zipSync } from "fflate";
import { describe, expect, it, vi } from "vitest";

import { TeamChatError, type WantedFile } from "./api";
import { placeOf } from "./dialog";
import {
  LOST_TRIES,
  MAX_SENT_BYTES,
  countLine,
  endLines,
  nameKey,
  openExport,
  sendFiles,
  spokenCount,
  type RunEnd,
  type RunOptions,
} from "./exportFiles";
import { errorWords } from "./words";

const enc = new TextEncoder();
const zipFile = (files: Record<string, string | Uint8Array>, name = "WhatsApp Chat with Dispatch.zip") =>
  new File(
    [zipSync(Object.fromEntries(Object.entries(files).map(([k, v]) => [k, typeof v === "string" ? enc.encode(v) : v]))) as BlobPart],
    name,
  );
const wants = (...names: string[]): WantedFile[] => names.map((name, i) => ({ message_id: `m${i}`, name }));

/** One run on a zip. `door` answers each try: a code, or null for a 201. */
async function go(
  files: Record<string, string | Uint8Array>,
  wanted: WantedFile[],
  door: (name: string, n: number) => string | null | Promise<string | null> = () => null,
  more: Partial<RunOptions> = {},
) {
  const sent: { id: string; name: string; bytes: Uint8Array }[] = [];
  const waits: number[] = [];
  const steps: string[] = [];
  let open_ = 0;
  const end = await sendFiles({
    open: await openExport(zipFile({ "_chat.txt": "chat", ...files })),
    wanted,
    more: false,
    send: async (id, name, bytes) => {
      expect((open_ += 1)).toBe(1);
      sent.push({ id, name, bytes });
      const code = await door(name, sent.length);
      open_ -= 1;
      if (code) throw new TeamChatError(code);
    },
    onStep: (s) => steps.push(`${s.done}/${s.total}${s.waiting ? " waits" : ""}`),
    signal: new AbortController().signal,
    wait: async (ms) => void waits.push(ms),
    ...more,
  });
  return { end, sent, waits, steps, lines: endLines(end) };
}

describe("the chat of the zip", () => {
  const textOf = async (files: Record<string, string>, name?: string) => (await openExport(zipFile(files, name))).text.text();

  it.each([
    ["the only .txt", { "WhatsApp Chat with X.txt": "a", "p.jpg": "p" }, undefined, "a"],
    ["_chat.txt beside a shared .txt", { "notes.txt": "n", "_chat.txt": "a" }, undefined, "a"],
    ["the .txt with the name of the zip", { "notes.txt": "n", "WhatsApp Chat with X.txt": "a" }, "WhatsApp Chat with X (1).zip", "a"],
    ["no file of a Mac", { "__MACOSX/._chat.txt": "n", "._b.txt": "n", "_chat.txt": "a" }, undefined, "a"],
  ] as [string, Record<string, string>, string | undefined, string][])("is %s", async (_, files, name, want) => {
    expect(await textOf(files, name)).toBe(want);
  });

  it("goes alone, and never as the zip", async () => {
    const open = await openExport(zipFile({ "_chat.txt": "the chat", "p.jpg": "photo" }));
    expect([open.text.name, open.text.type, open.text.size]).toEqual(["chat.txt", "text/plain", 8]);
    expect([...open.files.keys()]).toEqual(["p.jpg"]);
  });

  it.each([
    ["zip_no_chat", { "p.jpg": "p" }],
    ["zip_many_chats", { "a.txt": "a", "b.txt": "b" }],
  ] as [string, Record<string, string>][])("%s has words, and stands beside the button of the file", async (code, files) => {
    await expect(openExport(zipFile(files))).rejects.toMatchObject({ code });
  });

  it("each refusal of the page has its own words, on the step of the file", async () => {
    await expect(openExport(new File(["not a zip, but it is long enough"], "a.zip"))).rejects.toMatchObject({ code: "zip_bad" });
    const lost = { name: "a.zip", size: 99, slice: () => ({ arrayBuffer: () => Promise.reject(new Error("x")) }) };
    await expect(openExport(lost as unknown as File)).rejects.toMatchObject({ code: "zip_gone" });
    await expect(openExport({ ...lost, size: 256 * 1024 * 1024 + 1 } as unknown as File)).rejects.toMatchObject({ code: "too_large" });
    for (const code of ["zip_format", "zip_gone", "zip_bad", "zip_encrypted", "too_large"]) {
      expect(placeOf(code)).toBe("file");
      expect(errorWords(code)).not.toBe(errorWords("no such code"));
    }
  });
});

describe("which file belongs to which message", () => {
  it("matches by the last part of the name, with no direction mark and in one Unicode form", async () => {
    const { sent, end } = await go(
      { "media/cafe\u0301.jpg": "1", "\u200eIMG-1.jpg": "2", "deep\\doc.pdf": "3" },
      wants("caf\u00e9.jpg", "IMG-1.jpg", "\u202adoc.pdf"),
    );
    expect(sent.map((s) => [s.id, s.name, Buffer.from(s.bytes).toString()])).toEqual([
      ["m0", "caf\u00e9.jpg", "1"], ["m1", "IMG-1.jpg", "2"], ["m2", "\u202adoc.pdf", "3"],
    ]);
    expect([end.sent, end.others]).toEqual([3, 0]);
    expect(nameKey(" \ufeffa.jpg ")).toBe("a.jpg");
  });

  it("sends no file when two entries have the name, or two messages want it", async () => {
    const two = await go({ "a/x.jpg": "1", "b/x.jpg": "2" }, wants("x.jpg"));
    expect([two.sent.length, two.end.gone]).toEqual([0, 1]);
    expect(two.lines).toEqual(["No photos or files came in.", "2 other files are here already, or we cannot match them to a message that we keep."]);
    const both = await go({ "x.jpg": "1" }, wants("x.jpg", "x.jpg"));
    expect([both.sent.length, both.end.gone]).toEqual([0, 2]);
  });

  it("never sends the chat, an empty file or a file over 16 MB, and says how many", async () => {
    const big = new Uint8Array(MAX_SENT_BYTES + 1);
    const { sent, lines } = await go({ "e.jpg": "", "v.mp4": big, "p.jpg": "p" }, wants("_chat.txt", "e.jpg", "v.mp4", "p.jpg"));
    expect(sent.map((s) => s.name)).toEqual(["p.jpg"]);
    expect(lines).toEqual([
      "1 file came in.",
      "1 file is over 16 MB, so we left it out.",
      "2 files are not in the zip, or we could not open them.",
    ]);
  });

  it("sends a file of exactly 16 MB", async () => {
    const { sent } = await go({ "v.mp4": new Uint8Array(MAX_SENT_BYTES) }, wants("v.mp4"));
    expect(sent.map((s) => s.bytes.length)).toEqual([MAX_SENT_BYTES]);
  });
});

describe("one file at a time", () => {
  const three = { "a.jpg": "a", "b.jpg": "b", "c.jpg": "c" };
  const list = wants("a.jpg", "b.jpg", "c.jpg");

  it("sends in the order of the list, and counts", async () => {
    const { sent, steps, lines } = await go(three, list);
    expect(sent.map((s) => s.name)).toEqual(["a.jpg", "b.jpg", "c.jpg"]);
    expect(steps).toEqual(["0/3", "1/3", "2/3"]);
    expect(lines).toEqual(["3 files came in."]);
  });

  it("waits longer after each busy answer, one minute at most, and starts again after a success", async () => {
    const { waits, end, steps } = await go(three, list, (name, n) => ((name === "a.jpg" && n < 9) || n === 10 ? (n % 2 ? "busy" : "db_busy") : null));
    expect(waits).toEqual([2, 4, 8, 16, 32, 60, 60, 60, 2].map((s) => s * 1000));
    expect([end.sent, end.cause]).toEqual([3, null]);
    expect(steps.slice(0, 3)).toEqual(["0/3", "0/3 waits", "0/3"]);
  });

  it("one bad file does not stop the run", async () => {
    const { end, lines } = await go(three, list, (name) => (name === "b.jpg" ? "too_large" : name === "a.jpg" ? "no_file" : null));
    expect([end.sent, end.large, end.refused, end.cause]).toEqual([1, 1, 1, null]);
    expect(lines).toEqual([
      "1 file came in.",
      "1 file is over 16 MB, so we left it out.",
      "The server did not take 1 file. Bring in the same file again to check.",
    ]);
  });

  it.each([
    ["org_full", "There is no more room for the files of your company. 2 files are left. Ask support for more room."],
    ["daily_cap", "Your company added many files today. 2 files are left. Bring in the same file again tomorrow."],
    ["signed_out", "You are signed out. 2 files are left. Sign in, and bring in the same file again."],
    ["not_allowed", "Only an admin can do this. 2 files are left. Ask an admin in your company."],
    ["no_chat", "You cannot open this group any more. 2 files are left. Ask an admin in your company."],
    ["off", "Team chats is not on for your company now. 2 files are left."],
  ])("%s ends the run at once, with its cause", async (code, line) => {
    const { sent, lines, waits } = await go(three, list, (name) => (name === "b.jpg" ? code : null));
    expect([sent.length, waits]).toEqual([2, []]);
    expect(lines).toEqual(["1 file came in.", line]);
  });

  it("store_failed gets two more tries, and two such files in a row end the run", async () => {
    const { sent, end, lines } = await go(three, list, () => "store_failed");
    expect([sent.length, end.cause]).toEqual([6, "store_failed"]);
    expect(lines).toEqual(["No photos or files came in.", "We could not save the next file. 3 files are left. Bring in the same file again later."]);
    expect((await go(three, list, (_, n) => (n < 3 ? "store_failed" : null))).end.sent).toBe(3);
  });

  it.each(["no_answer", "store_failed"])("one file with only %s goes aside, and the next ones come in", async (code) => {
    const { sent, end, lines, waits } = await go(three, list, (name) => (name === "a.jpg" ? code : null));
    const tries = code === "no_answer" ? LOST_TRIES : 3;
    expect(sent.map((s) => s.name)).toEqual([...Array<string>(tries).fill("a.jpg"), "b.jpg", "c.jpg"]);
    expect(waits).toHaveLength(tries - 1);
    expect([end.sent, end.aside, end.others, end.cause]).toEqual([2, 1, 0, null]);
    expect(lines).toEqual(["2 files came in.", "We could not finish 1 file. Bring in the same file again to try it once more."]);
  });

  it("two files aside that do not follow each other do not end the run, and the next wait is short again", async () => {
    const { end, lines, waits } = await go(three, list, (name) => (name === "b.jpg" ? null : "no_answer"));
    expect([end.sent, end.aside, end.cause]).toEqual([1, 2, null]);
    expect(waits[LOST_TRIES - 1]).toBe(2000);
    expect(lines.at(-1)).toBe("We could not finish 2 files. Bring in the same file again to try them once more.");
  });

  it("a file aside counts as left when another cause ends the run", async () => {
    const { lines } = await go(three, list, (name) => (name === "a.jpg" ? "no_answer" : name === "b.jpg" ? null : "org_full"));
    expect(lines).toEqual([
      "1 file came in.",
      "There is no more room for the files of your company. 2 files are left. Ask support for more room.",
    ]);
  });

  it("a lost answer tries again, and a later no_file says that the file came in", async () => {
    const { end, lines } = await go({ "a.jpg": "a" }, wants("a.jpg"), (_, n) => (n === 1 ? "no_answer" : "no_file"));
    expect([end.sent, end.refused, lines]).toEqual([1, 0, ["1 file came in."]]);
  });

  it("ends when two files in a row get no answer", async () => {
    const { sent, lines } = await go(three, list, () => "no_answer");
    expect(sent).toHaveLength(2 * LOST_TRIES);
    expect(lines).toEqual(["No photos or files came in.", "We got no answer. 3 files are left. Bring in the same file again later."]);
    expect((await go(three, list, () => "offline")).end.cause).toBe("offline");
  });

  it("20 refusals in a row end the run, and no line says that the files are here", async () => {
    const many = Object.fromEntries(Array.from({ length: 30 }, (_, i) => [`${i}.jpg`, "x"]));
    const { sent, end, lines } = await go(many, wants(...Object.keys(many)), () => "no_file");
    expect([sent.length, end.cause]).toEqual([20, "not_wanted"]);
    expect(lines).toEqual([
      "No photos or files came in.",
      "The server did not take these files. 30 files are left. Bring in the same file again to check.",
    ]);
  });

  it("the flag goes off with fewer than 20 left: no line says that the files are here", async () => {
    const { end, lines } = await go(three, list, (name) => (name === "a.jpg" ? null : "no_file"));
    expect([end.sent, end.refused, end.others, end.cause]).toEqual([1, 2, 0, null]);
    expect(lines).toEqual(["1 file came in.", "The server did not take 2 files. Bring in the same file again to check."]);
    expect(lines.join()).not.toMatch(/here already/);
  });
});

describe("Stop, and a closed window", () => {
  const three = { "a.jpg": "a", "b.jpg": "b", "c.jpg": "c" };
  const list = wants("a.jpg", "b.jpg", "c.jpg");

  it("sends nothing after an abort, in a send or in a wait", async () => {
    for (const answer of [null, "busy"]) {
      const ctl = new AbortController();
      const { sent, lines } = await go(three, list, (_, n) => {
        if (n === 2) ctl.abort();
        return n === 2 ? answer : null;
      }, { signal: ctl.signal });
      expect(sent).toHaveLength(2);
      const arrived = answer === null ? 2 : 1;
      const left = 3 - arrived;
      expect(lines).toEqual([
        `${arrived} ${arrived === 1 ? "file" : "files"} came in.`,
        `You stopped it. ${left} ${left === 1 ? "file is" : "files are"} left. Bring in the same file again to add the rest.`,
      ]);
    }
  });

  it("ends a real wait at once", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      const ctl = new AbortController();
      const run = go(three, list, () => "busy", { signal: ctl.signal, wait: undefined, onStep: (s) => { if (s.waiting) queueMicrotask(() => ctl.abort()); } });
      expect((await run).sent).toHaveLength(1);
      expect(vi.getTimerCount()).toBe(0);
    } finally {
      vi.useRealTimers();
    }
  });

  it("starts nothing when the signal is ended before", async () => {
    const { sent, steps, end } = await go(three, list, () => null, { signal: AbortSignal.abort() });
    expect([sent, steps, end.cause]).toEqual([[], [], "stopped"]);
  });
});

describe("the words at the end", () => {
  const none: RunEnd = { total: 0, sent: 0, large: 0, missing: 0, gone: 0, refused: 0, aside: 0, others: 0, more: false, cause: null };

  it("counts what the server did not ask for, and does not say why", async () => {
    const { lines } = await go({ "a.jpg": "a", "b.jpg": "b", "s.webp": "s", "v.opus": "v", "c.vcf": "c" }, wants("a.jpg"));
    expect(lines).toEqual(["1 file came in.", "1 other file is here already, or we cannot match it to a message that we keep."]);
    expect((await go({ "a.jpg": "a" }, [])).lines).toEqual([
      "No new photos or files came in.",
      "1 other file is here already, or we cannot match it to a message that we keep.",
    ]);
  });

  it("says that more files wait, and then does not judge the rest of the zip", async () => {
    const { lines } = await go({ "a.jpg": "a", "b.jpg": "b" }, wants("a.jpg"), () => null, { more: true });
    expect(lines).toEqual(["1 file came in.", "More files wait. Bring in the same file again tomorrow."]);
  });

  it("names both reasons of a file that nobody asked for", () => {
    const all = endLines({ ...none, total: 2009, sent: 1200, large: 3, missing: 2, gone: 4, others: 5 }).join("\n");
    expect(all).toBe(
      "1,200 files came in.\n3 files are over 16 MB, so we left them out.\n" +
        "2 files are not in the zip, or we could not open them.\n5 other files are here already, or we cannot match them to a message that we keep.",
    );
  });

  it("speaks a few times only", () => {
    expect(countLine({ done: 12, total: 80 })).toBe("Files: 12 of 80");
    for (const total of [1, 9, 80, 1000]) {
      const said = new Set(Array.from({ length: total }, (_, done) => spokenCount({ done, total })));
      expect(said.size).toBeLessThanOrEqual(4);
    }
  });
});

describe("no name leaves by another way", () => {
  it("the module has no log, no store and no fetch of its own", () => {
    const code = readFileSync(path.join(__dirname, "exportFiles.ts"), "utf-8");
    expect(code).not.toMatch(/console\.|localStorage|sessionStorage|indexedDB|caches|fetch\(/);
  });
});
