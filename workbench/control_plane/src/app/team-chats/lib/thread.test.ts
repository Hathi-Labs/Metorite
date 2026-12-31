/** The messages of one group on the screen (TC-4): what each shows, runs, days and pages. */
import { describe, expect, it } from "vitest";

import type { ChatMessage } from "./api";
import {
  EDGE_PX,
  addNewer,
  addOlder,
  heldScrollTop,
  messageView,
  nearEnd,
  nearTop,
  quoteOf,
  snippet,
  threadItems,
  threadOf,
} from "./thread";

const local = (d: number, h: number, min = 0) => new Date(2026, 11, d, h, min).toISOString();
const NOW = new Date(2026, 11, 11, 12);

let n = 0;
function msg(over: Partial<ChatMessage> = {}): ChatMessage {
  n += 1;
  return {
    id: `m${n}`, sent_at: local(9, 10), kind: "text", sender: "Arun", body: "ok", media_name: null, edited: false, ...over,
  };
}

describe("what a message shows", () => {
  it.each([
    ["<Media omitted>", null, "Photo or file, not brought in", ""],
    ["image omitted", null, "Photo, not brought in", ""],
    ["audio omitted", null, "Voice note, not brought in", ""],
    ["IMG-1.jpg (file attached)\nthe damage", "IMG-1.jpg", "Photo, not brought in", "the damage"],
    ["<attached: PTT-2.opus>", "PTT-2.opus", "Voice note, not brought in", ""],
    ["Quote rev 2.pdf (file attached)", "Quote rev 2.pdf", "File “Quote rev 2.pdf”, not brought in", ""],
    // A live source gives the caption alone, with no line of the phone.
    ["look at this", "photo.png", "Photo, not brought in", "look at this"],
  ])("a file says so quietly: %j", (body, media_name, quiet, text) => {
    const view = messageView(msg({ kind: "media", body, media_name }));
    expect([view.quiet, view.text]).toEqual([quiet, text]);
  });

  it.each([
    // The live number sends the caption of the person, also when it names the file.
    ["Please sign Offer.pdf by Friday", "Offer.pdf", "Please sign Offer.pdf by Friday"],
    ["See Offer.pdf\nand call me", "Offer.pdf", "See Offer.pdf\nand call me"],
    ["image omitted", null, "image omitted"],
    ["Offer.pdf", "Offer.pdf", ""],
    ["offer.pdf\nfinal price", "Offer.pdf", "final price"],
    ["", "Offer.pdf", ""],
    // An export writes the line of the phone, and then the caption (§7.15.9).
    ["IMG-1.jpg (file attached)", "IMG-1.jpg", ""],
    ["IMG-1.jpg (file attached)\nthe damage", "IMG-1.jpg", "the damage"],
    ["<attached: IMG-1.jpg>", "IMG-1.jpg", ""],
    ["<attached: IMG-1.jpg>\nthe damage\ncall me", "IMG-1.jpg", "the damage\ncall me"],
    ["Rates (new).pdf (file attached)\n \nfirst\nsecond", "Rates (new).pdf", "first\nsecond"],
    // The words of a person stay whole.
    ["IMG-1.jpg (file attached) is wrong", "IMG-1.jpg", "IMG-1.jpg (file attached) is wrong"],
    ["IMG-2.jpg (file attached)", "IMG-1.jpg", "IMG-2.jpg (file attached)"],
    ["<attached: >", null, "<attached: >"],
    ["(file attached)", "", "(file attached)"],
    ["the damage\nIMG-1.jpg (file attached)", "IMG-1.jpg", "the damage\nIMG-1.jpg (file attached)"],
  ])("a message with its file keeps the whole caption: %j", (body, media_name, text) => {
    const file = { id: "f", state: "stored" as const, kind: "document" as const, mime: "application/pdf", size: 9 };
    expect(messageView(msg({ kind: "media", body, media_name, file }))).toEqual({ quiet: null, icon: null, text });
  });

  it.each([
    [undefined, "", "Voice note, not brought in"],
    [null, "", "Voice note, not brought in"],
    ["working", "", "Voice note, not brought in"],
    ["constructor", "", "Voice note, not brought in"],
    ["done", "ten boxes tomorrow", "Voice note"],
    ["empty", "", "Voice note, no words in it"],
    ["no_credits", "", "Voice note. Your organization is out of AI credits."],
    ["too_long", "", "Voice note, too long to read"],
    ["failed", "", "Voice note, could not be read"],
  ])("a voice note says what became of it: %s", (voice, body, quiet) => {
    expect(messageView(msg({ kind: "voice", body, voice }))).toEqual({ quiet, icon: "Mic", text: body });
  });

  it("a deleted message shows one word, and never its line", () => {
    expect(messageView(msg({ kind: "deleted", body: "This message was deleted" }))).toEqual({
      quiet: "Deleted", icon: null, text: "",
    });
  });

  it("a text stays as it is", () => {
    expect(messageView(msg({ body: "<b>hi</b>\n*bold*" })).text).toBe("<b>hi</b>\n*bold*");
  });

  it("a body that names a property of every object is no placeholder", () => {
    expect(messageView(msg({ kind: "media", body: "constructor" })).text).toBe("constructor");
  });
});

describe("runs and days", () => {
  it("names a person once for a run, and starts a run on a new day or another person", () => {
    const items = threadItems(
      [
        msg({ sent_at: local(9, 10) }),
        msg({ sent_at: local(9, 11) }),
        msg({ sent_at: local(9, 11), sender: "Meena" }),
        msg({ sent_at: local(10, 9), sender: "Meena" }),
      ],
      NOW,
    );
    expect(items.map((i) => (i.kind === "run" ? `${i.sender} x${i.messages.length}` : i.kind === "day" ? i.label : "note"))).toEqual([
      "Wed 9 Dec", "Arun x2", "Meena x1", "Yesterday", "Meena x1",
    ]);
  });

  it("a line of WhatsApp itself ends a run", () => {
    const items = threadItems([msg(), msg({ kind: "system", sender: null, body: "Arun added Meena" }), msg()], NOW);
    expect(items.map((i) => i.kind)).toEqual(["day", "run", "note", "run"]);
  });

  it("a message with no name still has one", () => {
    const run = threadItems([msg({ sender: " " })], NOW)[1];
    expect(run.kind === "run" && run.sender).toBe("Someone");
  });
});

describe("pages", () => {
  const page = (ids: string[], older: boolean, newer: boolean) => ({
    messages: ids.map((id) => msg({ id })), has_older: older, has_newer: newer, holes: [],
  });
  const ids = (t: { messages: ChatMessage[] }) => t.messages.map((m) => m.id);

  it("an older page goes on top, and a newer one at the bottom, each message once", () => {
    const first = threadOf(page(["c", "d"], true, true));
    const up = addOlder(first, page(["a", "b", "c"], false, true));
    expect([ids(up), up.hasOlder, up.hasNewer]).toEqual([["a", "b", "c", "d"], false, true]);
    const down = addNewer(up, page(["d", "e"], true, false));
    expect([ids(down), down.hasOlder, down.hasNewer]).toEqual([["a", "b", "c", "d", "e"], false, false]);
  });

  it("holds the message under the eye when older ones come in on top", () => {
    // The content grew from 2000 to 5400, so the same message is 3400 lower.
    expect(heldScrollTop({ scrollTop: 300, scrollHeight: 2000 }, 5400)).toBe(3700);
  });

  it("asks for the next page before the edge", () => {
    const box = { scrollTop: EDGE_PX - 1, scrollHeight: 9000, clientHeight: 800 };
    expect([nearTop(box), nearEnd(box)]).toEqual([true, false]);
    expect(nearEnd({ ...box, scrollTop: 9000 - 800 - EDGE_PX + 1 })).toBe(true);
  });
});

describe("the words that a quote shows", () => {
  it("are on one line, and they leave out what stands for a photo", () => {
    expect(quoteOf("kal\n bhej  dunga ")).toBe("kal bhej dunga");
    expect(quoteOf("<Media omitted>\nThe broken pallet")).toBe("The broken pallet");
    expect([quoteOf("<Media omitted>"), quoteOf("")]).toEqual(["", ""]);
  });
});

describe("the part of a long message that a search shows", () => {
  it("shows a short text whole", () => {
    expect(snippet("Kaveri Foods moved\nto Friday", "friday")).toBe("Kaveri Foods moved to Friday");
  });

  it("starts near the first word that matches", () => {
    const text = `${"a word here ".repeat(60)}the KAVERI order ${"and more ".repeat(60)}`;
    const cut = snippet(text, "order kaveri");
    expect(cut).toContain("KAVERI order");
    expect(cut.startsWith("…")).toBe(true);
    expect(cut.length).toBeLessThan(240);
  });
});

describe("where messages may be missing (TC-8a)", () => {
  const hole = (d: number, h: number, min: number, toH = h, toMin = min) => ({
    from: local(d, h, min), to: local(d, toH, toMin),
  });
  const kinds = (items: ReturnType<typeof threadItems>) => items.map((i) => i.kind);

  it("a hole stands between the message before it and the one after it, and ends a run", () => {
    const a = msg({ sent_at: local(9, 10) });
    const b = msg({ sent_at: local(9, 14) });
    const items = threadItems([a, b], NOW, [hole(9, 11, 0, 12)]);
    expect(kinds(items)).toEqual(["day", "run", "hole", "run"]);
    expect(items[2]).toMatchObject({ hole: hole(9, 11, 0, 12) });
  });

  it("holes with no message between them show as one line that counts them", () => {
    const items = threadItems([msg({ sent_at: local(9, 10) }), msg({ sent_at: local(9, 20) })], NOW, [
      hole(9, 15, 0), hole(9, 11, 0, 13), hole(9, 12, 0),
    ]);
    expect(kinds(items)).toEqual(["day", "run", "hole", "run"]);
    expect(items[2]).toMatchObject({ hole: { from: local(9, 11), to: local(9, 15) }, times: 2 });
  });

  it("holes that touch are one hole", () => {
    const items = threadItems([], NOW, [hole(9, 11, 0, 12), hole(9, 12, 0, 13), hole(9, 11, 30)]);
    expect(items).toMatchObject([{ hole: { from: local(9, 11), to: local(9, 13) }, times: 1 }]);
  });

  it("a hole after the newest message, and one in a group with no message, still show", () => {
    expect(kinds(threadItems([msg()], NOW, [hole(9, 11, 0)]))).toEqual(["day", "run", "hole"]);
    expect(kinds(threadItems([], NOW, [hole(9, 11, 0)]))).toEqual(["hole"]);
    expect(kinds(threadItems([msg()], NOW))).toEqual(["day", "run"]);
  });

  it("a hole before the next day stands above the line of that day", () => {
    const items = threadItems([msg({ sent_at: local(8, 10) }), msg({ sent_at: local(9, 10) })], NOW, [
      hole(8, 23, 0),
    ]);
    expect(kinds(items)).toEqual(["day", "run", "hole", "day", "run"]);
  });

  it("two pages that hold one hole show it once", () => {
    const one = hole(9, 11, 0);
    const first = threadOf({ messages: [msg()], has_older: true, has_newer: false, holes: [one] });
    const joined = addOlder(first, {
      messages: [msg()], has_older: false, has_newer: true, holes: [one, hole(8, 9, 0)],
    });
    expect(joined.holes).toHaveLength(2);
    expect(addNewer(first, { messages: [], has_older: true, has_newer: false, holes: [one] }).holes).toEqual([one]);
  });
});
