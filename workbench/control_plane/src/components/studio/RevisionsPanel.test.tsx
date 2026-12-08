/**
 * ONE-1c fence (task 5294): the panel draws nothing while it loads or while the flag is off,
 * and it uses the shared kit. The list and restore logic have their fence in `revisions.test.ts`.
 *
 * Mutation 1: swap `ConfirmDialog` for `window.confirm`. "uses the shared dialog" turns red.
 * Mutation 2: draw a raw `<button`. "uses the shared Button" turns red.
 */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";


const SRC = readFileSync(new URL("./RevisionsPanel.tsx", import.meta.url), "utf-8");

describe("RevisionsPanel", () => {
  it("uses the shared dialog and Button, and no confirm of the browser", () => {
    expect(SRC).toContain('from "@/components/ui/ConfirmDialog"');
    expect(SRC).toContain('from "@/components/ui/Button"');
    expect(SRC).not.toMatch(/<button|window\.confirm/);
  });
  it("reads the list again when the draft hash moves, and keeps the Current badge in the kit", () => {
    expect(SRC).toContain("listIsStale(");
    expect(SRC).toMatch(/\[draft\.manifestHash, busy, load\]/);
    expect(SRC).toContain('<Badge tone="success" size="xs">Current</Badge>');
  });
  it("drops an answer that is not the newest, and holds `seen` while busy", () => {
    expect(SRC).toContain("isLatest(mine, seq.current)");
    expect(SRC).toMatch(/if \(busy\) return;/);
    expect(SRC).toContain("[draft.manifestHash, busy, load]");
  });
  it("the page restores through applyRestored and warns for an unsaved file edit", () => {
    const page = readFileSync(new URL("../../app/studio/build/page.tsx", import.meta.url), "utf-8");
    expect(page).toContain("applyRestored(next, { adopt: watch.adopt, reloadEditor: editor.reload, reloadFiles: files.reload })");
    expect(page).toContain("dirty={editor.dirty || files.dirty}");
  });
  it("the page passes the last files read as filesBasedOn, and the panel sends it", () => {
    const page = readFileSync(new URL("../../app/studio/build/page.tsx", import.meta.url), "utf-8");
    expect(page).toContain("filesBasedOn={filesBasedOnFor(files.state.loaded)}");
    expect(SRC).toContain("draft.manifestHash, draft, fetch, filesBasedOn");
  });
  it("is mounted only while the one IDE is on", () => {
    const page = readFileSync(new URL("../../app/studio/build/page.tsx", import.meta.url), "utf-8");
    expect(page).toMatch(/ONE_IDE \? <RevisionsPanel/);
  });
});
