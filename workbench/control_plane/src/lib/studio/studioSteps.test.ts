// The trail words of the AI Studio tools (owner, 2026-12-07: "more insight into what code is
// being written", "no raw tool name").
//
// R7 fence `studio-trail-words`: each Studio tool reads as a member sentence with detail, no step
// says "Used studio …", a cut result never throws, and no id reaches a label.

import { renderToStaticMarkup } from "react-dom/server";
import { createElement } from "react";
import { describe, expect, it } from "vitest";

import { StudioStepDetail, CODE_CAP } from "@/components/studio/StudioStepDetail";
import { describeToolStep } from "@/lib/toolSteps";
import { appSummary, countsOf, fileChanges, lineCount } from "@/lib/studio/studioSteps";

const PKG = "3f2c1c9e-0a77-4a52-9d0e-6c1a6a7d9f10";

const done = (name: string, args: Record<string, unknown>, result?: unknown) =>
  describeToolStep({
    name, args, status: "done",
    result: result === undefined ? undefined : typeof result === "string" ? result : JSON.stringify(result),
  });

describe("studio_file_save", () => {
  const write = { package_id: PKG, based_on: "abc", changes: [
    { path: "screens/calculator/index.tsx", op: "write", text: "a\nb\nc\n" },
  ] };
  const ok = { ok: true, changed: [{ path: "screens/calculator/index.tsx", op: "write", lines_before: null, lines_after: 3 }] };

  it("names the file and the counts, with the path as a chip", () => {
    const s = done("studio_file_save", write, ok);
    expect(s.label).toBe("Wrote index.tsx · +3 −0");
    expect(s.target).toBe("screens/calculator/index.tsx");
    expect(s.files?.[0].code).toEqual(["a", "b", "c"]);
    expect(s.label).not.toContain(PKG);
  });
  it("reads a patch from its arguments", () => {
    const s = done("studio_file_save", { package_id: PKG, based_on: "x", changes: [
      { path: "screens/a.tsx", op: "patch", find: "one\ntwo", replace: "three" },
    ] }, { ok: true, changed: [] });
    expect(s.label).toBe("Edited a.tsx · +1 −2");
    expect(s.files?.[0].find).toEqual(["one", "two"]);
  });
  it("reads changes sent as a JSON text", () => {
    const s = done("studio_file_save", { changes: JSON.stringify(write.changes) }, ok);
    expect(s.files).toHaveLength(1);
  });
  it("sums several files", () => {
    const files = fileChanges({ changes: [
      { path: "a.tsx", op: "write", text: "1\n2" }, { path: "b.tsx", op: "delete" },
    ] }, JSON.stringify({ changed: [
      { path: "a.tsx", lines_before: null, lines_after: 2 }, { path: "b.tsx", lines_before: 9, lines_after: null },
    ] }));
    expect(countsOf(files)).toBe("+2 −9");
    const s = done("studio_file_save", { changes: [
      { path: "a.tsx", op: "write", text: "1\n2" }, { path: "b.tsx", op: "delete" } ] }, ok);
    expect(s.label).toMatch(/^Changed 2 files/);
  });
  it("says nothing was written when the member stopped the card", () => {
    const s = done("studio_file_save", write, { ok: false, decision: "stopped" });
    expect(s.label).toBe("Did not save the file changes");
    expect(s.status).toBe("done");
  });
  it("marks a refused save failed, also from a result that the stream cut", () => {
    const s = done("studio_file_save", write, '{"ok": false, "errors": [{"path": "$", "mess');
    expect(s.status).toBe("failed");
    expect(s.label).toBe("Could not save the file changes");
  });
  it("shows the write in the running tense", () => {
    const s = describeToolStep({ name: "studio_file_save", args: write, status: "running" });
    expect(s.label.startsWith("Writing index.tsx")).toBe(true);
  });
  it("counts lines the way a person does", () => {
    expect(lineCount("")).toBe(0);
    expect(lineCount("a\n")).toBe(1);
    expect(lineCount("a\nb")).toBe(2);
  });
});

describe("studio_check_screen", () => {
  it("draws ok as compiled, no errors", () => {
    const s = done("studio_check_screen", { package_id: PKG }, { ok: true, check: "ok", screens: ["screens/a.tsx"] });
    expect(s.label).toBe("Checked the screens: no errors");
    expect(s.check).toEqual({ lines: ["compiled, no errors"], state: "ok" });
  });
  it("draws the problem lines, without the frame marks", () => {
    const lines = "<<<STUDIO CHECK 0123456789abcdef>>>\nscreens/a.tsx:12 Unexpected token\nscreens/a.tsx:30 x is not defined\n<<<END STUDIO CHECK 0123456789abcdef>>>";
    const s = done("studio_check_screen", { package_id: PKG }, { ok: false, check: "errors", lines });
    expect(s.check?.lines).toEqual(["screens/a.tsx:12 Unexpected token", "screens/a.tsx:30 x is not defined"]);
    expect(s.label).toBe("Checked the screens: 2 problems");
  });
  it("reads the lines of a result that the stream cut", () => {
    const cut = '{"ok": false, "check": "errors", "lines": "screens/a.tsx:1 Bad\\nscreens/a.tsx:2 Wor';
    const s = done("studio_check_screen", {}, cut);
    expect(s.check?.state).toBe("errors");
    expect(s.check?.lines[0]).toBe("screens/a.tsx:1 Bad");
  });
  it("says that an unchecked screen is unchecked", () => {
    const s = done("studio_check_screen", {}, { ok: false, check: "unchecked", note: "Open the app in Studio to check the screen." });
    expect(s.label).toBe("Could not check the screens yet");
  });
});

describe("the app and the reads", () => {
  const manifest = { id: "estimate", name: "Estimate", objects: [{ name: "estimate", fields: new Array(10).fill({}) }], pages: [{}, {}] };
  it("summarises the app in plain words", () => {
    expect(appSummary(manifest)).toBe("Estimate (10 fields), 2 pages");
    expect(appSummary(JSON.stringify(manifest))).toBe("Estimate (10 fields), 2 pages");
    expect(appSummary({ name: "x", objects: [{ name: "a", fields: [1] }], pages: [1] })).toBe("A (1 field), 1 page");
  });
  it.each(["studio_save", "studio_patch", "studio_draft"])("%s says what the app holds", (name) => {
    const s = done(name, { manifest }, { ok: true });
    expect(s.label).toBe("Updated the app: Estimate (10 fields), 2 pages");
  });
  it("reads the app of a draft from its result", () => {
    expect(done("studio_draft", { brief: "x" }, { ok: true, manifest }).label).toContain("Estimate (10 fields)");
  });
  it("words the other steps", () => {
    expect(done("studio_files", { package_id: PKG }, { count: 3 }).label).toBe("Read 3 files");
    expect(done("studio_files", { package_id: PKG, path: "screens/a.tsx" }).label).toBe("Read a.tsx");
    expect(done("studio_interview", {}).label).toBe("Planned the questions");
    expect(done("studio_plan", {}).label).toBe("Showed the plan");
    expect(done("studio_describe", {}).label).toBe("Looked up the Studio parts");
    expect(done("studio_logo", {}).label).toBe("Made the app logo");
    expect(done("studio_list_actions", {}).label).toBe("Looked up the Studio parts");
  });
});

describe("no Studio step shows a raw tool name", () => {
  const names = [
    "studio_draft", "studio_validate", "studio_patch", "studio_outline", "studio_interview", "studio_plan",
    "studio_list_actions", "studio_describe", "studio_skill_list", "studio_skill_save", "studio_skill_state",
    "studio_skill_repair", "studio_skill_undo", "studio_skill_share", "studio_save", "studio_publish",
    "studio_delete_package", "studio_template_list", "studio_create_from_template", "studio_package_get",
    "studio_record_list", "studio_record_create", "studio_record_update", "studio_record_delete",
    "studio_app_read", "studio_request_approval", "studio_list_approvals", "studio_approve", "studio_reject",
    "studio_install_package", "studio_connection_ask", "studio_workflow_read", "studio_workflow_publish",
    "studio_workflow_live", "studio_workflow_run", "studio_workflow_runs", "studio_workflow_check",
    "studio_workflow_catalog", "studio_workflow_save", "studio_workflow_build", "studio_workflow_module",
    "studio_view_manage", "studio_files", "studio_file_save", "studio_check_screen", "studio_check_look",
    "studio_logo",
  ];
  it.each(names)("%s", (name) => {
    for (const status of ["running", "done"] as const) {
      const s = describeToolStep({ name, args: { package_id: PKG }, status });
      expect(s.label).not.toMatch(/^(Used|Using)\b/);
      expect(s.label).not.toMatch(/studio_/i);
      expect(s.label).not.toContain(PKG);
    }
  });
});

describe("StudioStepDetail", () => {
  it("draws a code block with line numbers, cut at the cap, and a Show all button", () => {
    const text = Array.from({ length: CODE_CAP + 20 }, (_, i) => `line ${i}`).join("\n");
    const step = describeToolStep({ name: "studio_file_save", status: "done", args: { changes: [{ path: "screens/a.tsx", op: "write", text }] } });
    const html = renderToStaticMarkup(createElement(StudioStepDetail, { step }));
    expect(html).toContain('data-studio-file="screens/a.tsx"');
    expect(html).toContain("line 0");
    expect(html).not.toContain(`line ${CODE_CAP + 5}<`);
    expect(html).toContain(`Show all ${CODE_CAP + 20} lines`);
  });
  it("draws the terminal of a check with $ check", () => {
    const step = describeToolStep({ name: "studio_check_screen", status: "done", result: JSON.stringify({ ok: true, check: "ok" }) });
    const html = renderToStaticMarkup(createElement(StudioStepDetail, { step }));
    expect(html).toContain("check");
    expect(html).toContain("compiled, no errors");
  });
});
