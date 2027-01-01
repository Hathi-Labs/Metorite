// The trail words of the AI Studio tools (owner, 2026-12-07: "more insight into what code is
// being written", "no raw tool name").
//
// R7 fence `studio-trail-words`: each Studio tool reads as a member sentence with detail, no step
// says "Used studio …", a cut result never throws, and no id reaches a label.

import { renderToStaticMarkup } from "react-dom/server";
import { createElement } from "react";
import { describe, expect, it } from "vitest";

import { StudioStepDetail, CODE_CAP } from "@/components/studio/StudioStepDetail";
import { describeToolStep, eventFailed } from "@/lib/toolSteps";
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
    expect(s.label).toBe("Could not save index.tsx");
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
  it("a save says what the app holds", () => {
    const s = done("studio_save", { manifest }, { ok: true });
    expect(s.label).toBe("Updated the app: Estimate (10 fields), 2 pages");
    expect(s.kind).toBe("edit");
  });
  it("a draft and a patch run read-only, so they are no change", () => {
    const d = done("studio_draft", { brief: "x" }, { ok: true, manifest });
    expect(d.label).toBe("Drafted the app: Estimate (10 fields), 2 pages");
    expect(d.kind).toBe("think");
    const p = done("studio_patch", { manifest }, { ok: true });
    expect(p.label).toBe("Checked the changes");
    expect(p.kind).toBe("think");
    expect(done("studio_patch", {}, { ok: false, error: "bad" }).status).toBe("failed");
  });
  it("a view list reads, and another op changes", () => {
    expect(done("studio_view_manage", { op: "list" }, { ok: true }).kind).toBe("read");
    expect(done("studio_view_manage", { op: "list" }, { ok: true }).label).toBe("Read the views of the app");
    expect(done("studio_view_manage", { op: "delete" }, { ok: true }).kind).toBe("edit");
  });
  it("words the other steps", () => {
    expect(done("studio_files", { package_id: PKG }, { count: 3 }).label).toBe("Read 3 files");
    expect(done("studio_files", { package_id: PKG, path: "screens/a.tsx" }).label).toBe("Read a.tsx");
    expect(done("studio_interview", {}).label).toBe("Planned the questions");
    expect(done("studio_plan", {}).label).toBe("Showed the plan");
    expect(done("studio_describe", {}).label).toBe("Looked up the Studio parts");
    expect(done("studio_logo", {}).label).toBe("Made the app logo");
    expect(done("studio_image", {}).label).toBe("Made a graphic of the app");
    expect(done("studio_list_actions", {}).label).toBe("Looked up the Studio parts");
  });
});

describe("a render of a record (BRAIN-3)", () => {
  const REQ = "4b8e2f19-0c6d-4a57-9b3e-71d5c8a6f240";
  const made = {
    ok: true, errors: [], diff: [], saved: true, status: 200, request_id: REQ, package_id: PKG, object: "claim",
    record_id: REQ, file_id: REQ, size_bytes: 9, file_name: "x", note: "n",
  };
  const label = (result: unknown, status: "running" | "done" = "done") => describeToolStep({
    name: "studio_record_update", args: { request_id: REQ }, status,
    result: typeof result === "string" ? result : JSON.stringify(result),
  }).label;

  // Mutation: drop the `studio_record_update` case of `describeOne` -> red.
  it("a resend that made a PDF says so, also when the stream cut the result", () => {
    expect(label(made)).toBe("Made a PDF");
    expect(label(JSON.stringify(made).slice(0, -20))).toBe("Made a PDF");
  });
  it("each other update keeps its words", () => {
    expect(label({ ok: true, errors: [], diff: [], saved: true, status: 200, record: "x" })).toBe("Updated a record");
    expect(label("", "running")).toBe("Updating a record");
    expect(label({ ...made, ok: false, saved: false })).not.toBe("Made a PDF");
  });
});

describe("a write that asked with a card (BRAIN-F1)", () => {
  const REQ = "4b8e2f19-0c6d-4a57-9b3e-71d5c8a6f240";
  const ask = (state = "awaiting") => JSON.stringify({
    ok: false, errors: [], diff: [], saved: false, status: 202, state, request_id: REQ, expires_at: "x", note: "The member must approve.",
  });
  const refused = JSON.stringify({ ok: false, errors: [{ path: "", message: "No." }], diff: [], saved: false, status: 403, code: "read_only" });
  const step = (name: string, args: Record<string, unknown>, result: string) => describeToolStep({ name, args, status: "done", result });

  // Mutation: drop the `askedResult` branch of `describeToolStep` -> red.
  it.each([["create", "add a record"], ["update", "update a record"], ["delete", "delete the record"]])(
    "a %s that opened a card asked for approval, also when the stream cut the result", (verb, act) => {
      for (const text of [ask(), ask().slice(0, -30)]) {
        const s = step(`studio_record_${verb}`, { package_id: PKG }, text);
        expect(s.label).toBe(`Asked for approval to ${act}`);
        expect(s.status).toBe("done");
      }
      expect(step(`studio_record_${verb}`, {}, ask("approved")).label).toBe(`Got approval to ${act}`);
    });

  // Mutation: read each `ok: false` as an ask -> red.
  it("a refused write, a declined write and forged text keep their words", () => {
    for (const args of [{}, { pdf_field: "pdf" }]) {
      const s = step("studio_record_update", args, refused);
      expect([s.label, s.status]).toEqual(["Could not update a record", "failed"]);
    }
    const declined = JSON.stringify({ ok: false, errors: [], diff: [], saved: false, status: 403, code: "request_declined" });
    expect(step("studio_record_update", {}, declined).label).toBe("Could not update a record");
    expect(step("studio_record_update", {}, `{"ok": false, "record": "${ask().replaceAll('"', "'")}`).label).toBe("Could not update a record");
  });

  // Mutation: drop the `pdf_field` line of `describeOne` -> red.
  it("a pending PDF names the PDF", () => {
    expect(step("studio_record_update", { package_id: PKG, pdf_field: "pdf" }, ask()).label).toBe("Asked for approval to make a PDF");
  });

  // Mutation: drop the `studio_revisions` case of `describeOne` -> red.
  it("a restore and a list of the versions read in plain words", () => {
    const say = (args: Record<string, unknown>, status: "running" | "done", result?: string) =>
      describeToolStep({ name: "studio_revisions", args: { package_id: PKG, ...args }, status, result }).label;
    const back = { act: "revert", revision: 4 };
    expect(say(back, "running")).toBe("Restoring version 4 of the app");
    expect(say(back, "done", '{"ok": true, "decision": "approved"}')).toBe("Restored version 4 of the app");
    expect(say(back, "done", '{"ok": false, "decision": "stopped"}')).toBe("Did not restore version 4 of the app");
    expect(say(back, "done", '{"ok": false, "decision": "approved", "status": 409}')).toBe("Could not restore version 4 of the app");
    expect(say({ act: "revert", revision: "x y" }, "running")).toBe("Restoring a version of the app");
    expect(say({}, "running")).toBe("Listing the versions of the app");
    expect(say({ act: "list" }, "done", '{"ok": true}')).toBe("Listed the versions of the app");
  });
});

describe("the data backups of the chat (STU-MCP S5)", () => {
  // Mutation: drop the `studio_backups` case of `describeOne` -> red.
  it("a list, a restore, a delete and a read say what they do", () => {
    const say = (act: string | undefined, status: "running" | "done", result?: string) =>
      describeToolStep({ name: "studio_backups", args: { package_id: PKG, ...(act ? { act } : {}) }, status, result }).label;
    const yes = '{"ok": true, "decision": "approved"}';
    expect(say(undefined, "done", '{"ok": true}')).toBe("Listed the backups of the app");
    expect(say("restore", "running")).toBe("Restoring a backup of the app");
    expect(say("restore", "done", yes)).toBe("Restored a backup of the app");
    expect(say("restore", "done", '{"ok": true, "decision": "approved", "state": "running"}'))
      .toBe("Restoring a backup of the app");
    expect(say("restore", "done", '{"ok": false, "decision": "stopped"}')).toBe("Did not restore a backup of the app");
    expect(say("delete", "done", yes)).toBe("Deleted a backup of the app");
    // S5b (task 6981). Mutation: drop the `make` branch -> red.
    expect(say("make", "running")).toBe("Making a backup of the app");
    expect(say("make", "done", '{"ok": true, "state": "ready"}')).toBe("Made a backup of the app");
    expect(say("make", "done", '{"ok": true, "state": "running"}')).toBe("Making a backup of the app");
    expect(say("make", "done", '{"ok": false, "state": "failed"}')).toBe("Could not make a backup of the app");
    expect(say("make", "done", '{"ok": false, "decision": "stopped"}')).toBe("Did not make a backup of the app");
    expect(say("prepared", "done", '{"ok": true}')).toBe("Read the version that waits");
  });
});

describe("the run-as answer of the chat (BRAIN-4c)", () => {
  // Mutation: drop the `studio_install_package` case of `describeOne` -> red.
  it("a consent and a no read in plain words, and an install keeps its words", () => {
    const say = (act: string | undefined, status: "running" | "done", result?: string) =>
      describeToolStep({ name: "studio_install_package", args: { package_id: PKG, scope: "org", ...(act ? { act } : {}) }, status, result }).label;
    const yes = '{"ok": true, "decision": "approved"}';
    const no = '{"ok": false, "decision": "stopped"}';
    const refused = '{"ok": false, "decision": "approved", "status": 422}';
    expect(say("consent", "running")).toBe("Asking for your consent");
    expect(say("consent", "done", yes)).toBe("Saved your consent for the app");
    expect(say("consent", "done", no)).toBe("Did not save your consent for the app");
    expect(say("consent", "done", refused)).toBe("Could not save your consent for the app");
    expect(say("withdraw", "running")).toBe("Asking you to confirm your no");
    expect(say("withdraw", "done", yes)).toBe("Saved your answer · the app does not run as you");
    expect(say("withdraw", "done", no)).toBe("Did not save your answer");
    expect(say(undefined, "done", yes)).toBe("Added the app to your workspace");
  });
});

describe("who can use an app (SHARE-3a-3b)", () => {
  // Mutation: drop the `studio_app_people` case of `describeOne` -> red.
  it("a list, a share and an unshare read in plain words", () => {
    const say = (act: string | undefined, status: "running" | "done", result?: string) =>
      describeToolStep({ name: "studio_app_people", args: { package_id: PKG, people: ["Ana"], ...(act ? { act } : {}) }, status, result }).label;
    const yes = '{"ok": true, "decision": "approved"}';
    const no = '{"ok": false, "decision": "stopped"}';
    const refused = '{"ok": false, "decision": "approved", "status": 409}';
    expect(say("share", "running")).toBe("Sharing the app with people");
    expect(say("share", "done", yes)).toBe("Shared the app with people");
    expect(say("share", "done", no)).toBe("Did not share the app with people");
    expect(say("share", "done", refused)).toBe("Could not share the app with people");
    expect(say("unshare", "running")).toBe("Taking back a share of the app");
    expect(say("unshare", "done", yes)).toBe("Took back a share of the app");
    expect(say("unshare", "done", no)).toBe("Did not take back a share of the app");
    expect(say("unshare", "done", refused)).toBe("Could not take back a share of the app");
    expect(say(undefined, "running")).toBe("Listing who can use the app");
    expect(say("list", "done", '{"ok": true}')).toBe("Listed who can use the app");
    // SHARE-1c-3b: the roles.
    expect(say("give_role", "running")).toBe("Giving a role in the app");
    expect(say("give_role", "done", yes)).toBe("Gave a role in the app");
    expect(say("give_role", "done", no)).toBe("Did not give a role in the app");
    expect(say("give_role", "done", refused)).toBe("Could not give a role in the app");
    expect(say("take_role", "running")).toBe("Taking away a role in the app");
    expect(say("take_role", "done", yes)).toBe("Took away a role in the app");
    expect(say("take_role", "done", no)).toBe("Did not take away a role in the app");
    expect(say("roles", "running")).toBe("Reading the roles in the app");
    expect(say("roles", "done", '{"ok": true}')).toBe("Read the roles in the app");
  });
});

describe("who can write code (J7-CHAT)", () => {
  // Mutation: drop the `studio_code_writers` case of `describeOne` -> red.
  it("a read, a change, a pause and a resume read in plain words", () => {
    const say = (act: string | undefined, status: "running" | "done", result?: string) =>
      describeToolStep({ name: "studio_code_writers", args: act ? { act } : {}, status, result }).label;
    const yes = '{"ok": true, "decision": "approved"}';
    const no = '{"ok": false, "decision": "stopped"}';
    const refused = '{"ok": false, "decision": "approved", "status": 412}';
    expect(say(undefined, "done", '{"ok": true}')).toBe("Read who can write code");
    expect(say("add", "running")).toBe("Changing who can write code");
    expect(say("remove", "done", yes)).toBe("Changed who can write code");
    expect(say("add", "done", no)).toBe("Did not change who can write code");
    expect(say("restrict", "done", refused)).toBe("Could not change who can write code");
    expect(say("pause", "done", yes)).toBe("Paused code");
    expect(say("pause", "done", no)).toBe("Did not pause code");
    expect(say("resume", "done", yes)).toBe("Turned code on again");
    expect(say("resume", "done", refused)).toBe("Could not turn code on again");
  });
});

describe("no Studio step shows a raw tool name", () => {
  const names = [
    "studio_draft", "studio_validate", "studio_patch", "studio_outline", "studio_interview", "studio_plan",
    "studio_list_actions", "studio_describe", "studio_skill_list", "studio_skill_save", "studio_skill_state",
    "studio_skill_repair", "studio_skill_undo", "studio_skill_share", "studio_save", "studio_publish",
    "studio_delete_package", "studio_template_list", "studio_create_from_template", "studio_package_get",
    "studio_record_list", "studio_record_create", "studio_record_update", "studio_record_delete", "studio_revisions", "studio_backups",
    "studio_app_read", "studio_request_approval", "studio_list_approvals", "studio_approve", "studio_reject",
    "studio_install_package", "studio_connection_ask", "studio_workflow_read", "studio_workflow_publish",
    "studio_workflow_live", "studio_workflow_run", "studio_workflow_runs", "studio_workflow_check",
    "studio_workflow_catalog", "studio_workflow_save", "studio_workflow_build", "studio_workflow_module",
    "studio_workflow_post_level", "studio_view_manage", "studio_files", "studio_file_save", "studio_check_screen", "studio_check_look",
    "studio_logo", "studio_image", "studio_image_delete", "studio_app_people", "studio_code_writers",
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

// The rule: the trail never shows a refused or stopped write as done.
describe("a refused or stopped write never reads as done", () => {
  const WRITES: Array<[string, RegExp]> = [
    ["studio_publish", /^Could not publish the app$/],
    ["studio_delete_package", /^Could not delete the app$/],
    ["studio_record_delete", /^Could not delete the record$/],
    ["studio_workflow_publish", /^Could not publish the workflow$/],
    ["studio_workflow_run", /^Could not run a workflow$/],
    ["studio_workflow_save", /^Could not save a workflow$/],
    ["studio_workflow_build", /^Could not build a workflow$/],
    ["studio_workflow_module", /^Could not save a code module$/],
    ["studio_workflow_live", /^Could not change if a workflow runs$/],
    ["studio_workflow_post_level", /^Could not change the level of a post step$/],
    ["studio_skill_save", /^Could not save a skill$/],
    ["studio_record_create", /^Could not add a record$/],
    ["studio_install_package", /^Could not add the app to your workspace$/],
    ["studio_view_manage", /^Could not change a view of the app$/],
  ];
  it.each(WRITES)("%s: a refusal by text reads failed", (name, words) => {
    const s = done(name, { op: "delete" }, "Refused: you may not do this.");
    expect(s.status).toBe("failed");
    expect(s.label).toMatch(words);
    expect(s.plain).toBeUndefined();
  });
  it.each(WRITES)("%s: ok false reads failed", (name, words) => {
    const s = done(name, { op: "delete" }, { ok: false, error: "no" });
    expect(s.status).toBe("failed");
    expect(s.label).toMatch(words);
  });
  it.each(WRITES.filter(([n]) => n !== "studio_view_manage" || true))("%s: a stopped card says Did not", (name) => {
    for (const decision of ["stopped", "no_card"]) {
      const s = done(name, { op: "delete" }, { ok: false, decision });
      expect(s.label).toMatch(/^Did not /);
      expect(s.kind).toBe("other");
    }
  });
  it("words the publish and the delete as the owner asked", () => {
    expect(done("studio_publish", {}, { ok: false, decision: "stopped" }).label).toBe("Did not publish the app");
    expect(done("studio_delete_package", {}, { decision: "stopped" }).label).toBe("Did not delete the app");
  });
  it("an approved act keeps its done words", () => {
    expect(done("studio_publish", {}, { ok: true, decision: "approved" }).label).toBe("Updated the live version of the app");
  });
  it("a Studio step with no detail draws the arguments and result of main", () => {
    expect(done("studio_publish", {}, { ok: true }).plain).toBeUndefined();
    expect(done("studio_files", { package_id: PKG, path: "a.tsx" }).plain).toBeUndefined();
    expect(done("studio_file_save", { changes: [{ path: "a.tsx", op: "write", text: "x" }] }, { ok: true }).plain).toBe(true);
    expect(done("studio_check_screen", {}, { check: "ok" }).plain).toBe(true);
  });
  it("a failed save says Could not save <file>, and draws no code", () => {
    const args = { changes: [{ path: "screens/a.tsx", op: "write", text: "x\ny" }] };
    for (const result of ["Refused: stale base.", { ok: false, errors: [{ message: "stale" }] }]) {
      const s = done("studio_file_save", args, result);
      expect(s.label).toBe("Could not save a.tsx");
      expect(s.status).toBe("failed");
      expect(s.files).toBeUndefined();
      expect(s.plain).toBeUndefined();
    }
    const wire = describeToolStep({ name: "studio_file_save", args, status: "error", result: "boom" });
    expect(wire.label).toBe("Could not save a.tsx");
    expect(wire.files).toBeUndefined();
  });
  it("a refused check shows the reason, not Open the app in Studio", () => {
    const s = done("studio_check_screen", { package_id: "bad" }, { ok: false, error: "Forbidden: no access to this app" });
    expect(s.label).toBe("Could not check the screens");
    expect(s.status).toBe("failed");
    expect(s.check?.lines).toEqual(["Forbidden: no access to this app"]);
    const t = done("studio_check_screen", {}, "Refused: bad package id.");
    expect(t.check?.lines[0]).toBe("Refused: bad package id.");
    expect(JSON.stringify(t.check)).not.toContain("Open the app in Studio");
  });
  it("a failed Studio row makes the header fail too", () => {
    const refused = { name: "studio_publish", status: "done" as const, result: "Refused: no." };
    expect(eventFailed(refused)).toBe(true);
    expect(eventFailed({ name: "studio_publish", status: "done", result: JSON.stringify({ ok: true }) })).toBe(false);
  });
  it("a patch has no line-number gutter, and a write has one", () => {
    const patch = describeToolStep({ name: "studio_file_save", status: "done", args: { changes: [{ path: "a.tsx", op: "patch", find: "a", replace: "b" }] } });
    expect(renderToStaticMarkup(createElement(StudioStepDetail, { step: patch }))).not.toContain("w-7");
    const write = describeToolStep({ name: "studio_file_save", status: "done", args: { changes: [{ path: "a.tsx", op: "write", text: "a" }] } });
    expect(renderToStaticMarkup(createElement(StudioStepDetail, { step: write }))).toContain("w-7");
  });
  it("a draft, two patches and one save make 1 change", () => {
    const events = [
      { name: "studio_draft", args: { brief: "x" }, result: JSON.stringify({ ok: true }) },
      { name: "studio_patch", args: {}, result: JSON.stringify({ ok: true }) },
      { name: "studio_patch", args: {}, result: JSON.stringify({ ok: true }) },
      { name: "studio_save", args: {}, result: JSON.stringify({ ok: true }) },
    ].map((e) => describeToolStep({ ...e, status: "done" }));
    expect(events.filter((s) => s.kind === "edit")).toHaveLength(1);
  });
});

// Review 2: a check that found problems is done. A Stop is never a failure.
describe("the check tools read ok false as problems found", () => {
  const problems = { ok: false, errors: [{ path: "a", message: "x" }, { path: "b", message: "y" }], diff: [] };
  it.each([
    ["studio_validate", "Checked the app: 2 problems"],
    ["studio_patch", "Checked the changes: 2 problems"],
  ])("%s says the count and is done", (name, label) => {
    const s = done(name, {}, problems);
    expect(s.label).toBe(label);
    expect(s.status).toBe("done");
    expect(eventFailed({ name, status: "done", result: JSON.stringify(problems) })).toBe(false);
  });
  it("studio_check_look counts the failed checks", () => {
    const r = { ok: false, look: "failed", failed: ["a", "b", "c"], errors: [] };
    const s = done("studio_check_look", {}, r);
    expect(s.label).toBe("Checked how the app looks: 3 problems");
    expect(s.status).toBe("done");
    expect(eventFailed({ name: "studio_check_look", status: "done", result: JSON.stringify(r) })).toBe(false);
  });
  it("says one problem in the singular, and a clean check plainly", () => {
    expect(done("studio_validate", {}, { ok: false, errors: [{}], diff: [] }).label).toBe("Checked the app: 1 problem");
    expect(done("studio_validate", {}, { ok: true, errors: [], diff: [] }).label).toBe("Checked the app");
  });
  it("a check that did not run yet is not failed", () => {
    const s = done("studio_check_look", {}, { ok: false, look: "unchecked", errors: [] });
    expect(s.status).toBe("done");
  });
  it.each(["studio_validate", "studio_patch", "studio_check_look"])("%s: a real refusal is failed", (name) => {
    expect(done(name, {}, "Refused: no access.").status).toBe("failed");
    expect(done(name, {}, { ok: false, error: "forbidden" }).status).toBe("failed");
    expect(describeToolStep({ name, args: {}, status: "error", result: "boom" }).status).toBe("failed");
    expect(eventFailed({ name, status: "error" })).toBe(true);
  });
});

describe("a Stop reads Did not, for every tool, and is never failed", () => {
  const stopped = { ok: false, decision: "stopped" };
  it("a stopped save of the app", () => {
    const s = done("studio_save", { manifest: {} }, stopped);
    expect(s.label).toBe("Did not update the app");
    expect(s.status).toBe("done");
    expect(s.kind).toBe("other");
  });
  it.each(["studio_approve", "studio_reject", "studio_request_approval", "studio_logo", "studio_image", "studio_image_delete", "studio_draft", "studio_publish"])(
    "%s: a stopped card is Did not, and done", (name) => {
      const s = done(name, {}, stopped);
      expect(s.label).toMatch(/^Did not (?!make this change)/);
      expect(s.status).toBe("done");
      expect(eventFailed({ name, status: "done", result: JSON.stringify(stopped) })).toBe(false);
    },
  );
});

describe("a refused look check is failed, not a count of problems", () => {
  it("reads a refusal that holds errors as failed", () => {
    const refusal = { ok: false, errors: [{ path: "$", message: "No access to this app" }], diff: [] };
    const s = done("studio_check_look", { package_id: "bad" }, refusal);
    expect(s.label).toBe("Could not check how the app looks");
    expect(s.status).toBe("failed");
    expect(eventFailed({ name: "studio_check_look", status: "done", result: JSON.stringify(refusal) })).toBe(true);
  });
});
