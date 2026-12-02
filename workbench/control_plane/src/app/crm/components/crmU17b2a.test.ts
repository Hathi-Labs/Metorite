// CRM-U17b-2a: Access and Record names use `useAction` and `SaveMark`
// (spec crm_platform.md section 20.21). The runner has no DOM, so the rules
// run through `createActionRunner` and the wires are read from the source.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { createActionRunner, UNDO_FAILED } from "@/lib/useAction";
import type { UndoEntry } from "@/lib/undo";

import { putBack } from "../lib/saveUndo";
import AccessPanel from "./AccessPanel";

const read = (name: string) => readFileSync(new URL(name, import.meta.url), "utf-8");
const ACCESS = read("./AccessPanel.tsx");
const NAMES = read("./RecordNamesCard.tsx");
const SETTINGS = read("./PipelineSettings.tsx");

function host() {
  const recorded: UndoEntry[] = [];
  return {
    recorded,
    record: (e: UndoEntry) => void recorded.push(e),
    undoEntry: async (e: UndoEntry) => e.undo(),
  };
}

describe("the two toasts are gone", () => {
  it("names the strings as gone from both files", () => {
    for (const src of [ACCESS, NAMES]) {
      expect(src).not.toContain("Access saved");
      expect(src).not.toContain("Record names saved");
      expect(src).not.toContain("useToast");
      expect(src).not.toContain("toast.show");
    }
  });
});

describe("each control uses useAction and SaveMark", () => {
  it("Access", () => {
    expect(ACCESS).toContain("const save = useAction();");
    expect(ACCESS).toContain("<SaveMark action={save} />");
    expect(ACCESS).toContain("api.saveAccess(value)");
    expect(ACCESS).toContain('putBack(put, before, after, "the access rule")');
  });
  it("Record names", () => {
    expect(NAMES).toContain("const save = useAction();");
    expect(NAMES).toContain("<SaveMark action={save} />");
    expect(NAMES).toContain("saveRecordNames(body)");
    expect(NAMES).toContain('putBack(put, before, after, "the record names")');
  });
  it("the panel draws the mark beside the select", () => {
    const html = renderToStaticMarkup(
      createElement(AccessPanel, {
        access: "everyone", groups: [], allGroups: [], saving: false, onChange: () => {},
        mark: createElement("i", { "data-mark": "x" }),
      }),
    );
    expect(html).toContain('data-mark="x"');
  });
});

describe("the settings surface owns the scope", () => {
  it("calls useUndoScope with crm:settings once", () => {
    expect(SETTINGS).toContain('useUndoScope("crm:settings");');
    expect(SETTINGS.match(/useUndoScope\(/g)).toHaveLength(1);
  });
});

describe("Undo writes the old value through the same write", () => {
  it("calls put with the old value, redo with the new, and twice is safe", async () => {
    const calls: string[] = [];
    const put = async (v: string) => void calls.push(v);
    const h = host();
    const runner = createActionRunner(h);
    await runner.run({ write: () => put("everyone"), undo: putBack(put, "admins", "everyone", "the access rule") });
    expect(calls).toEqual(["everyone"]);
    expect(runner.get().canUndo).toBe(true);
    await runner.undo();
    expect(calls).toEqual(["everyone", "admins"]);
    await h.recorded[0].undo();
    expect(calls).toEqual(["everyone", "admins", "admins"]);
    await h.recorded[0].redo?.();
    expect(calls.at(-1)).toBe("everyone");
    runner.dispose();
  });

  it("a failed undo shows the undo words", async () => {
    let fail = false;
    const put = async () => {
      if (fail) throw new Error("HTTP 500");
    };
    const runner = createActionRunner(host());
    await runner.run({ write: () => put(), undo: putBack(put, 1, 2, "x") });
    fail = true;
    await runner.undo();
    expect(runner.get().error).toBe(UNDO_FAILED);
    runner.dispose();
  });

  it("a failed save shows clean words and runs no undo", async () => {
    const h = host();
    const runner = createActionRunner(h);
    const r = await runner.run({
      write: async () => {
        throw new Error("HTTP 500");
      },
      undo: putBack(async () => {}, 1, 2, "x"),
      failure: "The access did not save. Try again.",
    });
    expect(r).toEqual({ status: "failed", error: "The access did not save. Try again." });
    expect(h.recorded).toHaveLength(0);
    runner.dispose();
  });
});
