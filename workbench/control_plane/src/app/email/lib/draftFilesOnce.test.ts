// Task 4965: a provider ADDS the files of each draft save. So a save that
// worked, then a send that failed, must not put a file on the draft twice.
// Task 7413: each composer keeps a record of the files of a draft. All names are
// synthetic.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { leaveAccount, resetAccountLeft } from "@/lib/accountLeave";
import { deleteEmail, sendDraft, type ArtifactAttachmentRef, type SendAttachment } from "./api";
import {
  continuedOf, continuesDraft, DRAFT_HAS_FILES, DRAFT_HOLDS_REMOVED_FILE, DRAFT_MAY_HOLD_FILES, draftHoldsFile, draftToReplace, draftIsUnsure, filesAfterFailure, filesForSave, filesSaved, filesTried,
  noteContinued, nothingLanded, replaceNeedsWord, STOP_READ_MS, storedFilesToTell, storedForPopOut, takeStale, withUnsure, type DraftFiles,
} from "./draftAutosave";

const file = (filename: string): SendAttachment => ({
  filename, mimeType: "application/pdf", contentB64: Buffer.from(filename).toString("base64"),
});
const A = file("a.pdf");
const B = file("b.pdf");
/** Another file with the name of A. */
const A2: SendAttachment = { ...A, contentB64: Buffer.from("a new text").toString("base64") };
const ART: ArtifactAttachmentRef = { path: "outputs/c.pdf" };

/** The draft of an earlier composer. */
interface Left { account: string; drafts: Map<string, string[]>; id: string | null; rowHasFile: boolean }
interface Composer {
  account: string;
  draftId: () => string | null;
  /** Close it, and open its draft as a DraftCard or in a new composer. */
  reopen: (as: "card" | "composer") => Composer;
  /** The thread loads again, and the row shows a file. */
  refreshRow: () => void;
  autosave: () => string;
  send: (
    files: SendAttachment[], refs?: ArtifactAttachmentRef[], session?: number, landed?: string[],
    answer?: { provider?: "gmail" | "microsoft"; status?: number },
  ) => string[] | "refused" | "failed";
}
let mailboxes = 0;

/**
 * One composer and the provider drafts that it writes. A save ADDS files. A
 * `card` keeps its one draft, as the DraftCard does. Each composer has its own
 * mailbox, unless it opens the draft of an earlier one (`left`).
 */
function composer(heldElsewhere: string[] = [], card = false, left?: Left): Composer {
  const account = left?.account ?? `acc-${(mailboxes += 1)}`;
  const drafts = left?.drafts
    ?? new Map<string, string[]>(heldElsewhere.length ? [["d1", [...heldElsewhere]]] : []);
  let id: string | null = left ? left.id : heldElsewhere.length ? "d1" : null;
  // `hasAttachments` of the row, for the flag of the composer.
  let rowHasFile = left ? left.rowHasFile : heldElsewhere.length > 0;
  // The continued draft as the thread shows it. A refresh changes it, and not
  // the flag of the composer above.
  const row = { id: id ?? undefined, hasAttachments: rowHasFile };
  let record: DraftFiles | null = null;
  let made = drafts.size;
  const write = (names: string[]) => {
    id ??= `d${(made += 1)}`;
    drafts.set(id, [...(drafts.get(id) ?? []), ...names]);
    return id;
  };
  return {
    account,
    draftId: () => id,
    reopen: (as) =>
      composer([], as === "card", { account, drafts, id, rowHasFile }),
    refreshRow: () => {
      row.hasAttachments = true;
    },
    /** The autosave sends no file. */
    autosave: () => write([]),
    /**
     * The save before a send. It answers the files of the draft. With `landed`,
     * the save fails, and the draft holds those files. `answer` is the status
     * of that failure.
     */
    send(
      files: SendAttachment[], refs: ArtifactAttachmentRef[] = [], session = 1, landed?: string[],
      answer: { provider?: "gmail" | "microsoft"; status?: number } = {},
    ): string[] | "refused" | "failed" {
      record = withUnsure(record, account, { id, session });
      const plan = filesForSave(record, { id, session }, files, refs);
      if (plan.removed === "refuse" || (card && plan.removed !== "no")) return "refused";
      if (plan.removed === "replace") {
        id = null;
        rowHasFile = false;
      }
      const before = record;
      const holdsFile = draftHoldsFile(id, rowHasFile, row);
      // The card always continues its draft.
      const tried = filesTried(
        before, { id, session }, files, refs, holdsFile, account, card || continuesDraft(id, row));
      record = tried;
      if (landed) {
        // A new draft that failed gives no id.
        if (id !== null) write(landed);
        record = filesAfterFailure(record, tried, before, answer.provider, { status: answer.status }, account);
        return "failed";
      }
      const saved = write([...plan.freshAtt.map((a) => a.filename), ...plan.freshArt.map((a) => a.path)]);
      record = filesSaved(record, { id: saved, session }, files, refs, holdsFile, account);
      rowHasFile ||= files.length + refs.length > 0;
      return drafts.get(saved) ?? [];
    },
  };
}

describe("a second Send after a failed send", () => {
  it("attaches no file twice", () => {
    const c = composer();
    expect(c.send([A], [ART])).toEqual(["a.pdf", "outputs/c.pdf"]);
    expect(c.send([A], [ART])).toEqual(["a.pdf", "outputs/c.pdf"]);
  });

  it("attaches no file twice with an autosave between", () => {
    const c = composer();
    c.autosave();
    c.send([A]);
    c.autosave();
    expect(c.send([A])).toEqual(["a.pdf"]);
  });

  it("adds only the file that the member added between", () => {
    const c = composer();
    c.send([A]);
    expect(c.send([A, B])).toEqual(["a.pdf", "b.pdf"]);
    expect(c.send([A, B])).toEqual(["a.pdf", "b.pdf"]);
  });

  it("does not send a file that the member removed between", () => {
    const c = composer();
    c.send([A, B]);
    expect(c.send([B])).toEqual(["b.pdf"]);
    expect(c.send([B])).toEqual(["b.pdf"]);
    expect(c.send([])).toEqual([]);
  });

  it("stops when a new draft would lose a file that the draft held before", () => {
    const c = composer(["from-mail-app.pdf"]);
    expect(c.send([A])).toEqual(["from-mail-app.pdf", "a.pdf"]);
    expect(c.send([])).toBe("refused");
    // The member adds it again, and the send goes with one copy.
    expect(c.send([A])).toEqual(["from-mail-app.pdf", "a.pdf"]);
  });

  it("does not read a new session, with an empty file list, as a removal", () => {
    const c = composer();
    c.send([A], [], 1);
    expect(c.send([], [], 2)).toEqual(["a.pdf"]);
  });
});

describe("the record of a composer after a failed save (task 7413)", () => {
  /** A composer with a draft from the autosave, and a failed save. */
  const halfFailed = (files: SendAttachment[], landed: string[], c = composer()) => {
    c.autosave();
    expect(c.send(files, [], 1, landed)).toBe("failed");
    return c;
  };

  it("sends the files that the composer lists", () => {
    const c = halfFailed([A, B], ["a.pdf"]);
    expect(c.send([B])).toEqual(["b.pdf"]);
    expect(halfFailed([A], ["a.pdf"]).send([])).toEqual([]);
  });

  it("sends the files that the composer lists, in a Gmail mailbox", () => {
    const c = composer();
    c.autosave();
    expect(c.send([A, B], [], 1, ["a.pdf", "b.pdf"], { provider: "gmail", status: 504 })).toBe("failed");
    expect(c.send([B])).toEqual(["b.pdf"]);
  });

  it("sends the listed file, also with the name of an earlier one", () => {
    expect(halfFailed([A], ["a.pdf"]).send([A2])).toEqual(["a.pdf"]);
  });

  it("sends the files that the composer lists, after an autosave and a second failed save", () => {
    const c = halfFailed([A, B], ["a.pdf"]);
    c.autosave();
    expect(c.send([A, B], [], 1, [])).toBe("failed");
    // The save of the new draft fails too.
    expect(c.send([B], [], 1, ["b.pdf"])).toBe("failed");
    expect(c.send([B])).toEqual(["b.pdf"]);
  });

  it("sends the files that the composer lists, after a good save and a failed one", () => {
    const c = composer();
    c.send([A]);
    expect(c.send([A, B], [], 1, ["b.pdf"])).toBe("failed");
    expect(c.send([A])).toEqual(["a.pdf"]);
  });

  it("sends each listed file again after a failed save", () => {
    expect(halfFailed([A, B], []).send([A, B])).toEqual(["a.pdf", "b.pdf"]);
  });

  it("stops when the composer keeps its draft", () => {
    // The draft has a file from before this composer.
    expect(halfFailed([A], ["a.pdf"], composer(["from-mail-app.pdf"])).send([])).toBe("refused");
    // The DraftCard has no second draft.
    expect(halfFailed([A], ["a.pdf"], composer([], true)).send([B])).toBe("refused");
  });

  it("keeps the record of a new session when a slow save of the old one ends", () => {
    const tried = filesTried(null, { id: "d2", session: 2 }, [A], [], false, "acc-s");
    const after = filesSaved(tried, { id: "d1", session: 1 }, [B], [], false, "acc-s");
    expect(filesForSave(after, { id: "d2", session: 2 }, [], []).removed).toBe("replace");
    // A refusal of the old session does not change the newer record.
    expect(filesAfterFailure(after, null, null, "gmail", { status: 422 }, "acc-s")).toBe(after);
  });

  it.each([
    ["a 422", { provider: "microsoft", status: 422 }],
    ["a Gmail 413", { provider: "gmail", status: 413 }],
  ] as const)("sends after %s, with the files that the composer then lists", (_name, answer) => {
    // A draft that held an older file, and the DraftCard. Neither can replace.
    for (const c of [composer(["old.pdf"]), composer([], true)]) {
      c.autosave();
      expect(c.send([A, B], [], 1, [], answer)).toBe("failed");
      expect(c.send([B])).toContain("b.pdf");
      expect(c.send([B])).not.toContain("a.pdf");
    }
  });

  it("keeps an earlier unsure file after a later 422", () => {
    const c = halfFailed([A], ["a.pdf"], composer([], true));
    expect(c.send([A, B], [], 1, [], { provider: "microsoft", status: 422 })).toBe("failed");
    expect(c.send([B])).toBe("refused");
  });

  it("reads only those two answers as a refusal that wrote nothing", () => {
    expect(nothingLanded("microsoft", { status: 413 })).toBe(false);
    expect(nothingLanded(undefined, { status: 413 })).toBe(false);
    for (const status of [undefined, 400, 404, 409, 500, 502, 504]) {
      expect(nothingLanded("gmail", { status }), String(status)).toBe(false);
    }
    expect(nothingLanded("gmail", new Error("Failed to fetch"))).toBe(false);
  });
});

describe("the record of a draft that opens again (task 7413)", () => {
  /** Save with `files`, get a failure, and close. */
  const closed = (files: SendAttachment[], landed: string[], c = composer()) => {
    c.autosave();
    expect(c.send(files, [], 1, landed)).toBe("failed");
    return c;
  };
  const unsure = (c: { account: string; draftId: () => string | null }) =>
    draftIsUnsure(c.account, c.draftId() ?? "");

  afterEach(() => {
    vi.unstubAllGlobals();
    resetAccountLeft();
  });

  it("a fresh card stops, and goes again once the file is back", () => {
    const card = closed([A], ["a.pdf"]).reopen("card");
    expect(card.send([])).toBe("refused");
    expect(card.send([B])).toBe("refused");
    expect(card.send([A])).toContain("a.pdf");
    expect(unsure(card)).toBe(false);
  });

  it("a continued reply stops until the file is back", () => {
    // The reply closed with A still in it. The new composer lists no file.
    const again = closed([A], ["a.pdf"]).reopen("composer");
    expect(again.send([])).toBe("refused");
    expect(again.send([B])).toBe("refused");
    // A second press stops too. With A back, the same draft goes.
    expect(again.send([])).toBe("refused");
    expect(again.send([A])).toContain("a.pdf");
  });

  it("a fresh composer stops for a draft with two files", () => {
    const older = closed([A], ["a.pdf"], composer(["from-mail-app.pdf"]));
    expect(older.reopen("composer").send([])).toBe("refused");
    // An earlier save of the same composer stored B.
    const c = composer();
    c.send([B]);
    expect(closed([A, B], ["a.pdf"], c).reopen("composer").send([])).toBe("refused");
  });

  it("holds after a second close", () => {
    const again = closed([A], ["a.pdf"]).reopen("card");
    again.autosave();
    expect(again.send([])).toBe("refused");
    expect(again.reopen("card").send([])).toBe("refused");
    expect(again.reopen("composer").send([])).toBe("refused");
  });

  it("a later save that stored the files ends the entry", () => {
    const c = closed([A], ["a.pdf"]);
    expect(unsure(c)).toBe(true);
    c.send([A]);
    expect(unsure(c)).toBe(false);
    expect(c.reopen("card").send([])).not.toBe("refused");
  });

  it("a refusal that wrote nothing gives the earlier entry back", () => {
    const answer = { provider: "microsoft", status: 422 } as const;
    const c = composer();
    c.autosave();
    c.send([A], [], 1, [], answer);
    expect(unsure(c)).toBe(false);
    const kept = closed([A], ["a.pdf"]);
    kept.send([A, B], [], 1, [], answer);
    expect(kept.reopen("card").send([B])).toBe("refused");
    expect(kept.reopen("card").send([A])).toContain("a.pdf");
  });

  it("keeps the mailbox in the key", () => {
    const c = closed([A], ["a.pdf"]);
    const draft = { id: c.draftId(), session: 1 };
    expect(withUnsure(null, "another-mailbox", draft)).toBeNull();
    expect(withUnsure(null, c.account, draft)?.tried.size).toBe(1);
  });

  it("holds the keys of files only, never their content", () => {
    const c = closed([A], ["a.pdf"]);
    const kept = withUnsure(null, c.account, { id: c.draftId(), session: 1 });
    expect([...kept!.tried].join()).toContain("a.pdf");
    expect([...kept!.tried].join()).not.toContain(A.contentB64);
  });

  it("ends when the page leaves its account", () => {
    const c = closed([A], ["a.pdf"]);
    leaveAccount();
    expect(unsure(c)).toBe(false);
  });

  const server = (status: number) => {
    const fetched = vi.fn(async () => new Response(JSON.stringify({ sent: true }), { status }));
    vi.stubGlobal("fetch", fetched);
    return fetched;
  };

  it("a delete of the draft ends the entry, and a delete that failed keeps it", async () => {
    const c = closed([A], ["a.pdf"]);
    server(500);
    await expect(deleteEmail(c.draftId()!)).rejects.toThrow();
    expect(unsure(c)).toBe(true);
    server(200);
    await deleteEmail(c.draftId()!);
    expect(unsure(c)).toBe(false);
  });

  it("a replaced draft ends its entry with the delete after the send", async () => {
    const c = closed([A], ["a.pdf"]);
    const old = c.draftId()!;
    // The open composer has its own record, so it replaces the draft.
    expect(c.send([])).toEqual([]);
    expect(draftIsUnsure(c.account, old)).toBe(true);
    server(200);
    await deleteEmail(old);
    expect(draftIsUnsure(c.account, old)).toBe(false);
  });

  it("`sendDraft` asks the record first, and a stop makes no request", async () => {
    const c = closed([A], ["a.pdf"]);
    const fetched = server(200);
    await expect(sendDraft(c.account, c.draftId()!)).rejects.toThrow(DRAFT_HOLDS_REMOVED_FILE);
    expect(fetched).not.toHaveBeenCalled();
    // The member adds the file again, and the send of the card goes.
    const card = c.reopen("card");
    card.send([A]);
    await expect(sendDraft(c.account, card.draftId()!)).resolves.toMatchObject({ sent: true });
    expect(unsure(c)).toBe(false);
  });

  it("a send and a delete end the entry only after the answer", () => {
    const api = readFileSync(join(process.cwd(), "src/app/email/lib/api.ts"), "utf-8");
    expect(api).toMatch(/"\/email\/drafts\/send"[\s\S]{0,1200}?forgetUnsure\(draftId, accountId\);/);
    expect(api).toMatch(/method: "DELETE" \}\);\s*forgetUnsure\(id\);/);
  });
});

describe("the record and the row of a continued draft (task 7413)", () => {
  /** A composer that continues a draft. Its row shows no file yet. */
  const continuing = (held: string[]) => composer([], false, {
    account: `acc-row-${(mailboxes += 1)}`, drafts: new Map([["d1", held]]), id: "d1", rowHasFile: false,
  });

  it("stops after a failed save and a change of the list", () => {
    const c = continuing(["stored.pdf"]);
    c.refreshRow();
    expect(c.send([B], [], 1, [])).toBe("failed");
    expect(c.send([])).toBe("refused");
    expect(c.send([B])).toEqual(["stored.pdf", "b.pdf"]);
  });

  it("stops after a good save and a change of the list", () => {
    const c = continuing(["stored.pdf"]);
    c.refreshRow();
    expect(c.send([B])).toEqual(["stored.pdf", "b.pdf"]);
    expect(c.send([])).toBe("refused");
  });

  it("stops when the row changes after the failed save", () => {
    const c = continuing(["stored.pdf"]);
    expect(c.send([B], [], 1, [])).toBe("failed");
    c.refreshRow();
    expect(c.send([])).toBe("refused");
  });

  it("replaces a continued text draft after a save that worked", () => {
    const c = continuing([]);
    expect(c.send([B])).toEqual(["b.pdf"]);
    expect(c.send([])).toEqual([]);
    // A good save ends the unsure files of the draft.
    const again = continuing([]);
    expect(again.send([B], [], 1, ["b.pdf"])).toBe("failed");
    expect(again.send([])).toBe("refused");
    again.send([B]);
    expect(again.send([])).toEqual([]);
  });

  it("counts the files of its own save as its own", () => {
    const c = composer();
    c.autosave();
    expect(c.send([B])).toEqual(["b.pdf"]);
    c.refreshRow();
    expect(c.send([])).toEqual([]);
  });

  it("reads the row of the same draft only", () => {
    const row = { id: "d1", hasAttachments: true };
    expect(draftHoldsFile("d1", false, row)).toBe(true);
    expect(draftHoldsFile("d2", false, row)).toBe(false);
    expect(draftHoldsFile(null, false, row)).toBe(false);
    expect(draftHoldsFile("d2", true, null)).toBe(true);
    const text = { id: "d1", hasAttachments: false };
    expect([draftHoldsFile("d1", false, text), continuesDraft("d1", text)]).toEqual([false, true]);
    expect([continuesDraft("d2", row), continuesDraft(null, row), continuesDraft(null, null)]).toEqual([false, false, false]);
  });

  it.each([
    ["EmailDetail", "replyHasFileRef", "storedRow"],
    ["ComposePanel", "draftHasFileRef", "continued"],
  ])("%s gives the line and both records the same draft and row", (name, flag, row) => {
    const src = readFileSync(join(process.cwd(), `src/app/email/components/${name}.tsx`), "utf-8");
    expect(src).toContain(`const holdsFile = draftHoldsFile(draftId, isLive() && ${flag}.current, ${row});`);
    expect(src).toContain("setHadFile((was) => was ?? holdsFile);");
    expect(src.replace(/\s+/g, " ")).toContain(
      `holdsFile, fromId, continuesDraft(draftId, ${row})); draftFilesRef.current = tried;`);
    expect(src).toMatch(/draftFilesRef\.current = filesSaved\([^;]{0,200}\sholdsFile, fromId\);/);
  });

  it("the hand-over of the pop-out names the draft of its row", () => {
    expect(storedForPopOut({ id: "d1", hasAttachments: true }, null, [])?.id).toBe("d1");
  });
});

describe("one stop before a continued draft gives way to a new one (task 7413)", () => {
  afterEach(resetAccountLeft);
  const read = (name: string) => readFileSync(join(process.cwd(), `src/app/email/components/${name}.tsx`), "utf-8");

  /** A press `ms` after now, with the composer on screen. */
  const after = (ms: number, shown = true) => ({ at: Date.now() + ms, shown });
  const later = after(STOP_READ_MS * 10);

  it("stops once for each continued draft, and never for another one", () => {
    noteContinued("once-1");
    noteContinued("once-2");
    expect(replaceNeedsWord([null, "made-here"], after(0))).toBe(false);
    expect(replaceNeedsWord(["once-1"], after(0))).toBe(true);
    expect(replaceNeedsWord(["once-1"], later)).toBe(false);
    // A second continued draft has its own stop.
    expect(replaceNeedsWord(["once-1", "once-2"], later)).toBe(true);
    expect(replaceNeedsWord(["once-1", "once-2"], later)).toBe(false);
  });

  it("counts the next press only after the time to read, and a held key never", () => {
    noteContinued("fast-1");
    let now = 1_000_000;
    const clock = vi.spyOn(Date, "now").mockImplementation(() => now);
    const press = () => replaceNeedsWord(["fast-1"], { at: now, shown: true });
    expect(press()).toBe(true);
    now += 150;
    expect(press()).toBe(true);
    // A held key presses each 40 ms, for 4 seconds.
    for (let i = 0; i < 100; i += 1) {
      now += 40;
      expect(press()).toBe(true);
    }
    // A press that waited for a save counts from the press, not from its end.
    const at = now + 200;
    now += 5_000;
    expect(replaceNeedsWord(["fast-1"], { at, shown: true })).toBe(true);
    now += STOP_READ_MS - 1;
    expect(press()).toBe(true);
    now += STOP_READ_MS;
    expect(press()).toBe(false);
    // It stays told: no later press stops.
    now += 1;
    expect(press()).toBe(false);
    clock.mockRestore();
  });

  it("does not count a stop that no one could see", () => {
    noteContinued("gone-1");
    expect(replaceNeedsWord(["gone-1"], after(0, false))).toBe(true);
    // The next Send that the member sees still stops, and then the one after goes.
    expect(replaceNeedsWord(["gone-1"], later)).toBe(true);
    expect(replaceNeedsWord(["gone-1"], later)).toBe(false);
  });

  it("names the draft that a Send would replace", () => {
    const draft = { id: "d1", session: 1 };
    const saved = filesSaved(null, { id: "d1", session: 1 }, [A], [], false, "acc-r");
    expect(draftToReplace(saved, "acc-r", draft, [A], [])).toBeNull();
    expect(draftToReplace(saved, "acc-r", draft, [], [])).toBe("d1");
    // A draft with a file from before stays.
    const held = filesSaved(null, { id: "d1", session: 1 }, [A], [], true, "acc-r");
    expect(draftToReplace(held, "acc-r", draft, [], [])).toBeNull();
  });

  it("keeps a continued draft until the mail went out", () => {
    noteContinued("left-1");
    const stale = ["made-here", "left-1"];
    expect(continuedOf(stale)).toEqual(["left-1"]);
    expect(takeStale(stale, false)).toEqual(["made-here"]);
    expect(stale).toEqual(["left-1"]);
    // The stop does not free it, because the member can still go back.
    replaceNeedsWord(stale, after(0));
    expect(takeStale(stale, false)).toEqual([]);
    expect(takeStale(stale, true)).toEqual(["left-1"]);
    expect(stale).toEqual([]);
  });

  it("ends when the page leaves its account", () => {
    noteContinued("leave-1");
    leaveAccount();
    expect(replaceNeedsWord(["leave-1"], after(0))).toBe(false);
  });

  it("has its words once", () => {
    expect(DRAFT_MAY_HOLD_FILES).toBe(
      "This draft may have files that are not shown here. They will not be sent. Press Send again to send without them.");
  });

  it.each(["EmailDetail", "ComposePanel"])("%s stops before it leaves the draft, and deletes after the send", (name) => {
    const src = read(name);
    // At the press, before each wait, and again after the waits.
    const press = src.indexOf("if (replaceNeedsWord([leaving, ...stale], { at: pressedAt, shown: true })) {");
    const stop = src.indexOf("if (replaceNeedsWord([replaced, ...stale], { at: pressedAt, shown })) {");
    const drain = src.indexOf("if (direct) await settleSaves(autosave);");
    expect(press).toBeGreaterThan(src.indexOf("const pressedAt = Date.now();"));
    expect(press).toBeLessThan(drain);
    expect(drain).toBeLessThan(stop);
    expect(src.match(/replaceNeedsWord\(\[/g)).toHaveLength(2);
    // A composer that is not on screen tells the page, and its draft stays untold.
    expect(src).toContain("const onScreen = () => isLive() && shownRef.current;");
    expect(src).toContain("const shown = onScreen();");
    expect(src.slice(stop, stop + 400)).toMatch(
      /const words = shown \? DRAFT_MAY_HOLD_FILES : SEND_STOPPED_UNSEEN;\s*keepText\(\);[\s\S]*showSendFailure\(words, shown\);\s*return;/);
    expect(stop).toBeGreaterThan(src.indexOf('removed === "refuse") throw new Error(DRAFT_HOLDS_REMOVED_FILE);'));
    expect(stop).toBeLessThan(src.indexOf('removed === "replace" && draftId) {'));
    expect(src).toMatch(/await sendDraft\(fromId, saved\.id\);\s*if \(stale\.includes\(saved\.id\)\)[^;]*;\s*dropDrafts\(stale, true\);/);
    // No other call deletes before the send.
    expect(src.match(/dropDrafts\([^)]*true\)/g)).toHaveLength(1);
  });

  it("the reply notes the draft that it continues, and the pop-out takes the stop along", () => {
    const detail = read("EmailDetail");
    expect(detail).toContain("if (held) noteContinued(held.id);");
    expect(detail).toContain("left: continuedOf(stale) };");
    expect(detail).toContain("sendError: sendErr === DRAFT_MAY_HOLD_FILES ? sendErr : undefined,");
    const panel = read("ComposePanel");
    expect(panel).toContain("openedStale.push(...(left ?? []));");
    expect(panel).toContain("staleDraftsRef.current = openedStale;");
    // A Send of a window that opened again reads the files too.
    expect(panel.indexOf("if (files) draftFilesRef.current = {"))
      .toBeLessThan(panel.indexOf("if (sessionRef.current !== opened) return;"));
  });

  it("the card records that it continues its draft", () => {
    expect(read("ConversationView").replace(/\s+/g, " ")).toContain(
      "draft.hasAttachments, accountId, true); draftFilesRef.current = tried;");
  });
});

it("the words of a stop name each way out", () => {
  expect(DRAFT_HOLDS_REMOVED_FILE).toBe(
    "The draft can still hold a file that you removed. Add the file again, or copy your text, discard this draft and start a new one.");
});

describe("the line about the stored files of a draft (task 7413)", () => {
  const stored = { hasAttachments: true, attachments: [{ filename: "old.pdf" }] };

  it("a draft with a stored file shows the line, with the names that the page holds", () => {
    expect(storedFilesToTell(stored, "gmail", null, [])).toEqual(["old.pdf"]);
    expect(storedFilesToTell({ hasAttachments: true }, "microsoft", null, [])).toEqual([]);
    // A file with the same name in the card changes nothing.
    expect(storedFilesToTell(stored, "gmail", null, ["old.pdf"])).toEqual(["old.pdf"]);
  });

  it("a draft row with a new id shows the line", () => {
    const c = composer();
    c.autosave();
    expect(c.send([A], [], 1, ["a.pdf"])).toBe("failed");
    // The next sync gives the draft a new row. A fresh card opens it.
    const row = { id: "new-row", hasAttachments: true };
    expect(draftIsUnsure(c.account, row.id)).toBe(false);
    expect(withUnsure(null, c.account, { id: row.id, session: 0 })).toBeNull();
    expect(storedFilesToTell(row, "gmail", null, [])).not.toBeNull();
  });

  it("a draft with no stored file shows no line", () => {
    expect(storedFilesToTell({ hasAttachments: false }, "gmail", null, [])).toBeNull();
    // An IMAP draft shows no line.
    expect(storedFilesToTell(stored, "imap", null, [])).toBeNull();
  });

  it("a file added in this card alone shows no line, also after its save", () => {
    expect(storedFilesToTell({ hasAttachments: false }, "gmail", null, ["a.pdf"])).toBeNull();
    const now = { hasAttachments: true, attachments: [{ filename: "a.pdf" }] };
    expect(storedFilesToTell(now, "gmail", false, ["a.pdf"])).toBeNull();
  });

  it("a stored file keeps the line after a save of this card", () => {
    const now = { hasAttachments: true, attachments: [{ filename: "a.pdf" }, { filename: "old.pdf" }] };
    expect(storedFilesToTell(now, "gmail", true, ["a.pdf"])).toEqual(["old.pdf"]);
  });

  it("a composer that continues no draft shows no line", () => {
    expect(storedFilesToTell(null, "gmail", null, [])).toBeNull();
  });

  it("the pop-out tells the stored files, and not the files of the reply", () => {
    expect(storedForPopOut(stored, null, [])).toEqual(stored);
    const both = { hasAttachments: true, attachments: [{ filename: "a.pdf" }, { filename: "old.pdf" }] };
    expect(storedForPopOut(both, true, ["a.pdf"])).toEqual(stored);
    expect(storedForPopOut(both, false, ["a.pdf"])).toBeUndefined();
    expect(storedForPopOut(null, null, [])).toBeUndefined();
  });

  const read = (path: string) => readFileSync(join(process.cwd(), "src/app/email", path), "utf-8");

  it.each([
    ["the draft card", "ConversationView", "draft={draft}", "onClick={send}"],
    ["the inline reply", "EmailDetail", "draft={storedRow}", 'icon="Send" loading={sending}'],
    ["the full composer", "ComposePanel", "draft={continued}", "onClick={handleSend}"],
  ])("%s draws the one line above Send", (_place, name, draft, sendButton) => {
    const src = read(`components/${name}.tsx`);
    const line = src.indexOf("<DraftFilesNote");
    expect(line).toBeGreaterThan(0);
    expect(line).toBeLessThan(src.indexOf(sendButton));
    expect(src.slice(line, line + 200)).toContain(draft);
    // It notes the row before its own save changes it.
    const noted = src.indexOf("setHadFile((was) => was ?? ");
    expect(noted).toBeGreaterThan(0);
    expect(noted).toBeLessThan(src.indexOf("draftFilesRef.current = tried;"));
    expect(src).not.toContain("already has files attached");
  });

  it("the continued reply and the pop-out give the line its draft", () => {
    const detail = read("components/EmailDetail.tsx");
    expect(detail).toContain("setContinued(held);");
    expect(detail).toMatch(/storedFiles: replyBcc\.trim\(\) \? undefined : storedForPopOut\(/);
    expect(read("page.tsx")).toContain("storedFiles={composeDefaults?.storedFiles}");
    expect(read("components/ComposePanel.tsx")).toContain("setContinued(storedFiles ?? null);");
  });

  it("the line has its words once, in the quiet note style", () => {
    const note = read("components/DraftFilesNote.tsx");
    expect(note).toContain("text-[11px] leading-snug text-muted-foreground");
    expect(note).toContain("{DRAFT_HAS_FILES}");
    expect(DRAFT_HAS_FILES).toBe(
      "This draft already has files attached, and they will be sent with it. To leave one out, discard this draft and start a new one.");
  });
});

it("the chat reply card shows why its send stopped (task 7413)", () => {
  const src = readFileSync(join(process.cwd(), "src/components/email/EmailToolCards.tsx"), "utf-8");
  expect(src).toContain('setFailure(err instanceof Error ? err.message : "");');
  expect(src).toContain('{failure || "Something went wrong."}');
});

describe("each composer asks the one guard", () => {
  const source = (name: string) => readFileSync(
    join(process.cwd(), `src/app/email/components/${name}.tsx`), "utf-8");

  it.each(["ComposePanel", "ConversationView", "EmailDetail"])("%s", (name) => {
    const src = source(name);
    expect(src).toContain("filesForSave(");
    expect(src).toContain("draftFilesRef.current = filesSaved(");
    // The draft save takes only the fresh files.
    expect(src).toMatch(
      /await saveDraft\([\s\S]{0,600}?attachments: freshAtt\.length \? freshAtt : undefined,\s*artifacts: freshArt\.length \? freshArt : undefined,/,
    );
    expect(src).toContain("DRAFT_HOLDS_REMOVED_FILE");
    // It joins the record of an earlier composer first.
    expect(src).toMatch(
      /draftFilesRef\.current = withUnsure\(\s*draftFilesRef\.current, (fromId|accountId), [^;]{0,120};\s*const \{ freshAtt, freshArt, removed \} = filesForSave\(/,
    );
    // Task 7413: the record comes before the save.
    expect(src).toMatch(
      /const before = draftFilesRef\.current;\s*const tried = filesTried\([^;]{0,300};\s*draftFilesRef\.current = tried;\s*const saved = await saveDraft\([\s\S]{0,600}?attachments: freshAtt/,
    );
    // Only the failure of that save asks, never the failure of the send.
    expect(src).toMatch(
      /\.catch\(\(err: unknown\) => \{\s*draftFilesRef\.current = filesAfterFailure\(\s*draftFilesRef\.current, tried, before, (fromAccount\?\.)?provider, err, (fromId|accountId)\);\s*throw err;\s*\}\);\s*draftFilesRef\.current = filesSaved\(/,
    );
  });

  it("the pop-out hands over the files and their record, or stays and says why (task 7413)", () => {
    const src = source("EmailDetail");
    const from = src.indexOf("const popOutToComposer =");
    const pop = src.slice(from, src.indexOf("cmdRef.current =", from));
    const stop = pop.search(/removed === "refuse"\) \{\s*setSendErr\(DRAFT_HOLDS_REMOVED_FILE\);\s*return;/);
    expect(stop).toBeGreaterThan(0);
    expect(stop).toBeLessThan(pop.indexOf("autosave.drain("));
    expect(pop.indexOf("withUnsure(")).toBeGreaterThan(0);
    expect(pop.indexOf("withUnsure(")).toBeLessThan(stop);
    expect(pop).toContain("attachments: replyAttachments,");
    expect(pop).toContain("artifacts: replyArtifacts,");
    expect(source("ComposePanel")).toContain(
      "if (files) draftFilesRef.current = { ...files, session: opened };");
  });

  it("the full composer uses the record of the reply (task 7413)", () => {
    // The record of the reply (session 7), as the composer (session 1) takes it.
    const tried = filesTried(null, { id: "d1", session: 7 }, [A, B], [], false, "acc-p");
    const plan = filesForSave({ ...tried!, session: 1 }, { id: "d1", session: 1 }, [B], []);
    expect([plan.removed, plan.freshAtt]).toEqual(["replace", [B]]);
    const saved = filesSaved(null, { id: "d1", session: 7 }, [A], [], false, "acc-p");
    const again = filesForSave({ ...saved!, session: 1 }, { id: "d1", session: 1 }, [A], []);
    expect([again.removed, again.freshAtt]).toEqual(["no", []]);
  });

  it.each(["ComposePanel", "EmailDetail"])("%s keeps the draft that its send saved", (name) => {
    expect(source(name)).toMatch(
      /draftFilesRef\.current = filesSaved\([\s\S]{0,800}?draftIdRef\.current = saved\.id;/,
    );
  });
});
