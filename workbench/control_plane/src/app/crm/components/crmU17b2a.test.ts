// CRM-U17b-2a: Access and Record names use `useAction` and `SaveMark`
// (spec crm_platform.md section 20.21). The runner has no DOM, so each rule
// is a pure function in `lib/` that a test drives with fakes. A source check
// stays only for a wire that has no other test: the toasts that must be gone,
// and the call sites of the hooks (a hook needs React and a DOM to run).
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { EMPTY_UNDO, createUndoRunner, record, type UndoEntry } from "@/lib/undo";
import { UNDO_FAILED, createActionRunner } from "@/lib/useAction";

import { labelsBody, rowsOf } from "../lib/recordNames";
import {
  accessPut,
  accessSaveSpec,
  accessSelectDisabled,
  namesSaveSpec,
  putBack,
  storedAccess,
} from "../lib/saveUndo";
import { CRM_SCOPE, CRM_SETTINGS_SCOPE, crmUndoScope, undoFailureWords } from "../lib/undoScope";
import AccessPanel from "./AccessPanel";

const read = (name: string) => readFileSync(new URL(name, import.meta.url), "utf-8");
const ACCESS = read("./AccessPanel.tsx");
const NAMES = read("./RecordNamesCard.tsx");
const PAGE = read("../page.tsx");

function host() {
  const recorded: UndoEntry[] = [];
  return {
    recorded,
    record: (e: UndoEntry) => void recorded.push(e),
    undoEntry: async (e: UndoEntry) => e.undo(),
  };
}

describe("the two toasts are gone (a source check: absence has no other test)", () => {
  it("names the strings as gone from both files", () => {
    for (const src of [ACCESS, NAMES]) {
      expect(src).not.toContain("Access saved");
      expect(src).not.toContain("Record names saved");
      expect(src).not.toContain("useToast");
      expect(src).not.toContain("toast.show");
    }
  });
});

describe("the call sites (source checks: a hook needs React and a DOM)", () => {
  it("Access uses useAction, SaveMark and the pure rules", () => {
    expect(ACCESS).toContain("const save = useAction();");
    expect(ACCESS).toContain("<SaveMark action={save} />");
    expect(ACCESS).toContain("accessPut(api, invalidateCrmMode)");
    expect(ACCESS).toContain("accessSaveSpec(");
    expect(ACCESS).toContain("accessSelectDisabled(save.phase)");
  });
  it("Record names uses useAction, SaveMark and the pure rule", () => {
    expect(NAMES).toContain("const save = useAction();");
    expect(NAMES).toContain("<SaveMark action={save} />");
    expect(NAMES).toContain("namesSaveSpec({ put, rows, stored: against })");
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
  it("the CRM root claims the scope, once, and no card claims one", () => {
    expect(PAGE).toContain("useUndoScope(crmUndoScope(view.tab))");
    const calls: string[] = [];
    const walk = (dir: string) => {
      for (const f of readdirSync(dir)) {
        const full = join(dir, f);
        if (statSync(full).isDirectory()) walk(full);
        else if (/\.tsx?$/.test(f) && !/\.test\./.test(f) && /useUndoScope\(/.test(readFileSync(full, "utf-8")))
          calls.push(f);
      }
    };
    walk(fileURLToPath(new URL("..", import.meta.url)));
    expect(calls).toEqual(["page.tsx"]);
  });
});

describe("crmUndoScope", () => {
  it("is crm:settings on the settings tab and crm on every other tab", () => {
    expect(crmUndoScope("settings")).toBe(CRM_SETTINGS_SCOPE);
    for (const tab of ["deals", "leads", "contacts", "reports", "module"]) {
      expect(crmUndoScope(tab)).toBe(CRM_SCOPE);
    }
    expect(CRM_SETTINGS_SCOPE).not.toBe(CRM_SCOPE);
  });

  it("clears the stack on a scope change, so Ctrl+Z on a list does nothing", async () => {
    // The scope clear is `setStack(EMPTY_UNDO)` inside the React provider and
    // has no pure seam. This test drives the same step with the real runner.
    expect(readFileSync(new URL("../../../components/UndoProvider.tsx", import.meta.url), "utf-8")).toMatch(
      /if \(scopeRef\.current === next\) return;[\s\S]*?setStack\(EMPTY_UNDO\)/,
    );
    let stack = record(EMPTY_UNDO, { label: "x", undo: async () => void ran.push("undo"), redo: async () => {} });
    const ran: string[] = [];
    const runner = createUndoRunner({ read: () => stack, write: (s) => void (stack = s), busy: () => {} });
    let scope = crmUndoScope("settings");
    const enter = (tab: string) => {
      const next = crmUndoScope(tab);
      if (next !== scope) stack = EMPTY_UNDO;
      scope = next;
    };
    enter("deals");
    await runner.undo();
    expect(ran).toEqual([]);
  });
});

describe("the failed Ctrl+Z words", () => {
  it("is null with no error, clean words for a raw one, the message for a clean one", () => {
    expect(undoFailureWords(null)).toBeNull();
    expect(undoFailureWords("HTTP 500 Internal Server Error")).toBe(UNDO_FAILED);
    expect(undoFailureWords("Only an admin may change this.")).toBe("Only an admin may change this.");
  });
});

describe("Access", () => {
  const stored = storedAccess("admins", []);
  const next = { access: "everyone" as const, access_groups: [] };

  it("storedAccess reads a missing or unknown rule as admins", () => {
    expect(storedAccess(undefined, undefined)).toEqual({ access: "admins", access_groups: [] });
    expect(storedAccess("everyone", ["group:a"])).toEqual({ access: "everyone", access_groups: ["group:a"] });
  });

  it("put saves, then invalidates, on save, Undo and redo", async () => {
    const order: string[] = [];
    const put = accessPut(
      { saveAccess: async (v) => void order.push("save:" + v.access) },
      () => void order.push("invalidate"),
    );
    const h = host();
    const runner = createActionRunner(h);
    await runner.run(accessSaveSpec({ put, stored, next }));
    expect(order).toEqual(["save:everyone", "invalidate"]);
    await h.recorded[0].undo();
    expect(order.slice(2)).toEqual(["save:admins", "invalidate"]);
    await h.recorded[0].redo?.();
    expect(order.slice(4)).toEqual(["save:everyone", "invalidate"]);
    runner.dispose();
  });

  it("a failed save does not invalidate", async () => {
    const order: string[] = [];
    const put = accessPut(
      { saveAccess: async () => { throw new Error("HTTP 500"); } },
      () => void order.push("invalidate"),
    );
    const runner = createActionRunner(host());
    const r = await runner.run(accessSaveSpec({ put, stored, next }));
    expect(r).toEqual({ status: "failed", error: "The access did not save. Try again." });
    expect(order).toEqual([]);
    runner.dispose();
  });

  it("the select is disabled only while the write runs", () => {
    expect(accessSelectDisabled("running")).toBe(true);
    for (const p of ["idle", "done", "failed"]) expect(accessSelectDisabled(p)).toBe(false);
  });
});

describe("Record names", () => {
  const stored = { contacts: { label: "Clients", singular_label: "Client" } };
  const rows = rowsOf({ contacts: { label: "Existing Sites", singular_label: null } });

  it("Undo writes the STORED names, never the typed draft, and redo the draft", async () => {
    const puts: unknown[] = [];
    const h = host();
    const runner = createActionRunner(h);
    await runner.run(namesSaveSpec({ put: async (b) => void puts.push(b), rows, stored }));
    expect(puts).toEqual([labelsBody(rows)]);
    await runner.undo();
    expect(puts[1]).toEqual(labelsBody(rowsOf(stored)));
    expect(puts[1]).not.toEqual(puts[0]);
    await h.recorded[0].redo?.();
    expect(puts[2]).toEqual(labelsBody(rows));
    runner.dispose();
  });

  it("Undo to no stored names writes an empty map", async () => {
    const puts: unknown[] = [];
    const runner = createActionRunner(host());
    await runner.run(namesSaveSpec({ put: async (b) => void puts.push(b), rows, stored: null }));
    await runner.undo();
    expect(puts[1]).toEqual({});
    runner.dispose();
  });
});

describe("putBack and failures", () => {
  it("Undo calls put with the old value, twice is safe", async () => {
    const calls: string[] = [];
    const put = async (v: string) => void calls.push(v);
    const h = host();
    const runner = createActionRunner(h);
    await runner.run({ write: () => put("b"), undo: putBack(put, "a", "b", "x") });
    await runner.undo();
    await h.recorded[0].undo();
    expect(calls).toEqual(["b", "a", "a"]);
    runner.dispose();
  });

  it("a failed undo shows the undo words", async () => {
    let fail = false;
    const put = async () => { if (fail) throw new Error("HTTP 500"); };
    const runner = createActionRunner(host());
    await runner.run({ write: () => put(), undo: putBack(put, 1, 2, "x") });
    fail = true;
    await runner.undo();
    expect(runner.get().error).toBe(UNDO_FAILED);
    runner.dispose();
  });
});
