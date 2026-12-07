/**
 * The state of the Files branch (G8c): the steps of each act, the read only rule, the clear that
 * needs no right, and the 409 that loads the stored files and says so.
 *
 * Mutation 1: let `addStep` run while a refusal holds. "a member with no code right cannot add" turns red.
 * Mutation 2: gate `clearStep` on the refusal. "clear works without the right" turns red.
 * Mutation 3: keep the edit on a 409. "a 409 loads the stored files" turns red.
 */
import { describe, expect, it } from "vitest";

import { STUDIO_CODE_ERRORS } from "./codeErrors";
import { FILES_CHANGED, MODULE_READ_ONLY_LINE, type LoadedFiles } from "./draftFiles";
import {
  CLASH_LINE, FILES_START, addStep, clashNotice, clearStep, deleteStep, editLocked, isDirty, loadFailedStep, loadedStep, moduleNotice, readOnlyNotice, refreshedStep, renameStep,
  revertStep, savedStep, savingStep, selectStep, shownFiles, typeStep, type FilesState,
} from "./draftFilesState";

const L = (over: Partial<LoadedFiles> = {}): LoadedFiles => ({ files: { "a.ts": "A", "b.ts": "B" }, sha: "h1", writable: true, refusal: null, ...over });
const ready = (over: Partial<LoadedFiles> = {}): FilesState => loadedStep(FILES_START, L(over));

describe("the steps of the Files branch", () => {
  it("starts loading, and a first read gives the files with no edit", () => {
    expect(FILES_START.load).toBe("loading");
    const s = ready();
    expect(s).toMatchObject({ load: "ok", edit: null });
    expect(shownFiles(s)).toEqual({ "a.ts": "A", "b.ts": "B" });
    expect(isDirty(s)).toBe(false);
  });
  it("a failed first read leaves the branch out, and a failed later read keeps the files", () => {
    expect(loadFailedStep(FILES_START, true, "")).toMatchObject({ load: "off", notice: null });
    expect(loadFailedStep(FILES_START, false, "no")).toMatchObject({ load: "failed" });
    const later = loadFailedStep(ready(), false, "no");
    expect(later.load).toBe("ok");
    expect(later.loaded).not.toBeNull();
  });
  it("add makes an edit, selects the new file and is dirty", () => {
    const s = addStep(ready(), "lib/c.ts");
    expect(shownFiles(s)).toEqual({ "a.ts": "A", "b.ts": "B", "lib/c.ts": "" });
    expect(s.selected).toBe("lib/c.ts");
    expect(isDirty(s)).toBe(true);
    expect(s.notice).toBeNull();
  });
  it("a bad path gives the sentence and changes nothing", () => {
    const s = addStep(ready(), "lib/c.js");
    expect(s.edit).toBeNull();
    expect(s.notice).toEqual({ tone: "error", text: "Each file is a .ts or a .tsx file with a name." });
  });
  it("rename moves the text, follows the selection and mounts a new editor", () => {
    const s0 = selectStep(ready(), "a.ts");
    const s = renameStep(s0, "a.ts", "z/a.ts");
    expect(shownFiles(s)).toEqual({ "z/a.ts": "A", "b.ts": "B" });
    expect(s.selected).toBe("z/a.ts");
    expect(s.rev).toBeGreaterThan(s0.rev);
  });
  it("delete drops the file and the selection of it", () => {
    const s = deleteStep(selectStep(ready(), "a.ts"), "a.ts");
    expect(shownFiles(s)).toEqual({ "b.ts": "B" });
    expect(s.selected).toBeNull();
    expect(deleteStep(selectStep(ready(), "b.ts"), "a.ts").selected).toBe("b.ts");
  });
  it("typing changes one text, and typing it back is no edit", () => {
    const s = typeStep(ready(), "a.ts", "AA");
    expect(shownFiles(s)["a.ts"]).toBe("AA");
    expect(isDirty(s)).toBe(true);
    expect(isDirty(typeStep(s, "a.ts", "A"))).toBe(false);
  });
  it("revert drops the edit and mounts a new editor", () => {
    const s0 = typeStep(ready(), "a.ts", "AA");
    const s = revertStep(s0);
    expect(s.edit).toBeNull();
    expect(s.rev).toBeGreaterThan(s0.rev);
  });
  it("takes no edit while a save is in flight", () => {
    const busy = savingStep(typeStep(ready(), "a.ts", "AA"));
    expect(editLocked(busy)).toBe(true);
    expect(typeStep(busy, "a.ts", "AAA")).toBe(busy);
    expect(addStep(busy, "c.ts")).toBe(busy);
    expect(clearStep(busy)).toBe(busy);
  });
});

describe("read only", () => {
  const ro = (over: Partial<LoadedFiles> = {}) => ready({ writable: false, refusal: "code_off", ...over });
  it("a member with no code right cannot add, rename, delete or type, and sees the sentence", () => {
    const s = ro();
    expect(editLocked(s)).toBe(true);
    expect(readOnlyNotice(s)).toBe(STUDIO_CODE_ERRORS.code_off);
    for (const next of [addStep(s, "c.ts"), renameStep(s, "a.ts", "c.ts"), deleteStep(s, "a.ts"), typeStep(s, "a.ts", "x")]) {
      expect(next.edit).toBeNull();
      expect(next.notice).toEqual({ tone: "error", text: STUDIO_CODE_ERRORS.code_off });
    }
  });
  it("code_paused says its own sentence", () => {
    expect(readOnlyNotice(ro({ refusal: "code_paused" }))).toBe(STUDIO_CODE_ERRORS.code_paused);
  });
  it("clear works without the right: it makes the empty map", () => {
    const s = clearStep(ro());
    expect(s.edit).toEqual({});
    expect(isDirty(s)).toBe(true);
    expect(s.selected).toBeNull();
  });
  it("a member with the right is not read only", () => {
    expect(readOnlyNotice(ready())).toBeNull();
    expect(editLocked(ready())).toBe(false);
  });
});

describe("the end of a save", () => {
  const dirty = () => savingStep(typeStep(selectStep(ready(), "a.ts"), "a.ts", "AA"));
  it("saved: the stored files take the edit's place, with a count", () => {
    const s = savedStep(dirty(), { kind: "saved", loaded: L({ files: { "a.ts": "AA", "b.ts": "B" }, sha: "h2" }) }, null);
    expect(s).toMatchObject({ edit: null, saving: false, selected: "a.ts" });
    expect(s.loaded!.sha).toBe("h2");
    expect(s.notice).toEqual({ tone: "info", text: "Saved 2 files." });
    expect(isDirty(s)).toBe(false);
  });
  it("saved with no files says so", () => {
    expect(savedStep(dirty(), { kind: "saved", loaded: L({ files: {}, sha: null }) }, null).notice?.text).toBe("Saved. The draft has no files.");
  });
  it("a 409 loads the stored files and says so, and drops the edit", () => {
    const newer = L({ files: { "a.ts": "other" }, sha: "h9" });
    const s = savedStep(dirty(), { kind: "stale", message: FILES_CHANGED }, newer);
    expect(s.edit).toBeNull();
    expect(shownFiles(s)).toEqual({ "a.ts": "other" });
    expect(s.loaded!.sha).toBe("h9");
    expect(s.notice).toEqual({ tone: "error", text: FILES_CHANGED });
    expect(s.saving).toBe(false);
  });
  it("a 409 whose reload fails keeps the edit and still says so", () => {
    const s = savedStep(dirty(), { kind: "stale", message: FILES_CHANGED }, null);
    expect(s.edit).not.toBeNull();
    expect(s.notice?.text).toBe(FILES_CHANGED);
  });
  it("a 403 keeps the edit and turns the branch read only", () => {
    const s = savedStep(dirty(), { kind: "refused", code: "code_paused", message: STUDIO_CODE_ERRORS.code_paused }, null);
    expect(s.edit).not.toBeNull();
    expect(editLocked(s)).toBe(true);
    expect(s.notice?.text).toBe(STUDIO_CODE_ERRORS.code_paused);
  });
  it("a refused clear leaves no empty edit behind", () => {
    const s = savedStep(savingStep(clearStep(ready({ writable: false, refusal: "code_off" }))), { kind: "refused", code: "code_off", message: STUDIO_CODE_ERRORS.code_off }, null);
    expect(s.edit).toBeNull();
    expect(shownFiles(s)).toEqual({ "a.ts": "A", "b.ts": "B" });
  });
  it("a 422 and a failure keep the edit and say the sentence", () => {
    const invalid = savedStep(dirty(), { kind: "invalid", message: "Two paths differ only in case. Rename one of them." }, null);
    expect(invalid.edit).not.toBeNull();
    expect(invalid.notice).toEqual({ tone: "error", text: "Two paths differ only in case. Rename one of them." });
    expect(savedStep(dirty(), { kind: "failed", message: "no" }, null).saving).toBe(false);
  });
});

describe("no secret in the state", () => {
  it("holds only paths, texts, a hash, a gate code and a notice", () => {
    expect(Object.keys(FILES_START).sort()).toEqual(["edit", "load", "loaded", "notice", "rev", "saving", "selected"]);
    expect(Object.keys(ready().loaded!).sort()).toEqual(["files", "refusal", "sha", "writable"]);
  });
});

describe("a module is read only (CE-3a)", () => {
  const MOD = { "modules/count/main.py": "print(1)\n" };
  const withModule = () => loadedStep(FILES_START, L({ files: { "a.ts": "A", ...MOD } }));
  it("an open module file shows one sentence, and its text, delete and rename are refused", () => {
    const s = selectStep(withModule(), "modules/count/main.py");
    expect(moduleNotice(s)).toBe(MODULE_READ_ONLY_LINE);
    expect(moduleNotice(selectStep(s, "a.ts"))).toBeNull();
    for (const next of [typeStep(s, "modules/count/main.py", "x"), deleteStep(s, "modules/count/main.py"),
      renameStep(s, "modules/count/main.py", "b.ts"), addStep(s, "modules/new/main.py")]) {
      expect(next.edit).toBeNull();
      expect(next.notice).toEqual({ tone: "error", text: MODULE_READ_ONLY_LINE });
    }
  });
  it("a 409 module_read_only keeps the edit and shows the server sentence", () => {
    const s = savingStep(typeStep(selectStep(withModule(), "a.ts"), "a.ts", "AA"));
    const next = savedStep(s, { kind: "module_read_only", message: "Keep each module." }, null);
    expect(next.edit).toEqual({ "a.ts": "AA", ...MOD });
    expect(next.saving).toBe(false);
    expect(next.notice).toEqual({ tone: "error", text: "Keep each module." });
    expect(isDirty(next)).toBe(true);
  });
  it("clear all keeps the module files", () => {
    const s = clearStep(withModule());
    expect(s.edit).toEqual(MOD);
  });
  it("a clear that the gate refuses deletes nothing on screen", () => {
    const s = savingStep(clearStep(withModule()));
    const next = savedStep(s, { kind: "refused", code: "code_off", message: STUDIO_CODE_ERRORS.code_off }, null);
    expect(next.edit).toBeNull();
    expect(shownFiles(next)).toEqual({ "a.ts": "A", ...MOD });
    expect(isDirty(next)).toBe(false);
  });
});

describe("a quiet re-read (STU-CF-R2)", () => {
  const stored = L().files;
  const first = Object.keys(stored)[0];

  it("takes the new files when the hash moved and no edit is open", () => {
    const s = ready();
    expect(refreshedStep(s, L())).toBe(s);
    const next = refreshedStep(s, L({ sha: "sha-moved", files: { "screens/New.tsx": "x" } }));
    expect(next.loaded?.files).toEqual({ "screens/New.tsx": "x" });
  });

  it("shows a new file of Mira while another file is unsaved, and keeps the edit", () => {
    const edited = typeStep(ready(), first, "mine");
    const next = refreshedStep(edited, L({ sha: "sha-moved", files: { ...stored, "screens/New.tsx": "hers" } }));
    expect(shownFiles(next)).toEqual({ ...stored, [first]: "mine", "screens/New.tsx": "hers" });
    expect(isDirty(next)).toBe(true);
    // The edit sits on her files, so the save of the member keeps them.
    expect(next.loaded?.sha).toBe("sha-moved");
  });

  it("merges nothing when both changed one file: only her new files come, and the old hash stays", () => {
    const edited = typeStep(ready(), first, "mine");
    const next = refreshedStep(edited, L({ sha: "sha-moved", files: { ...stored, [first]: "hers", "screens/New.tsx": "x" } }));
    expect(shownFiles(next)[first]).toBe("mine");
    expect(shownFiles(next)["screens/New.tsx"]).toBe("x");
    // The old hash: the save is refused and says that the files changed. Her text is never overwritten.
    expect(next.loaded?.sha).toBe(L().sha);
    expect(next.loaded?.files[first]).toBe(stored[first]);
  });

  it("takes back a joined file when the draft returns to its old content, so the save adds nothing", () => {
    const edited = typeStep(ready(), first, "mine");
    const renamed = Object.fromEntries(Object.entries(stored).map(([k, v]) => [k === first ? "moved.ts" : k, v]));
    const clashed = refreshedStep(edited, L({ sha: "sha-moved", files: renamed }));
    expect(clashNotice(clashed)).toBe(CLASH_LINE);
    expect(Object.keys(shownFiles(clashed))).toContain("moved.ts");
    expect(refreshedStep(clashed, L({ sha: "sha-moved", files: renamed }))).toBe(clashed);
    const back = refreshedStep(clashed, L());
    expect(shownFiles(back)).toEqual({ ...stored, [first]: "mine" });
    expect(clashNotice(back)).toBeNull();
  });

  it("revert in a clash shows the newer files and takes their hash", () => {
    const edited = typeStep(ready(), first, "mine");
    const clashed = refreshedStep(edited, L({ sha: "sha-moved", files: { ...stored, [first]: "hers" } }));
    const reverted = revertStep(clashed);
    expect(shownFiles(reverted)[first]).toBe("hers");
    expect(reverted.loaded?.sha).toBe("sha-moved");
    expect(clashNotice(reverted)).toBeNull();
  });

  it("keeps the text of the member in a joined file that they changed", () => {
    const edited = typeStep(ready(), first, "mine");
    const clashed = refreshedStep(edited, L({ sha: "sha-moved", files: { ...stored, [first]: "hers", "n.ts": "new" } }));
    const typed = typeStep(clashed, "n.ts", "my words");
    expect(shownFiles(refreshedStep(typed, L()))["n.ts"]).toBe("my words");
  });

  it("keeps a delete of the member, and changes nothing during a save", () => {
    const gone = deleteStep(ready(), first);
    const next = refreshedStep(gone, L({ sha: "sha-moved", files: { ...stored, "b.ts": "x" } }));
    expect(Object.keys(shownFiles(next))).not.toContain(first);
    expect(shownFiles(next)["b.ts"]).toBe("x");
    const saving = savingStep(gone);
    expect(refreshedStep(saving, L({ sha: "sha-moved" }))).toBe(saving);
  });
});
