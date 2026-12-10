// Task 4965: a provider ADDS the files of each draft save. So a save that
// worked, then a send that failed, must not put a file on the draft twice.
// All names are synthetic.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import type { ArtifactAttachmentRef, SendAttachment } from "./api";
import { filesForSave, filesSaved, type DraftFiles } from "./draftAutosave";

const file = (filename: string): SendAttachment => ({
  filename, mimeType: "application/pdf", contentB64: Buffer.from(filename).toString("base64"),
});
const A = file("a.pdf");
const B = file("b.pdf");
const ART: ArtifactAttachmentRef = { path: "outputs/c.pdf" };

/** One composer and the provider drafts that it writes. A save ADDS files. */
function composer(heldElsewhere: string[] = []) {
  const drafts = new Map<string, string[]>(heldElsewhere.length ? [["d1", [...heldElsewhere]]] : []);
  let id: string | null = heldElsewhere.length ? "d1" : null;
  let record: DraftFiles | null = null;
  let made = drafts.size;
  const write = (names: string[]) => {
    id ??= `d${(made += 1)}`;
    drafts.set(id, [...(drafts.get(id) ?? []), ...names]);
    return id;
  };
  return {
    /** The autosave sends no file. */
    autosave: () => write([]),
    /** The save before a send. It answers what the mail would carry. */
    send(files: SendAttachment[], refs: ArtifactAttachmentRef[] = [], session = 1): string[] | "refused" {
      const plan = filesForSave(record, { id, session }, files, refs);
      if (plan.removed === "refuse") return "refused";
      if (plan.removed === "replace") id = null;
      const hadFile = id !== null && (drafts.get(id)?.length ?? 0) > 0;
      const saved = write([...plan.freshAtt.map((a) => a.filename), ...plan.freshArt.map((a) => a.path)]);
      record = filesSaved(record, { id: saved, session }, files, refs, hadFile);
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
  });

  it.each(["ComposePanel", "EmailDetail"])("%s keeps the draft that its send saved", (name) => {
    expect(source(name)).toMatch(
      /draftFilesRef\.current = filesSaved\([\s\S]{0,500}?draftIdRef\.current = saved\.id;/,
    );
  });
});
