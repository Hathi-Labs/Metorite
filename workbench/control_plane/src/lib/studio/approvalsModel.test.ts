// The model of /studio/approvals (J2b-4b). R7 mutations, each run once:
//  - `standing` returns act:true for the owner      -> "the owner sees no button" fails.
//  - `manifestText` drops the cut note              -> "a manifest over the page cap keeps the start and says so" fails.
//  - `manifestText` keeps the whole text            -> the same test fails.
//  - `MAX_MANIFEST_CHARS` back to 24,000            -> "a manifest at the server cap shows whole" fails.
//  - `manifestText` skips `showInvisible`           -> "an invisible character shows as an escape" fails.
//  - `clip` keeps control characters                -> "a control character becomes a space" fails.
//  - `clip` keeps U+2060 or U+FEFF                  -> "every invisible character becomes a space" fails.
//  - a class drops out of `INVISIBLE_SOURCE`         -> "no code point of the classes survives" fails.
//  - `showInvisible` escapes one unit of an astral   -> "an astral mark shows as two escapes" fails.
//  - `approveBlock` lets an unsafe number through    -> "a number past MAX_SAFE_INTEGER turns Approve off" fails.
//  - the summary uses `clip` and not `clipSummary`   -> "a cut name points at the raw manifest" fails.
//  - the summary drops `uses`, `as` or `scopes`     -> "names what each action uses" fails.
//  - `reloadsAfter` answers false for a 409         -> "a 409 loads the list again" fails.
//  - `scrollsToDetail` ignores the screen width     -> "a narrow screen brings the detail into view" fails.
import { describe, expect, it } from "vitest";

import {
  addedApiWarning,
  kindWord,
  accountBlock,
  accountLine,
  accountName,
  accountPicks,
  approvalRows,
  CHOOSE_BLOCKS_APPROVE,
  CLIP_MARK,
  CONNECT_BLOCKS_APPROVE,
  COMPACT_NOTE,
  CUT_BLOCKS_APPROVE,
  CUT_NOTE,
  NUMBER_BLOCKS_APPROVE,
  SHAPE_BLOCKS_APPROVE,
  WORST_GROWTH,
  approveBlock,
  showInvisible,
  MAX_MANIFEST_CHARS,
  SERVER_MANIFEST_BYTES,
  accountWords,
  moreLine,
  reloadsAfter,
  scrollsToDetail,
  doneWords,
  halfDoneWords,
  needChip,
  needSentence,
  STILL_CLOSED,
  NO_ACT_OWNER,
  NO_ACT_OWNER_ACCOUNT,
  NO_ACT_PUBLISHER,
  NO_ACT_PUBLISHER_ACCOUNT,
  clip,
  confirmCopy,
  manifestText,
  parseSelection,
  pickRow,
  selectionHref,
  standing,
  summarizeManifest,
  approveHash,
  holdsCode,
  NO_SCOPES_DECLARED,
  packageLines,
  runLine,
  scopeWords,
  TOOL_ERROR_BLOCKS_APPROVE,
  TOOL_FILE_ORDER,
  TOOL_LOADING_BLOCKS_APPROVE,
  toolBlock,
  toolFiles,
  toolRetry,
  type PendingApproval,
  type ToolReview,
  type ToolRun,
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
    expect(SERVER_MANIFEST_BYTES).toBe(1024 * 1024);
    expect(WORST_GROWTH).toBe(6);
    expect(MAX_MANIFEST_CHARS).toBeGreaterThanOrEqual(WORST_GROWTH * SERVER_MANIFEST_BYTES);
  });
  it("a manifest at the server cap shows whole", () => {
    // About 1 MiB of compact JSON, in many short values, so the indents add a lot.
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
  it("a manifest of U+007F at the server cap shows whole, and each one as an escape", () => {
    // U+007F is one byte as UTF-8 and six characters as an escape: the worst growth.
    const manifest = { purpose: "\u007f".repeat(SERVER_MANIFEST_BYTES - 20) };
    expect(new TextEncoder().encode(JSON.stringify(manifest)).length).toBeLessThanOrEqual(SERVER_MANIFEST_BYTES);
    const t = manifestText(manifest);
    expect(t.cut).toBe(false);
    expect(t.text).not.toContain("\u007f");
    expect(JSON.parse(t.text)).toEqual(manifest);
  });
  it("a manifest of C1 controls at the server cap shows whole", () => {
    const manifest = { purpose: "\u0085".repeat((SERVER_MANIFEST_BYTES - 20) / 2) };
    const t = manifestText(manifest);
    expect(t.cut).toBe(false);
    expect(JSON.parse(t.text)).toEqual(manifest);
  });
  it("a long manifest drops its indents, and says so", () => {
    const manifest = { objects: Array.from({ length: 320_000 }, (_, i) => ({ k: i })) };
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

// The classes, written here once more, so a class that drops out of the model turns red.
const CLASSES = new RegExp(
  "[\\p{Default_Ignorable_Code_Point}\\p{Cc}\\p{Cf}\\p{Cs}\\p{Co}\\p{Cn}\\p{Zl}\\p{Zp}\\p{Zs}\\u2800\\uFFFC]",
  "u",
);
const inClasses = (cp: number) => cp !== 0x20 && CLASSES.test(String.fromCodePoint(cp));
const allInClasses = (): number[] => {
  const out: number[] = [];
  for (let cp = 0; cp <= 0x10ffff; cp++) if (inClasses(cp)) out.push(cp);
  return out;
};

describe("every code point of the invisible classes", () => {
  const points = allInClasses();
  // An "a" between each one, so two lone surrogates never join into a pair.
  const text = points.map((cp) => `a${String.fromCodePoint(cp)}`).join("");
  const survives = (out: string) => {
    for (const c of out) if (c !== " " && c !== "\n" && CLASSES.test(c)) return c.codePointAt(0)!.toString(16);
    return null;
  };

  it("holds the code points that the verifier named", () => {
    for (const cp of [0xe0041, 0xe0100, 0x2800, 0x1d173, 0x180b, 0x1bca0, 0x13430, 0xfff0, 0x0600, 0x06dd,
      0x070f, 0x08e2, 0x110bd, 0xe000, 0xfffc, 0x00a0, 0x3000, 0x007f]) {
      expect(inClasses(cp), cp.toString(16)).toBe(true);
    }
    expect(points.length).toBeGreaterThan(900_000);
  });
  it("no code point of the classes survives clip", () => {
    const out = clip(text, Number.MAX_SAFE_INTEGER);
    expect(survives(out)).toBeNull();
    expect(out).toBe("a ".repeat(points.length));
  });
  it("no code point of the classes survives showInvisible, and the JSON keeps its value", () => {
    const json = JSON.stringify({ [`k${text.slice(0, 2000)}`]: text });
    const out = showInvisible(json);
    expect(survives(out)).toBeNull();
    expect(JSON.parse(out)).toEqual(JSON.parse(json));
  });
  it("no code point of the classes survives the raw block, in a key or a value", () => {
    const manifest = { [`k${String.fromCodePoint(0xe0041)}`]: `v${String.fromCodePoint(0xe0041, 0x2800, 0xfffc, 0x3000)}` };
    const t = manifestText(manifest);
    expect(survives(t.text)).toBeNull();
    expect(t.text).toContain('"k\\udb40\\udc41": "v\\udb40\\udc41\\u2800\\ufffc\\u3000"');
    expect(JSON.parse(t.text)).toEqual(manifest);
  });
  it("an astral mark shows as two escapes", () => {
    expect(showInvisible(`"${String.fromCodePoint(0xe0041)}"`)).toBe('"\\udb40\\udc41"');
  });
  it("a plain space and a line break stay", () => {
    expect(showInvisible('{\n  "a": "b c"\n}')).toBe('{\n  "a": "b c"\n}');
  });
});

describe("what turns Approve off", () => {
  it("a missing or non-object manifest turns Approve off", () => {
    for (const m of [null, undefined, "x", 4, [1]]) {
      expect(approveBlock(m, manifestText(m))).toBe(SHAPE_BLOCKS_APPROVE);
    }
    expect(approveBlock({}, manifestText({}))).toBeNull();
  });
  it("a cut turns Approve off", () => {
    expect(approveBlock({ a: 1 }, { cut: true })).toBe(CUT_BLOCKS_APPROVE);
  });
  it("a number past MAX_SAFE_INTEGER turns Approve off", () => {
    const m = JSON.parse('{"objects":[{"fields":[{"max":9007199254740993}]}]}');
    expect(approveBlock(m, manifestText(m))).toBe(NUMBER_BLOCKS_APPROVE);
    expect(approveBlock({ n: Number.MAX_SAFE_INTEGER, f: 1.5 }, { cut: false })).toBeNull();
  });
});

describe("a cut in the summary", () => {
  it("a cut name points at the raw manifest", () => {
    const s = summarizeManifest({
      actions: [{ id: "x".repeat(300) }],
      connections: [{ name: "c", scopes: ["s".repeat(300)] }],
    });
    expect(s.actions[0].id.endsWith(CLIP_MARK)).toBe(true);
    expect(s.connections[0].scopes[0].endsWith(CLIP_MARK)).toBe(true);
    expect(CLIP_MARK).toContain("See the raw manifest.");
  });
});

// SBX-6d (`agent_sandbox.md` §12.7 done-when 19). R7 mutations, each run once on 2026-12-04:
//  - `toolFiles` sorts every path by name          -> "puts the five files of a tool first" fails.
//  - `toolFiles` skips `showInvisible`             -> "shows an invisible character in a file" fails.
//  - `scopeWords` answers "None." for a null list  -> "tells a missing list from an empty one" fails.
//  - `toolBlock` answers null while loading        -> "Approve waits for the read" fails.
//  - `approveHash` sends a hash of no files        -> "sends the hash only for code on screen" fails.
//  - `toolRetry` answers false for an error        -> "offers Try again only after a failed read" fails.
describe("the code of a tool version", () => {
  const review = (over: Partial<ToolReview> = {}): ToolReview => ({
    package_id: ID, name: "Orders", owner_email: "owen@x.io", version: 2, published_by: "pia@x.io",
    published_at: null, files: {}, files_sha256: null, scopes: { read: null, write: null },
    packages: {}, runs: [], ...over,
  });

  it("puts the five files of a tool first, then the rest by name", () => {
    const files = { "z.py": "", "main.py": "", "a.txt": "", "smoke.json": "", "SKILL.md": "",
      "tool.json": "", "requirements.lock": "" };
    expect(toolFiles(files).map((f) => f.path)).toEqual([...TOOL_FILE_ORDER, "a.txt", "z.py"]);
  });
  it("shows an invisible character in a file as an escape, and cuts nothing", () => {
    const long = "x".repeat(300_000);
    const [f] = toolFiles({ "main.py": `a‮b\n${long}` });
    expect(f.text).toContain("\\u202e");
    expect(f.text.endsWith(long)).toBe(true);
  });
  it("reads a file that is not text as JSON", () => {
    expect(toolFiles({ "x.json": { a: 1 } })[0].text).toBe('{"a":1}');
  });
  it("tells a missing list of scopes from an empty one", () => {
    expect(scopeWords(null)).toBe(NO_SCOPES_DECLARED);
    expect(scopeWords([])).toBe("None.");
    expect(scopeWords(["crm.read", "projects.read"])).toBe("crm.read, projects.read");
  });
  it("lists the pinned packages by name", () => {
    expect(packageLines({ requests: "2.32.3", httpx: "0.27.0" })).toEqual(["httpx 0.27.0", "requests 2.32.3"]);
    expect(packageLines(null)).toEqual([]);
  });
  it("says a run in words, with the writes and the error only when they occurred", () => {
    const base: ToolRun = { phase: "run", outcome: "succeeded", version: 1, exit_code: 0, wall_ms: 812,
      api_reads: 2, writes_held: 0, writes_approved: 0, writes_refused: 0, error_class: null,
      started_at: null, ended_at: null };
    expect(runLine(base)).toBe("run: succeeded. Version 1. 812 ms. 2 reads.");
    expect(runLine({ ...base, outcome: "failed", exit_code: 1, writes_held: 2, writes_approved: 1,
      writes_refused: 1, error_class: "contract" }))
      .toBe("run: failed. Version 1. 812 ms. 2 reads. Writes held 2, approved 1, refused 1. Exit code 1. Error: contract.");
  });
  it("Approve waits for the read, and stays off when it failed", () => {
    expect(toolBlock({ kind: "loading" })).toBe(TOOL_LOADING_BLOCKS_APPROVE);
    expect(toolBlock({ kind: "error", detail: "x" })).toBe(TOOL_ERROR_BLOCKS_APPROVE);
    expect(toolBlock({ kind: "ready", review: review() })).toBeNull();
  });
  it("offers Try again only after a failed read, and says so in the block", () => {
    expect(toolRetry({ kind: "error", detail: "x" })).toBe(true);
    expect(toolRetry({ kind: "loading" })).toBe(false);
    expect(toolRetry({ kind: "ready", review: review() })).toBe(false);
    expect(TOOL_ERROR_BLOCKS_APPROVE.endsWith("Try again.")).toBe(true);
  });
  it("sends the hash only for code on screen", () => {
    const code = review({ files: { "main.py": "x" }, files_sha256: "a".repeat(64) });
    expect(holdsCode(code)).toBe(true);
    expect(approveHash({ kind: "ready", review: code })).toBe("a".repeat(64));
    expect(approveHash({ kind: "ready", review: review({ files_sha256: "b".repeat(64) }) })).toBeUndefined();
    expect(approveHash({ kind: "loading" })).toBeUndefined();
    expect(approveHash({ kind: "error", detail: "x" })).toBeUndefined();
  });
});

// CONN-2 (`ai_studio_rows/CONN-2.md`), each run once on 2026-12-31:
//  - `accountPicks` sends no `consent_id`              -> "sends the connection and the consent on screen" fails.
//  - `chosenAccount` takes the first of two            -> "two accounts wait for a choice" fails.
//  - `openNeeds` keeps an approved need                -> "an approved account is not sent again" fails.
//  - `standing` ignores the owner of an account row    -> "the owner and the publisher cannot approve" fails.
describe("the accounts that an app reads with (CONN-2)", () => {
  const acc = (id: string, by = "ada@x.io", sign_in = "account") =>
    ({ connection_id: `id-${id}`, consent_id: `consent-${id}`, connected_by: by, sign_in });
  const need = (state: string, accounts = [acc("1")], provider = "mcp:erp") =>
    ({ provider, label: "ERP server", state, accounts });
  const base: PendingApproval = { package_id: "0b7e4d2a-1c3f-4a5b-8c9d-0e1f2a3b4c5d", name: "Orders", owner_email: "owen@x.io",
    version: 2, published_by: "pia@x.io", published_at: null, requested_by: "owen@x.io", requested_at: null,
    manifest: {} };

  it("lists the approved versions whose account waits after the pending ones", () => {
    const rows = approvalRows({ approvals: [base], account_approvals: [{ ...base, version: 1 }] });
    expect(rows.map((r) => [r.version, r.account_only === true])).toEqual([[2, false], [1, true]]);
  });
  it("a server with the switch off gives the list as it was", () => {
    expect(approvalRows({ approvals: [base] })).toEqual([base]);
    expect(accountPicks(base, {})).toEqual([]);
    expect(accountBlock(base, {})).toBeNull();
    expect(confirmCopy("approve", base).title).toBe("Approve this version?");
  });
  it("sends the connection and the consent on screen", () => {
    expect(accountPicks({ accounts: [need("new")] }, {}))
      .toEqual([{ provider: "mcp:erp", connection_id: "id-1", consent_id: "consent-1" }]);
  });
  it("a reconnected account asks again", () => {
    expect(accountPicks({ accounts: [need("changed")] }, {})).toHaveLength(1);
    expect(needSentence(need("changed"))).toContain("needs a new one");
  });
  it("an approved account is not sent again", () => {
    expect(accountPicks({ accounts: [need("approved"), need("not_connected", [])] }, {})).toEqual([]);
  });
  it("two accounts wait for a choice", () => {
    const two = { accounts: [need("new", [acc("1"), acc("2", "bo@x.io", "key")])] };
    expect(accountBlock(two, {})).toBe(CHOOSE_BLOCKS_APPROVE);
    expect(accountPicks(two, {})).toEqual([]);
    expect(accountBlock(two, { "mcp:erp": "id-2" })).toBeNull();
    expect(accountPicks(two, { "mcp:erp": "id-2" })[0].consent_id).toBe("consent-2");
  });
  it("an account that nobody connected stops the account approve, and not the version approve", () => {
    const accounts = [need("not_connected", [])];
    expect(accountBlock({ accounts, account_only: true }, {})).toBe(CONNECT_BLOCKS_APPROVE);
    expect(accountBlock({ accounts }, {})).toBeNull();
  });
  it("the owner and the publisher cannot approve the account, and read why", () => {
    const row = { ...base, account_only: true };
    expect(standing(row, "Owen@x.io")).toEqual({ act: false, reason: NO_ACT_OWNER_ACCOUNT });
    expect(standing(row, "pia@x.io")).toEqual({ act: false, reason: NO_ACT_PUBLISHER_ACCOUNT });
    expect(standing(row, "ada@x.io")).toEqual({ act: true });
  });
  it("the dialog names the connection and whose account it is", () => {
    const copy = confirmCopy("approve", { ...base, account_only: true, accounts: [need("new")] });
    expect(copy.confirmLabel).toBe("Approve account");
    expect(copy.body).toContain("ERP server: The account of ada@x.io.");
    const both = confirmCopy("approve", { ...base, accounts: [need("new")] });
    expect(both.title).toBe("Approve this version and its account?");
    expect(both.body).toContain("can then install for the organization");
    expect(confirmCopy("reject", { ...base, accounts: [need("new")] }).title).toBe("Reject this version?");
  });
  // CONN-3b mutations, each run once on 2027-01-01:
  //  - `kindWord` answers null for `api`            -> "names the kind beside the connection" fails.
  //  - `warningNote` reads no `added_api`           -> "warns one time before the approve" fails.
  it("names the kind beside the connection (CONN-3b)", () => {
    expect(["api", "mcp", "account", undefined, "later"].map((kind) => kindWord({ kind })))
      .toEqual(["API", "MCP server", "Account", null, null]);
    const twins = [{ ...need("new", [acc("1")], "api:acme"), label: "acme", kind: "api" }, { ...need("new", [acc("2")], "mcp:acme"), label: "acme", kind: "mcp" }];
    const copy = confirmCopy("approve", { ...base, account_only: true, accounts: twins });
    expect(copy.body).toContain("acme (API): The account of ada@x.io.");
    expect(copy.body).toContain("acme (MCP server): The account of ada@x.io.");
  });
  it("warns one time before the approve of an API that the company added (CONN-3b)", () => {
    const api = (added: boolean, state = "new", id = "api:acme") => ({ ...need(state, [acc("1")], id), label: id.slice(4), kind: "api", added_api: added });
    const body = (...accounts: ReturnType<typeof api>[]) => confirmCopy("approve", { ...base, accounts }).body;
    const one = "Your company added the API acme. At some services, reading data can also change it. Approve only when you know that acme does not do that.";
    expect(addedApiWarning(["acme"])).toBe(one);
    expect(body(api(true))).toMatch(/\n\nYour company added the API acme\.[^\n]*$/);
    const two = body(api(true), api(true, "changed", "api:other"));
    expect(two.match(/Your company added/g)).toHaveLength(1);
    expect(two).toContain("the APIs acme, other.");
    // A reviewed API, one that is approved already, a server and a reject have none.
    for (const quiet of [body(api(false)), body(api(true, "approved")), confirmCopy("approve", { ...base, accounts: [need("new")] }).body,
      confirmCopy("reject", { ...base, accounts: [api(true)] }).body]) expect(quiet).not.toContain("Your company added");
    expect(body(api(true), api(false, "new", "api:zoho_books"))).toContain("the API acme.");
  });
  it("tells a sign-in from a key, and two accounts of one person apart", () => {
    expect(accountLine(acc("1", "ada@x.io", "key"))).toContain("A shared connection that ada@x.io added");
    const all = [acc("aaaa"), acc("bbbb")];
    expect(new Set(all.map((a) => accountName(a, all))).size).toBe(2);
    expect(accountName(all[0], [all[0]])).toBe("ada@x.io, own sign-in");
  });
  it("does not say that the app reads while another connection is closed", () => {
    const row = { ...base, account_only: true, accounts: [need("new"), need("not_connected", [], "gmail")] };
    expect(doneWords(row, "approved")).toContain(STILL_CLOSED);
    expect(doneWords(row, "approved")).not.toContain("can read with it now");
    expect(confirmCopy("approve", row).body).toContain(STILL_CLOSED);
    expect(needChip(row.accounts[1])).toBe("Not connected");
  });
  it("says that the version is approved and its account is not, with the sentence of the server", () => {
    expect(halfDoneWords(base, "The account changed, so read it again."))
      .toBe("Orders, version 2 is approved, but its account still waits, so it cannot read yet. The account changed, so read it again.");
  });
  it("says what the approve of the account did", () => {
    expect(doneWords({ ...base, account_only: true }, "approved"))
      .toBe("Orders, version 2: account approved. The app can read with it now.");
    expect(doneWords(base, "approved")).toBe("Orders, version 2: approved.");
  });
});
