// Task 5783: the shared drop zone. Node environment, so the helpers are
// called with plain objects, and the wiring is fenced by reading the source.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { dragHasFiles, filesOf, leavesZone, pasteAction } from "./useFileDrop";
import type { ClipRef } from "./appClipboard";

const file = (name: string) => ({ name, size: 3 }) as unknown as File;
const item = (f: File | null, dir = false) =>
  ({ kind: "file", getAsFile: () => f, webkitGetAsEntry: () => ({ isDirectory: dir }) }) as unknown as DataTransferItem;

describe("a drag", () => {
  it("holds files only when the types say Files", () => {
    expect(dragHasFiles(["Files"])).toBe(true);
    expect(dragHasFiles(["text/plain", "Files"])).toBe(true);
    expect(dragHasFiles(["text/plain"])).toBe(false);
    expect(dragHasFiles(["text/uri-list"])).toBe(false);
    expect(dragHasFiles(undefined)).toBe(false);
  });
});

describe("a leave", () => {
  it("to a child of the zone keeps the zone, and a leave to the outside ends it", () => {
    const child = {};
    const zone = { contains: (n: unknown) => n === child } as unknown as Element;
    expect(leavesZone(zone, child as EventTarget)).toBe(false);
    expect(leavesZone(zone, {} as EventTarget)).toBe(true);
    expect(leavesZone(zone, null)).toBe(true);
  });
});

describe("the files of a drop", () => {
  it("gives each file", () => {
    const dt = { items: [item(file("a.pdf")), item(file("b.png"))], files: [] } as unknown as DataTransfer;
    expect(filesOf(dt).map((f) => f.name)).toEqual(["a.pdf", "b.png"]);
  });
  it("leaves out a folder, and a drop of only a folder gives nothing", () => {
    const mixed = { items: [item(file("a.pdf")), item(file("dir"), true)], files: [] } as unknown as DataTransfer;
    expect(filesOf(mixed).map((f) => f.name)).toEqual(["a.pdf"]);
    const only = { items: [item(file("dir"), true)], files: [] } as unknown as DataTransfer;
    expect(filesOf(only)).toEqual([]);
  });
  it("falls back to the file list when the browser gives no items", () => {
    const dt = { items: [], files: [file("c.txt")] } as unknown as DataTransfer;
    expect(filesOf(dt).map((f) => f.name)).toEqual(["c.txt"]);
    expect(filesOf(null)).toEqual([]);
  });
});

const HELD: ClipRef = { kind: "email_attachment", id: "att-1", name: "Quote.pdf", size: 10 };
const paste = (types: string[], text: string, files: File[] = []) =>
  ({
    types,
    getData: (t: string) => (t === "text/plain" ? text : ""),
    items: files.map((f) => item(f)),
    files,
  }) as unknown as DataTransfer;

describe("a paste", () => {
  it("of the name that Copy wrote, with the reference held, attaches the reference", () => {
    expect(pasteAction(paste(["text/plain"], "Quote.pdf"), HELD)).toEqual({ kind: "ref", ref: HELD });
  });
  it("of other text stays text, and so does the name with no reference held", () => {
    expect(pasteAction(paste(["text/plain"], "Quote.pdf is here"), HELD)).toBeNull();
    expect(pasteAction(paste(["text/plain"], "hello"), HELD)).toBeNull();
    expect(pasteAction(paste(["text/plain"], "Quote.pdf"), null)).toBeNull();
  });
  it("of an OS file attaches the file, before any reference", () => {
    const a = pasteAction(paste(["Files"], "", [file("shot.png")]), HELD);
    expect(a?.kind).toBe("files");
    expect(a && a.kind === "files" ? a.files.map((f) => f.name) : []).toEqual(["shot.png"]);
  });
  it("of a file that comes with text stays text", () => {
    expect(pasteAction(paste(["Files", "text/plain"], "cell", [file("x.png")]), HELD)).toBeNull();
  });
  it("of nothing does nothing", () => {
    expect(pasteAction(null, HELD)).toBeNull();
    expect(pasteAction(paste([], ""), HELD)).toBeNull();
  });
});

// R7 fence "drop-one-path": each composer takes a drop through useFileDrop and
// calls its OWN add function, the one of the Attach button. No second path.
describe("the composers", () => {
  const read = (p: string) => readFileSync(join(__dirname, "..", p), "utf8");
  it.each([
    ["app/email/components/ComposePanel.tsx", "addFiles"],
    ["app/email/components/ConversationView.tsx", "addFiles"],
    ["app/email/components/EmailDetail.tsx", "addReplyFiles"],
  ])("%s attaches a drop and a paste with %s", (path, add) => {
    const src = read(path);
    expect(src).toContain("useFileDrop(");
    expect(src).toContain("guardWindow:");
    expect(src).toContain(`onFiles: (f) => void ${add}(f)`);
    expect(src).toContain("{...drop.zoneProps}");
    expect(src).toContain("onPaste={drop.onPaste}");
    expect(src).toContain("reference: { read: () => readRef()");
    expect(src).toContain("<PasteRefChip");
    expect(src).toContain("<DropOverlay");
    expect(src).not.toContain("onDrop=");
  });
  it("the chat composer uses the same hook and keeps no copy of the rules", () => {
    const src = read("components/AgentChat.tsx");
    expect(src).toContain("useFileDrop(");
    expect(src).not.toContain("setDragOver");
  });
  it("EmailDetail calls the drop hook above its `if (!email)` return (rules of hooks)", () => {
    const src = read("app/email/components/EmailDetail.tsx");
    expect(src.indexOf("useFileDrop({")).toBeGreaterThan(0);
    expect(src.indexOf("useFileDrop({")).toBeLessThan(src.indexOf("// Keep state in sync when email changes"));
  });
  it("the overlay hides from a screen reader", () => {
    expect(read("components/DropOverlay.tsx")).toContain('aria-hidden="true"');
  });
});
