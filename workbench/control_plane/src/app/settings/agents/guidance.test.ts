// WS-MCP SW-31b, task 7329 — Settings → Rules for AI agents, as pure decisions.
//
// Spec: `project-docs/specs/agent_coordination.md` SW-31.
//
// vitest runs in the node environment here, so this file holds the pure
// helpers of `guidance.ts`, draws the History list with
// `renderToStaticMarkup`, and reads the page source for its wiring.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { buildProjectTree } from "@/lib/accessTree";
import { isKnownIcon } from "@/lib/icons";

import { GuidanceHistory } from "./GuidanceHistory";
import { RulesInForce } from "./RulesInForce";
import {
  EMPTY_EDITOR,
  GUIDANCE_MAX,
  ORG_SCOPE,
  RULE_EXAMPLES,
  addExample,
  counter,
  editorReducer,
  editorText,
  effectiveKey,
  effectiveReadOf,
  historyKey,
  historyReadOf,
  isTurnedOff,
  projectIdOf,
  saveFailure,
  scopeOptions,
  versionSummary,
  ruleFrom,
  whoReads,
  withoutTitle,
  writeRefusal,
  writtenWhen,
  type RuleBlock,
  type GuidanceVersion,
} from "./guidance";

const HERE = join(__dirname);
const read = (name: string) => readFileSync(join(HERE, name), "utf-8");

const TREE = buildProjectTree({
  rows: [
    {
      id: "s1",
      name: "Engineering",
      children: [
        { id: "p1", name: "Gateway", children: [] },
        { id: "p2", name: "Old site", archived_at: "2026-01-01T00:00:00Z", children: [] },
      ],
    },
  ],
  personal: [{ id: "me1", name: "My work", children: [] }],
});

describe("the scope picker", () => {
  it("starts with the whole organization, then the tree in order", () => {
    const opts = scopeOptions(TREE);
    expect(opts.map((o) => o.value)).toEqual([ORG_SCOPE, "s1", "p1", "p2"]);
    expect(opts[0]).toMatchObject({ label: "Whole company", projectId: null });
  });

  it("indents by depth and marks an archived project", () => {
    const opts = scopeOptions(TREE);
    expect(opts.map((o) => o.depth)).toEqual([0, 1, 2, 2]);
    expect(opts[1].label).toBe("Engineering");
    expect(opts[3]).toMatchObject({ archived: true, label: "Old site (archived)" });
  });

  it("leaves the personal tree out, because guidance refuses it", () => {
    expect(scopeOptions(TREE).some((o) => o.value === "me1")).toBe(false);
  });

  it("still offers the whole organization when the tree did not load", () => {
    expect(scopeOptions(undefined).map((o) => o.value)).toEqual([ORG_SCOPE]);
  });

  it("maps the org value to a null project", () => {
    expect(projectIdOf(ORG_SCOPE)).toBeNull();
    expect(projectIdOf("p1")).toBe("p1");
  });
});

describe("the counter", () => {
  it("counts against 8,000", () => {
    expect(GUIDANCE_MAX).toBe(8000);
    expect(counter("abc")).toEqual({ used: 3, over: false, label: "3 of 8,000 characters" });
    expect(counter("x".repeat(8000)).over).toBe(false);
  });

  it("says how far over the limit the text is", () => {
    expect(counter("x".repeat(8012))).toEqual({
      used: 8012,
      over: true,
      label: "12 characters over the limit of 8,000",
    });
  });
});

describe("the summary of a version", () => {
  it("is the first line with text, without a heading mark", () => {
    expect(versionSummary("\n\n## Tests first\nRun them.")).toBe("Tests first");
    expect(versionSummary("- Keep PRs small")).toBe("Keep PRs small");
  });

  it("cuts a long line", () => {
    const s = versionSummary("a".repeat(200));
    expect(s.length).toBe(80);
    expect(s.endsWith("…")).toBe(true);
  });

  it("names a cleared scope", () => {
    expect(versionSummary("   \n ")).toBe("Cleared (no text)");
  });
});

describe("why a member cannot save", () => {
  it("the org level needs the admin capability", () => {
    expect(writeRefusal({ projectId: null, canManageOrg: true })).toBeNull();
    expect(writeRefusal({ projectId: null, canManageOrg: false })).toMatch(/Only an admin/);
  });

  it("a project waits for its facts, and shows no refusal while it waits", () => {
    expect(writeRefusal({ projectId: "p1", canManageOrg: false })).toBeNull();
    expect(writeRefusal({ projectId: "p1", canManageOrg: false, nodeFailed: false })).toBeNull();
  });

  it("a failed read of the facts refuses, so Save never stays on unchecked", () => {
    expect(writeRefusal({ projectId: "p1", canManageOrg: true, nodeFailed: true })).toBe(
      "Could not check who can change this project. Try again.",
    );
  });

  it("good facts win over an older failed read", () => {
    expect(
      writeRefusal({ projectId: "p1", canManageOrg: true, node: { can_write_grants: true }, nodeFailed: true }),
    ).toBeNull();
  });

  it("a project needs the write floor of a lead", () => {
    expect(writeRefusal({ projectId: "p1", canManageOrg: true, node: { can_write_grants: true } })).toBeNull();
    expect(writeRefusal({ projectId: "p1", canManageOrg: true, node: { can_write_grants: false } })).toMatch(
      /project lead or a project admin/,
    );
  });

  it("an archived project cannot change", () => {
    expect(
      writeRefusal({ projectId: "p2", canManageOrg: true, node: { archived_at: "2026-01-01", can_write_grants: true } }),
    ).toMatch(/archived/);
    expect(writeRefusal({ projectId: "p2", canManageOrg: true, node: { status: "archived" } })).toMatch(/archived/);
  });
});

describe("the dark router and the words of a failed save", () => {
  it("tells the dark 404 from a hidden project", () => {
    expect(isTurnedOff(404, "Not Found")).toBe(true);
    expect(isTurnedOff(404, "Project not found")).toBe(false);
    expect(isTurnedOff(403, "Not Found")).toBe(false);
  });

  it("keeps the gateway's reason of a refusal", () => {
    expect(saveFailure(403, "Only an organization admin can change it.")).toBe(
      "Only an organization admin can change it.",
    );
    expect(saveFailure(409, "This project is archived, so its agent guidance cannot change.")).toMatch(/archived/);
  });

  it("says what to do, and never shows a raw status", () => {
    for (const status of [0, 404, 422, 500, 502]) {
      const words = saveFailure(status, null);
      expect(words).not.toMatch(/\b(?:HTTP|[45]\d\d)\b/);
      expect(words.length).toBeGreaterThan(20);
    }
    expect(saveFailure(404, "Not Found")).toMatch(/not turned on/);
  });

  it("a 422 says the length only when the text is too long", () => {
    expect(saveFailure(422, null, 8001)).toMatch(/longer than 8,000/);
    expect(saveFailure(422, null, 12)).not.toMatch(/8,000/);
    expect(saveFailure(422, [{ msg: "bad" }], 12)).not.toMatch(/8,000/);
    expect(saveFailure(422, "project_id must be a project id or null.", 12)).toBe(
      "project_id must be a project id or null.",
    );
  });
});

describe("the history read", () => {
  it("a 200 gives the rows, and a strange body gives none", () => {
    const row = { id: "v1", project_id: null, version: 1, body: "a", written_by: "a@x", written_at: null };
    expect(historyReadOf(200, { rows: [row] })).toEqual({ kind: "ok", rows: [row] });
    expect(historyReadOf(200, null)).toEqual({ kind: "ok", rows: [] });
  });

  it("the dark 404 is the off state, not an error", () => {
    expect(historyReadOf(404, { detail: "Not Found" })).toEqual({ kind: "off" });
  });

  it("a hidden project, a closed app and a fault throw friendly words", () => {
    expect(() => historyReadOf(404, { detail: "Project not found" })).toThrow(/gone, or you cannot see it/);
    expect(() => historyReadOf(403, { detail: "x" })).toThrow(/needs access to Projects/);
    expect(() => historyReadOf(500, null)).toThrow(/connection dropped/);
  });
});

describe("the editor", () => {
  const v = (id: string, body: string, version = 1) => ({
    id, project_id: null, version, body, written_by: "a@x", written_at: null,
  });

  it("'Use this text' only copies the version into the editor and closes it", () => {
    const opened = editorReducer(EMPTY_EDITOR, { type: "open", scope: "org", id: "v1" });
    const used = editorReducer(opened, { type: "use", scope: "org", text: "old rule" });
    expect(used.drafts).toEqual({ org: "old rule" });
    expect(used.open).toBeNull();
    expect(used.saving).toBeNull();
    expect(used.saved).toEqual({});
    expect(editorText(used, "org", [v("v2", "new rule", 2)])).toEqual({ text: "old rule", dirty: true });
  });

  it("keeps a draft for each scope", () => {
    let s = editorReducer(EMPTY_EDITOR, { type: "edit", scope: "org", text: "a" });
    s = editorReducer(s, { type: "edit", scope: "p1", text: "b" });
    expect(editorText(s, "org", []).text).toBe("a");
    expect(editorText(s, "p1", []).text).toBe("b");
    s = editorReducer(s, { type: "discard", scope: "org" });
    expect(editorText(s, "org", [v("v1", "saved")])).toEqual({ text: "saved", dirty: false });
    expect(s.drafts).toEqual({ p1: "b" });
  });

  it("the note and the save belong to one scope", () => {
    let s = editorReducer(EMPTY_EDITOR, { type: "save-start", scope: "org" });
    expect(s.saving).toBe("org");
    s = editorReducer(s, { type: "save-failed", scope: "org", text: "No." });
    expect(s.saving).toBeNull();
    expect(s.note).toEqual({ scope: "org", kind: "error", text: "No." });
    // An edit in another scope leaves the note of this scope alone.
    s = editorReducer(s, { type: "edit", scope: "p1", text: "x" });
    expect(s.note?.scope).toBe("org");
    // An edit in this scope clears it.
    s = editorReducer(s, { type: "edit", scope: "org", text: "y" });
    expect(s.note).toBeNull();
  });

  it("a failed save keeps the draft", () => {
    let s = editorReducer(EMPTY_EDITOR, { type: "edit", scope: "org", text: "typed" });
    s = editorReducer(s, { type: "save-start", scope: "org" });
    s = editorReducer(s, { type: "save-failed", scope: "org", text: "No." });
    expect(editorText(s, "org", [v("v1", "older")])).toEqual({ text: "typed", dirty: true });
  });

  it("after a save the editor never flashes the old text", () => {
    let s = editorReducer(EMPTY_EDITOR, { type: "edit", scope: "org", text: "new" });
    s = editorReducer(s, { type: "save-start", scope: "org" });
    s = editorReducer(s, { type: "save-done", scope: "org", id: "v2", version: 2 });
    expect(s.note).toEqual({ scope: "org", kind: "ok", text: "Saved as version 2." });
    // The History still shows the old head: the draft stays on screen.
    expect(editorText(s, "org", [v("v1", "old")]).text).toBe("new");
    // The head shows the saved version: the editor follows the History.
    expect(editorText(s, "org", [v("v2", "new", 2), v("v1", "old")])).toEqual({ text: "new", dirty: false });
    // A later save by someone else shows, and no stale draft hides it.
    expect(editorText(s, "org", [v("v2", "new", 2)]).dirty).toBe(false);
    // A new edit after the save counts again.
    s = editorReducer(s, { type: "edit", scope: "org", text: "newer" });
    expect(editorText(s, "org", [v("v2", "new", 2)])).toEqual({ text: "newer", dirty: true });
  });
});

describe("dates and keys", () => {
  it("writes a date that reads the same in India and in the US", () => {
    expect(writtenWhen("2026-11-07T09:05:00Z")).toMatch(/Nov 2026/);
    expect(writtenWhen(null)).toBe("");
    expect(writtenWhen("not a date")).toBe("");
  });

  it("keys each scope's history apart", () => {
    expect(historyKey(null)).toBe("agent-guidance/history");
    expect(historyKey("p1")).toBe("agent-guidance/history?project_id=p1");
  });

  it("keys the rules of each place apart", () => {
    expect(effectiveKey(null)).toBe("agent-guidance/effective");
    expect(effectiveKey("p1")).toBe("agent-guidance/effective?project_id=p1");
  });
});

describe("the History list", () => {
  const rows: GuidanceVersion[] = [
    { id: "v2", project_id: null, version: 2, body: "# Ship small\nAlways.", written_by: "a@x.example", written_at: "2026-11-07T09:05:00Z" },
    { id: "v1", project_id: null, version: 1, body: "Old rule", written_by: "b@x.example", written_at: "2026-11-01T09:05:00Z" },
  ];
  const draw = (props: Partial<Parameters<typeof GuidanceHistory>[0]>) =>
    renderToStaticMarkup(createElement(GuidanceHistory, { rows, openId: null, onOpen: () => {}, ...props }));

  it("shows the version, who and the first line", () => {
    const html = draw({});
    expect(html).toContain("Version 2");
    expect(html).toContain("a@x.example");
    expect(html).toContain("Ship small");
  });

  it("opens one version read-only, with Use this text for a writer only", () => {
    expect(draw({ openId: "v1", onUse: () => {} })).toContain("Use this text");
    const reader = draw({ openId: "v1" });
    expect(reader).toContain("read-only");
    expect(reader).not.toContain("Use this text");
  });

  it("draws nothing before the first save", () => {
    expect(draw({ rows: [] })).toBe("");
  });
});

describe("the page's wiring", () => {
  const page = read("page.tsx");
  const history = read("GuidanceHistory.tsx");

  it("reads through the one cache and draws a skeleton on a miss", () => {
    expect(page).toMatch(/useCachedResource\(/);
    expect(page).toMatch(/<Skeleton\b/);
  });

  it("reuses the one tree read of the consent screen", () => {
    expect(page).toMatch(/fetch\("\/api\/projects\/tree"/);
    expect(page).toMatch(/buildProjectTree\(/);
  });

  it("sends each request with a literal path, so the parity fence can read it", () => {
    expect(page).toMatch(/fetch\("\/api\/agent-guidance", \{/);
    expect(page).toMatch(/fetch\(`\/api\/agent-guidance\/history\?/);
    expect(page).toMatch(/fetch\(`\/api\/agent-guidance\/effective\?/);
  });

  it("names only icons that exist", () => {
    for (const src of [page, history]) {
      for (const [, name] of src.matchAll(/\b(?:name|icon)="([A-Z]\w+)"/g)) {
        expect(isKnownIcon(name), name).toBe(true);
      }
    }
  });
});

// ── Task 7329 ───────────────────────────────────────────────────────────────

const block = (level: RuleBlock["level"], body: string, source: RuleBlock["source"] = {}): RuleBlock => ({
  id: `${level}-${body}`, level, source, body,
});

const BUILT_IN = block("default", "# Default guidance for agents\n\n- Work from a brief.");

describe("the rules in force", () => {
  const draw = (blocks: RuleBlock[], dropped = 0) =>
    renderToStaticMarkup(
      createElement(RulesInForce, { rules: { blocks, dropped, mira: false }, product: "Metorite" }),
    );

  it("keeps the order of the server, with the built-in rules last and fixed", () => {
    const html = draw([
      block("project", "P rule", { name: "Website" }),
      block("space", "S rule", { name: "Marketing" }),
      block("company", "C rule"),
      BUILT_IN,
    ]);
    const at = ["Project: Website", "Space: Marketing", "Whole company", "Built into Metorite"].map((w) =>
      html.indexOf(w),
    );
    expect(at.every((i) => i >= 0)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    expect(html).toContain("Cannot be changed");
    // The page title of the built-in text does not show.
    expect(html).not.toContain("Default guidance for agents");
    expect(html).toContain("Work from a brief.");
    expect(html).not.toContain("has not written a rule");
  });

  it("with no saved rule, shows the built-in rules and says nothing is written", () => {
    const html = draw([BUILT_IN]);
    expect(html).toContain("Work from a brief.");
    expect(html).toContain("has not written a rule");
  });

  it("names no hidden project", () => {
    expect(ruleFrom(block("space", "x", { hidden: true }), "Metorite")).toBe("A space that you cannot see");
    expect(ruleFrom(block("project", "x", { hidden: true }), "Metorite")).toBe(
      "A project that you cannot see",
    );
  });

  it("says when the server left rules out", () => {
    expect(draw([BUILT_IN], 2)).toContain("last 2");
  });

  it("takes only a leading title off the built-in text", () => {
    expect(withoutTitle("Body\n# Later")).toBe("Body\n# Later");
  });
});

describe("the effective read", () => {
  it("takes the rules of a 200 and throws words for each other answer", () => {
    expect(effectiveReadOf(200, { blocks: [], dropped: 0, mira: true })).toEqual({
      blocks: [], dropped: 0, mira: true,
    });
    expect(() => effectiveReadOf(404, { detail: "Project not found" })).toThrow(/cannot see it/);
    expect(() => effectiveReadOf(502, null)).toThrow(/Could not load/);
  });
});

describe("who reads the rules", () => {
  it("names the assistant only where the server says that it reads them", () => {
    expect(whoReads("Metorite", true)).toContain("Metorite in chat reads them too");
    expect(whoReads("Metorite", false)).not.toContain("in chat");
  });
});

describe("the examples", () => {
  it("are four to six plain rules, for office work and for code", () => {
    expect(RULE_EXAMPLES.length).toBeGreaterThanOrEqual(4);
    expect(RULE_EXAMPLES.length).toBeLessThanOrEqual(6);
    expect(RULE_EXAMPLES.some((e) => /code/i.test(e))).toBe(true);
    expect(RULE_EXAMPLES.filter((e) => !/code/i.test(e)).length).toBeGreaterThanOrEqual(4);
  });

  it("a click adds a line to the box, and keeps what was there", () => {
    expect(addExample("", "A.")).toBe("- A.");
    expect(addExample("- A.\n", "B.")).toBe("- A.\n- B.");
  });

  it("a click only edits the box, so nothing saves by itself", () => {
    const page = read("page.tsx");
    expect(page).toMatch(/onClick=\{\(\) => dispatch\(\{ type: "edit", scope, text: addExample\(text, example\) \}\)\}/);
    // The one call of `save` is the Save button.
    expect(page.match(/void save\(\)/g)).toHaveLength(1);
  });
});

describe("the words on the screen", () => {
  it("the box is not monospaced and the page says no hard word", () => {
    const page = read("page.tsx").replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|\s)\/\/.*$/gm, "$1");
    expect(page).not.toContain("font-mono");
    expect(page).not.toMatch(/\bMarkdown\b|>Scope<|label="Scope|agent guidance/i);
    expect(page).toContain('title="Rules for AI agents"');
  });
});
