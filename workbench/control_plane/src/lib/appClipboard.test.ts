// Task 5785: the app clipboard. Node environment, so a fake store stands in.
import { describe, expect, it } from "vitest";

import { CLIP_TTL_MS, clearRef, copyRef, pasteIsTheRef, readRef, refToArtifact, type ClipRef } from "./appClipboard";

function fakeStore() {
  const m = new Map<string, string>();
  return {
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, v),
    removeItem: (k: string) => void m.delete(k),
    m,
  };
}
const MAIL: ClipRef = { kind: "email_attachment", id: "att-1", name: "Quote.pdf", size: 2048 };
const FILE: ClipRef = { kind: "workspace_file", path: "outputs/a.xlsx", agent: "email-assistant", name: "a.xlsx", size: 9 };
const A = "cc-chat::asha@x.io|org-a::clipboard";
const B = "cc-chat::raj@x.io|org-a::clipboard";
const A2 = "cc-chat::asha@x.io|org-b::clipboard";

describe("the app clipboard", () => {
  it("holds one reference and gives it back", () => {
    const s = fakeStore();
    expect(copyRef(MAIL, 1000, A, s)).toBe(true);
    expect(readRef(1000 + 5, A, s)).toEqual(MAIL);
    expect(copyRef(FILE, 2000, A, s)).toBe(true);
    expect(readRef(2000, A, s)).toEqual(FILE);
  });
  it("expires after 30 minutes", () => {
    const s = fakeStore();
    copyRef(MAIL, 0, A, s);
    expect(readRef(CLIP_TTL_MS - 1, A, s)).toEqual(MAIL);
    expect(readRef(CLIP_TTL_MS, A, s)).toBeNull();
    expect(s.m.has(A)).toBe(false);
  });
  it("shows nothing to another member or another org", () => {
    const s = fakeStore();
    copyRef(MAIL, 0, A, s);
    expect(readRef(1, B, s)).toBeNull();
    expect(readRef(1, A2, s)).toBeNull();
  });
  it("does nothing while no member is bound", () => {
    const s = fakeStore();
    expect(copyRef(MAIL, 0, null, s)).toBe(false);
    expect(readRef(0, null, s)).toBeNull();
    expect(s.m.size).toBe(0);
  });
  it("drops a value that does not parse or has the wrong shape", () => {
    const s = fakeStore();
    s.setItem(A, "{not json");
    expect(readRef(0, A, s)).toBeNull();
    s.setItem(A, JSON.stringify({ at: 0, ref: { kind: "email_attachment", name: "x", size: 1 } }));
    expect(readRef(0, A, s)).toBeNull();
    expect(s.m.has(A)).toBe(false);
  });
  it("refuses a reference with no id", () => {
    const s = fakeStore();
    expect(copyRef({ kind: "email_attachment", id: "", name: "x", size: 1 }, 0, A, s)).toBe(false);
  });
  it("clears", () => {
    const s = fakeStore();
    copyRef(MAIL, 0, A, s);
    clearRef(A, s);
    expect(readRef(1, A, s)).toBeNull();
  });
});

describe("a paste of text", () => {
  it("is the reference only when it is exactly the name of the held file", () => {
    expect(pasteIsTheRef("Quote.pdf", MAIL)).toBe(true);
    expect(pasteIsTheRef("  Quote.pdf \n", MAIL)).toBe(true);
    expect(pasteIsTheRef("Quote.pdf is attached", MAIL)).toBe(false);
    expect(pasteIsTheRef("hello", MAIL)).toBe(false);
    expect(pasteIsTheRef("Quote.pdf", null)).toBe(false);
    expect(pasteIsTheRef("", { ...MAIL, name: "" })).toBe(false);
  });
});

describe("a reference in a draft", () => {
  it("rides in the artifacts list, a mail attachment under the prefix", () => {
    expect(refToArtifact(MAIL)).toEqual({ path: "email-attachment:att-1", name: "Quote.pdf" });
    expect(refToArtifact(FILE)).toEqual({ path: "outputs/a.xlsx", name: "a.xlsx", agent: "email-assistant" });
  });
});
