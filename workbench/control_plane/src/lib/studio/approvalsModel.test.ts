// The model of /studio/approvals (J2b-4b). R7 mutations, each run once:
//  - `standing` returns act:true for the owner      -> "the owner sees no button" fails.
//  - `manifestText` drops the cut note              -> "a manifest over the page cap keeps the start and says so" fails.
//  - `manifestText` keeps the whole text            -> the same test fails.
//  - `MAX_MANIFEST_CHARS` back to 24,000            -> "a manifest at the server cap shows whole" fails.
//  - `manifestText` skips `showInvisible`           -> "an invisible character shows as an escape" fails.
//  - `clip` keeps control characters                -> "a control character becomes a space" fails.
//  - `clip` keeps U+2060 or U+FEFF                  -> "every invisible character becomes a space" fails.
//  - the summary drops `uses`, `as` or `scopes`     -> "names what each action uses" fails.
//  - `reloadsAfter` answers false for a 409         -> "a 409 loads the list again" fails.
//  - `scrollsToDetail` ignores the screen width     -> "a narrow screen brings the detail into view" fails.
import { describe, expect, it } from "vitest";

import {
  COMPACT_NOTE,
  CUT_NOTE,
  MAX_MANIFEST_CHARS,
  SERVER_MANIFEST_BYTES,
  accountWords,
  moreLine,
  reloadsAfter,
  scrollsToDetail,
  NO_ACT_OWNER,
  NO_ACT_PUBLISHER,
  clip,
  confirmCopy,
  manifestText,
  parseSelection,
  pickRow,
  selectionHref,
  standing,
  summarizeManifest,
  type PendingApproval,
} from "./approvalsModel";

const ID = "0b7e4d2a-1c3f-4a5b-8c9d-0e1f2a3b4c5d";
const row = (over: Partial<PendingApproval> = {}): PendingApproval => ({
  package_id: ID, name: "Orders", owner_email: "owen@x.io", version: 2, published_by: "pia@x.io",
  published_at: "2026-11-01T00:00:00Z", requested_by: "owen@x.io", requested_at: "2026-11-02T00:00:00Z",
  manifest: {}, ...over,
});

describe("the selection", () => {
  it("reads ?pkg and ?v", () => {
    expect(parseSelection(ID, "2")).toEqual({ pkg: ID, v: 2 });
    expect(selectionHref(ID, 2)).toBe(`/studio/approvals?pkg=${ID}&v=2`);
  });
  it("refuses anything that is not a uuid and a whole version", () => {
    expect(parseSelection("x", "2")).toBeNull();
    expect(parseSelection(ID, "0")).toBeNull();
    expect(parseSelection(ID, "1.5")).toBeNull();
    expect(parseSelection(ID, null)).toBeNull();
    expect(parseSelection(null, "1")).toBeNull();
  });
  it("picks the row by id and version", () => {
    const rows = [row(), row({ version: 3 })];
    expect(pickRow(rows, { pkg: ID, v: 3 })).toBe(rows[1]);
    expect(pickRow(rows, { pkg: ID, v: 9 })).toBeNull();
    expect(pickRow(rows, null)).toBeNull();
  });
});

describe("who may act", () => {
  it("the owner sees no button", () => {
    const s = standing(row(), "Owen@x.io");
    expect(s).toEqual({ act: false, reason: NO_ACT_OWNER });
  });
  it("the publisher sees no button", () => {
    expect(standing(row(), "pia@x.io")).toEqual({ act: false, reason: NO_ACT_PUBLISHER });
  });
  it("another member acts", () => {
    expect(standing(row(), "ada@x.io")).toEqual({ act: true });
  });
  it("an unknown viewer is not the owner, and the server still decides", () => {
    expect(standing(row({ owner_email: "" }), null)).toEqual({ act: true });
  });
});

describe("the summary", () => {
  it("lists objects, fields, actions, connections and pages as plain text", () => {
    const s = summarizeManifest({
      objects: [{ name: "order", label: "Orders", fields: [{ key: "total", type: "money" }] }],
      actions: [{ id: "order_close", title: "Close" }],
      connections: ["mcp:crm", { name: "gmail", as: "member" }],
      pages: [{ id: "home", title: "Home" }],
    });
    expect(s.objects[0]).toEqual({ name: "Orders", fields: [{ key: "total", type: "money" }], moreFields: 0 });
    expect(s.actions).toEqual([{ id: "order_close", title: "Close", uses: "" }]);
    expect(s.connections.map((c) => c.name)).toEqual(["mcp:crm", "gmail"]);
    expect(s.pages).toEqual([{ id: "home", title: "Home" }]);
  });
  it("survives a manifest of the wrong shape", () => {
    expect(summarizeManifest(null).objects).toEqual([]);
    expect(summarizeManifest("x").pages).toEqual([]);
    expect(summarizeManifest({ objects: "no", actions: 4 }).actions).toEqual([]);
  });
  it("counts what the list cap hides", () => {
    const actions = Array.from({ length: 45 }, (_, i) => ({ id: `a${i}` }));
    const s = summarizeManifest({ actions });
    expect(s.actions).toHaveLength(40);
    expect(s.moreActions).toBe(5);
  });
  it("a control character becomes a space, and a long name is cut", () => {
    expect(clip("a\u0000b\nc")).toBe("a b c");
    expect(clip("x".repeat(200))).toHaveLength(120);
    expect(clip("x".repeat(200)).endsWith("...")).toBe(true);
  });
  it("a bidi override or a zero-width mark becomes a space, so text cannot reorder what follows", () => {
    expect(clip("a\u202eb\u2066c\u200bd")).toBe("a b c d");
  });
  it("keeps markup as text and does not read it", () => {
    const s = summarizeManifest({ actions: [{ id: "<img src=x onerror=1>", title: "**do this**" }] });
    expect(s.actions[0]).toEqual({ id: "<img src=x onerror=1>", title: "**do this**", uses: "" });
  });
  it("every invisible character becomes a space, in a key and in a value", () => {
    const bad = "\u202e\u2066\u2067\u2068\u2069\u200b\u200c\u200d\u200e\u200f\u0085\u2028\u2029\u2060\u00ad\u061c\ufeff";
    expect(clip(`a${bad}b`)).toBe(`a${" ".repeat(bad.length)}b`);
    const s = summarizeManifest({ objects: [{ name: `o${bad}`, fields: [{ key: `k\u2060`, type: "text\ufeff" }] }] });
    expect(s.objects[0].name).toBe(`o${" ".repeat(bad.length)}`);
    expect(s.objects[0].fields[0]).toEqual({ key: "k ", type: "text " });
  });
  it("names what each action uses, and the account and scopes of each connection", () => {
    const s = summarizeManifest({
      actions: [{ id: "send", title: "Send", uses: "mcp:gmail.send\u202e" }],
      connections: [
        { name: "gmail", as: "member", scopes: ["gmail.send", "gmail.read\u2060"] },
        { name: "crm", as: "org" },
        "drive",
      ],
    });
    expect(s.actions[0].uses).toBe("mcp:gmail.send ");
    expect(s.connections[0]).toEqual({ name: "gmail", as: "member", scopes: ["gmail.send", "gmail.read "], moreScopes: 0 });
    expect(s.connections[1]).toEqual({ name: "crm", as: "org", scopes: [], moreScopes: 0 });
    expect(s.connections[2]).toEqual({ name: "drive", as: null, scopes: [], moreScopes: 0 });
    expect(accountWords("org")).toBe("the organization account");
    expect(accountWords("member")).toBe("the account of each member");
    expect(accountWords(null)).toContain("default");
  });
  it("counts the scopes that the list cap hides", () => {
    const scopes = Array.from({ length: 43 }, (_, i) => `s${i}`);
    const s = summarizeManifest({ connections: [{ name: "x", scopes }] });
    expect(s.connections[0].scopes).toHaveLength(40);
    expect(s.connections[0].moreScopes).toBe(3);
    expect(moreLine(3)).toBe("And 3 more. See the raw manifest.");
  });
});

describe("the raw manifest", () => {
  it("a short manifest shows whole, with no note", () => {
    const t = manifestText({ studio: 1, id: "a" });
    expect(t.cut).toBe(false);
    expect(t.note).toBeNull();
    expect(JSON.parse(t.text)).toEqual({ studio: 1, id: "a" });
  });
  it("the page cap is above the server cap", () => {
    expect(SERVER_MANIFEST_BYTES).toBe(256 * 1024);
    expect(MAX_MANIFEST_CHARS).toBeGreaterThanOrEqual(3 * SERVER_MANIFEST_BYTES);
  });
  it("a manifest at the server cap shows whole", () => {
    // About 256 KiB of compact JSON, in many short values, so the indents add a lot.
    const objects = Array.from({ length: 400 }, (_, i) => ({
      name: `o${i}`, fields: Array.from({ length: 20 }, (_, j) => ({ key: `f${j}`, type: "text" })),
    }));
    const compactLen = JSON.stringify({ objects, purpose: "" }).length;
    const manifest = { objects, purpose: "p".repeat(Math.max(0, SERVER_MANIFEST_BYTES - compactLen)) };
    expect(new TextEncoder().encode(JSON.stringify(manifest)).length).toBeLessThanOrEqual(SERVER_MANIFEST_BYTES);
    const t = manifestText(manifest);
    expect(t.cut).toBe(false);
    expect(JSON.parse(t.text)).toEqual(manifest);
  });
  it("a manifest of C1 controls at the server cap shows whole, and each control as an escape", () => {
    // U+0085 is two bytes as UTF-8 and six characters as an escape: the worst growth.
    const manifest = { purpose: "\u0085".repeat((SERVER_MANIFEST_BYTES - 20) / 2) };
    const t = manifestText(manifest);
    expect(t.cut).toBe(false);
    expect(t.text).not.toContain("\u0085");
    expect(JSON.parse(t.text)).toEqual(manifest);
  });
  it("a long manifest drops its indents, and says so", () => {
    const manifest = { objects: Array.from({ length: 30_000 }, (_, i) => ({ k: i })) };
    const t = manifestText(manifest);
    expect(t.cut).toBe(false);
    expect(t.note).toBe(COMPACT_NOTE);
    expect(JSON.parse(t.text)).toEqual(manifest);
  });
  it("a manifest over the page cap keeps the start and says so", () => {
    const t = manifestText({ purpose: "p".repeat(MAX_MANIFEST_CHARS + 500) });
    expect(t.cut).toBe(true);
    expect(t.text).toHaveLength(MAX_MANIFEST_CHARS);
    expect(t.note).toBe(CUT_NOTE);
    expect(t.length).toBeGreaterThan(MAX_MANIFEST_CHARS);
  });
  it("an invisible character shows as an escape, in a key and in a value, and the JSON keeps its value", () => {
    const chars = ["\u202e", "\u2066", "\u2069", "\u200b", "\u200f", "\u0085", "\u2028", "\u2029", "\u2060", "\u00ad", "\u061c", "\ufeff"];
    const manifest: Record<string, string> = {};
    for (const c of chars) manifest[`k${c}`] = `v${c}`;
    const t = manifestText(manifest);
    for (const c of chars) {
      expect(t.text).not.toContain(c);
      const esc = `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`;
      expect(t.text).toContain(`"k${esc}": "v${esc}"`);
    }
    expect(JSON.parse(t.text)).toEqual(manifest);
  });
});

describe("after an act", () => {
  it("a 409 loads the list again, and so does a success", () => {
    expect(reloadsAfter({ ok: false, status: 409 })).toBe(true);
    expect(reloadsAfter({ ok: true, status: 200 })).toBe(true);
    expect(reloadsAfter({ ok: false, status: 403 })).toBe(false);
  });
});

describe("the deep link on a phone", () => {
  it("a narrow screen brings the detail into view once", () => {
    expect(scrollsToDetail("p:2", null, false)).toBe(true);
    expect(scrollsToDetail("p:2", "p:2", false)).toBe(false);
    expect(scrollsToDetail(null, null, false)).toBe(false);
  });
  it("a narrow screen brings the detail into view, and a wide screen does not", () => {
    expect(scrollsToDetail("p:2", null, true)).toBe(false);
  });
});

describe("the words of the dialogs", () => {
  it("name the app and the version, and each act", () => {
    expect(confirmCopy("approve", { name: "Orders", version: 2 }).confirmLabel).toBe("Approve");
    expect(confirmCopy("reject", { name: "Orders", version: 2 }).body).toContain("version 2");
  });
});
