/**
 * FILES-4a (`team_chats.md` §7.15.8): what a file shows, its words, and the
 * loader, with a fake world and a fake clock.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { TeamChatError, type ChatFile, type FilePage, type ListedFile } from "./api";
import {
  AUTO_BYTES,
  BUSY_WAIT_MS,
  FILTERS,
  FileLoader,
  HELD,
  addPage,
  fileDays,
  fileView,
  fileWords,
  freshPage,
  fromLine,
  messageOf,
  saveName,
  type World,
} from "./files";

const file = (over: Partial<ChatFile> = {}): ChatFile => ({
  id: "f1", state: "stored", kind: "image", mime: "image/jpeg", size: 2048, ...over,
});
const named = (media_name: string | null) => ({ media_name });

describe("what a file shows", () => {
  it("the stored type decides, and never the name or the kind", () => {
    const how = (mime: string, kind: ChatFile["kind"]) =>
      fileView(named("photo.jpg"), file({ mime, kind })).how;
    expect(["image/png", "image/jpeg", "image/gif", "image/webp"].map((m) => how(m, "image"))).toEqual(
      Array(4).fill("picture"),
    );
    expect(how("image/heic", "image")).toBe("download");
    expect(how("image/avif", "image")).toBe("download");
    expect(how("image/svg+xml", "image")).toBe("download");
    expect(how("application/pdf", "document")).toBe("tab");
    expect(how("text/html", "document")).toBe("download");
    expect(how("video/mp4", "video")).toBe("download");
    expect(how("audio/mpeg", "audio")).toBe("download");
  });

  it("a file with no name gets a word, and a name to save it under", () => {
    const words = (["image", "video", "audio", "document", null] as const).map(
      (kind) => (fileView(named(null), file({ kind })) as { name: string }).name,
    );
    expect(words).toEqual(["Photo", "Video", "Audio", "File", "File"]);
    expect(saveName(named(null), file())).toBe("Photo.jpg");
    expect(saveName(named(null), file({ kind: "document", mime: "x/y" }))).toBe("File");
    expect(saveName(named("Offer.pdf"), file())).toBe("Offer.pdf");
  });

  it("a name cannot hide its end with a mark of direction", () => {
    const name = "offer\u202Efdp.exe";
    expect(fileView(named(name), file({ mime: "application/x-dosexec", kind: "document" }))).toMatchObject({
      name: "offerfdp.exe",
    });
    expect(saveName(named(name), file())).toBe("offerfdp.exe");
  });

  it("each state that did not come has its line", () => {
    const line = (state: ChatFile["state"]) =>
      fileView(named("a.mp4"), file({ state, kind: null, mime: null, size: null }));
    expect(line("too_large")).toEqual({
      how: "lost", name: "a.mp4", words: "This file is too large to keep here. Open it in WhatsApp.",
    });
    expect(line("org_full")).toEqual({
      how: "lost", name: "a.mp4", words: "There was no room to keep this file. Open it in WhatsApp.",
    });
    expect(line("failed")).toEqual({ how: "lost", name: "a.mp4", words: "This file did not arrive. Open it in WhatsApp." });
  });

  it("the line of a photo leaves out what is not known", () => {
    expect(fromLine({ sender: null, sent_at: "" })).toBe("Someone");
    expect(fromLine({ sender: "Arun", sent_at: "2026-12-09T10:00:00" })).toMatch(/^Arun, 9 Dec.*, .*10/);
  });

  it("each code has its own words, and none of the page", () => {
    const codes = ["busy", "no_file", "no_bytes", "store_failed", "offline"];
    expect(new Set(codes.map(fileWords)).size).toBe(codes.length);
    expect(fileWords("no_answer")).toBe(fileWords("store_failed"));
    expect(fileWords("constructor")).toBe(fileWords("store_failed"));
    for (const code of codes) expect(fileWords(code)).not.toBe(new TeamChatError(code).message);
  });
});

describe("the list of the files", () => {
  const listed = (n: number, over: Partial<ListedFile> = {}): ListedFile => ({
    ...file({ id: `f${n}` }), message_id: `m${n}`, name: null, sender: "Arun",
    sent_at: `2026-12-${String(30 - n).padStart(2, "0")}T10:00:00`, ...over,
  });
  const ids = (page: FilePage) => page.files.map((f) => f.id).join(" ");

  it("stands by day, with the photos in the grid and each other file in a row", () => {
    const pdf = { kind: "document", mime: "application/pdf" } as const;
    const days = fileDays(
      [listed(1), listed(2, { sent_at: "2026-12-29T09:00:00", ...pdf }), listed(3, { mime: "image/heic" }),
        listed(4, { sent_at: null }), listed(5, { sent_at: null, state: "failed", kind: null, mime: null })],
      new Date("2026-12-30T10:00:00"),
    );
    expect(days.map((d) => d.label)).toEqual(["Yesterday", expect.stringContaining("27 Dec"), "Date not known"]);
    expect(days.map((d) => [d.photos.length, d.rows.length])).toEqual([[1, 1], [0, 1], [1, 1]]);
    expect(fromLine(messageOf(listed(4, { sent_at: null, sender: null })))).toBe("Someone");
  });

  it("the filters are the kinds of the route", () => {
    expect(FILTERS.map((f) => f.kind)).toEqual([null, "image", "document", "video", "audio"]);
  });

  it("the next page goes under the list, and no file shows twice", () => {
    const now = { files: [listed(1), listed(2)], more: true };
    const made = addPage(now, { files: [listed(2), listed(3)], more: false });
    expect([ids(made), made.more]).toEqual(["f1 f2 f3", false]);
  });

  it("the first page, read again, shows a new file, drops a deleted one, and keeps the pages under it", () => {
    const now = { files: [1, 2, 3, 4, 5].map((n) => listed(n)), more: false };
    const made = freshPage(now, { files: [listed(0), listed(1), listed(3)], more: true });
    expect([ids(made), made.more]).toEqual(["f0 f1 f3 f4 f5", false]);
    // The last file of the page is new here, so the rest cannot join it.
    const far = freshPage(now, { files: [listed(8), listed(9)], more: true });
    expect([ids(far), far.more]).toEqual(["f8 f9", true]);
    expect(ids(freshPage(now, { files: [], more: false }))).toBe("");
    expect(ids(freshPage(null, { files: [listed(1)], more: false }))).toBe("f1");
    // The page ends where the list ends, and the server has more.
    const end = freshPage({ files: [listed(1)], more: false }, { files: [listed(0), listed(1)], more: true });
    expect([ids(end), end.more]).toEqual(["f0 f1", true]);
  });
});

// ── The loader ──────────────────────────────────────────────────────────────

interface Ask {
  id: string;
  signal: AbortSignal;
  give: () => Promise<void>;
  refuse: (code: string) => Promise<void>;
}

/** Let each waiting promise run. */
const settle = async () => {
  for (let i = 0; i < 10; i += 1) await Promise.resolve();
};

function open() {
  const asks: Ask[] = [];
  const live = new Set<string>();
  const count = { now: 0, most: 0 };
  const gone = vi.fn();
  let n = 0;
  const world: World = {
    read: (_chat, id, signal) =>
      new Promise<Blob>((resolve, reject) => {
        count.now += 1;
        count.most = Math.max(count.most, count.now);
        let open = true;
        const end = () => {
          if (open) count.now -= 1;
          open = false;
        };
        signal.addEventListener("abort", () => {
          end();
          reject(new DOMException("stopped", "AbortError"));
        });
        asks.push({
          id,
          signal,
          give: async () => {
            end();
            resolve(new Blob([id]));
            await settle();
          },
          refuse: async (code) => {
            end();
            reject(new TeamChatError(code));
            await settle();
          },
        });
      }),
    makeUrl: () => {
      const url = `blob:${(n += 1)}`;
      live.add(url);
      return url;
    },
    dropUrl: (url) => live.delete(url),
  };
  const loader = new FileLoader("c1", world);
  loader.whenGone(gone);
  return { loader, asks, live, count, gone };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("the loader", () => {
  it("50 photos: one request by itself, and two with a tap, which goes first", async () => {
    const { loader, asks, count } = open();
    for (let i = 0; i < 50; i += 1) loader.comesNear(`p${i}`, 1000);
    expect(asks.map((a) => a.id)).toEqual(["p0"]);
    const taps = ["d1", "d2"].map((id) => loader.take(id));
    expect(asks.map((a) => a.id)).toEqual(["p0", "d1"]);
    await asks[0].give();
    expect(asks.map((a) => a.id)).toEqual(["p0", "d1", "d2"]);
    await asks[1].give();
    expect(asks.at(-1)!.id).toBe("p1");
    await asks[2].give();
    expect(await Promise.all(taps.map(async (t) => (await t).text()))).toEqual(["d1", "d2"]);
    for (let i = 3; i < asks.length; i += 1) await asks[i].give();
    expect(asks).toHaveLength(52);
    expect(count.most).toBe(2);
  });

  it("a tap on a photo that waits puts it first, with one request for it", async () => {
    const { loader, asks } = open();
    for (const id of ["a", "b", "c"]) loader.comesNear(id, 1000);
    const bytes = loader.take("c");
    expect(asks.map((a) => a.id)).toEqual(["a", "c"]);
    await asks[1].give();
    expect(await (await bytes).text()).toBe("c");
    expect(loader.state("c").is).toBe("shown");
    await loader.take("c");
    expect(asks.filter((a) => a.id === "c")).toHaveLength(1);
  });

  it("a large picture, and one with no size, wait for Show", async () => {
    const { loader, asks } = open();
    loader.comesNear("big", AUTO_BYTES + 1);
    loader.comesNear("odd", null);
    expect([loader.state("big"), loader.state("odd")]).toEqual(Array(2).fill({ is: "ask", words: null }));
    expect(asks).toHaveLength(0);
    loader.show("big");
    expect(loader.state("big").is).toBe("loading");
    await asks[0].give();
    expect(loader.state("big").is).toBe("shown");
  });

  it("a busy answer gets one more try after its wait, and then Show", async () => {
    const { loader, asks } = open();
    loader.comesNear("a", 1000);
    await asks[0].refuse("busy");
    expect(asks).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(BUSY_WAIT_MS);
    expect(asks).toHaveLength(2);
    await asks[1].refuse("busy");
    expect(loader.state("a")).toEqual({ is: "ask", words: fileWords("busy") });
    await vi.advanceTimersByTimeAsync(BUSY_WAIT_MS * 3);
    expect(asks).toHaveLength(2);
  });

  it("a file that went has no button, and the next photo loads", async () => {
    const { loader, asks } = open();
    loader.comesNear("a", 1000);
    loader.comesNear("b", 1000);
    await asks[0].refuse("no_file");
    expect(loader.state("a")).toEqual({ is: "gone", words: fileWords("no_file") });
    expect(asks[1].id).toBe("b");
  });

  it("a photo that goes away stops, and it loads again when it comes back", async () => {
    const { loader, asks } = open();
    loader.comesNear("a", 1000);
    loader.goesAway("a");
    expect(asks[0].signal.aborted).toBe(true);
    expect(loader.state("a").is).toBe("waiting");
    loader.comesNear("a", 1000);
    await asks[1].give();
    expect(loader.state("a").is).toBe("shown");
  });

  it("a photo that a person asked for does not stop", () => {
    const { loader, asks } = open();
    loader.comesNear("a", AUTO_BYTES + 1);
    loader.show("a");
    loader.goesAway("a");
    expect(asks[0].signal.aborted).toBe(false);
  });

  it("it holds a limit of pictures, drops the oldest, and keeps the near ones", async () => {
    const { loader, asks, live } = open();
    for (let i = 0; i < HELD + 5; i += 1) {
      loader.comesNear(`p${i}`, 1000);
      await asks[i].give();
      if (i !== 0) loader.goesAway(`p${i}`);
    }
    expect(live.size).toBe(HELD);
    expect(loader.state("p0").is).toBe("shown");
    expect(loader.state("p1").is).toBe("waiting");
    expect(loader.state(`p${HELD + 4}`).is).toBe("shown");
  });

  it("the picture that left the screen last goes last, whenever it came", async () => {
    const { loader, asks } = open();
    for (let i = 0; i < HELD; i += 1) {
      loader.comesNear(`p${i}`, 1000);
      await asks[i].give();
      if (i !== 0) loader.goesAway(`p${i}`);
    }
    // It came first, and it leaves after all of the others.
    loader.goesAway("p0");
    loader.comesNear("new", 1000);
    await asks[HELD].give();
    expect(loader.state("p0").is).toBe("shown");
    expect(loader.state("p1").is).toBe("waiting");
  });

  it("a download holds no bytes", async () => {
    const { loader, asks, live } = open();
    const bytes = loader.take("d");
    await asks[0].give();
    await bytes;
    expect(live.size).toBe(0);
    expect(loader.state("d").is).toBe("waiting");
  });

  it("a person who lost the group closes it, and close drops every address", async () => {
    const { loader, asks, live, gone } = open();
    loader.comesNear("a", 1000);
    await asks[0].give();
    loader.comesNear("b", 1000);
    for (const id of ["c", "d", "e"]) loader.comesNear(id, 1000);
    await asks[1].refuse("no_chat");
    expect(gone).toHaveBeenCalledTimes(1);
    loader.close();
    expect(live.size).toBe(0);
    expect(asks[2].signal.aborted).toBe(true);
    expect(loader.state("a").is).toBe("waiting");
    expect(asks).toHaveLength(3);
  });

  it("only the photo that changed tells the page", async () => {
    const { loader, asks } = open();
    const told = { a: 0, b: 0 };
    loader.subscribe("a", () => (told.a += 1));
    const stop = loader.subscribe("b", () => (told.b += 1));
    loader.comesNear("a", 1000);
    await asks[0].give();
    expect(told).toEqual({ a: 2, b: 0 });
    stop();
    loader.comesNear("b", 1000);
    expect(told.b).toBe(0);
  });
});
