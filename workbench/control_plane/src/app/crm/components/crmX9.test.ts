// CRM-X9 (task 4601): the keyboard in a CRM list. `j` and `k` move a row
// cursor, Enter opens the record, and `?` shows the shortcuts. Typing in a
// field moves nothing. The `?` sheet is the one shared sheet that Projects
// draws too (crm_platform.md section 21.4 rule 6).
//
// The runner has no DOM. The key rules are pure (`lib/recordNav.ts`), and the
// list is rendered to a string.
import { existsSync, readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  CRM_SHORTCUTS,
  LIST_OVERLAY,
  LIST_ROW_ATTR,
  keepCursor,
  listKey,
  listListens,
  listShortcuts,
  moveCursor,
  type ListKeyEvent,
} from "../lib/recordNav";
import RecordList, { RecordCards } from "./RecordList";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf-8");
const exists = (path: string) => existsSync(new URL(path, import.meta.url));

/** A fake focused element: a tag, attributes, and `closest` for a role list. */
function el(tagName: string, attrs: Record<string, string> = {}, parent: unknown = null) {
  const node = {
    tagName,
    isContentEditable: attrs.contenteditable === "true",
    getAttribute: (name: string) => attrs[name] ?? null,
    closest: (selector: string): unknown => {
      const roles = [...selector.matchAll(/role="([\w-]+)"/g)].map((m) => m[1]);
      if (roles.includes(attrs.role ?? "") || (selector.includes("aria-expanded") && attrs["aria-expanded"] === "true")) {
        return node;
      }
      const up = parent as { closest?: (s: string) => unknown } | null;
      return up?.closest ? up.closest(selector) : null;
    },
  };
  return node;
}

const BODY = el("BODY");

function key(over: Partial<ListKeyEvent>, overlayOpen = false) {
  return listKey(
    {
      key: "j",
      metaKey: false,
      ctrlKey: false,
      altKey: false,
      shiftKey: false,
      isComposing: false,
      target: BODY,
      ...over,
    },
    overlayOpen,
  );
}

describe("listKey reads the four keys of a list", () => {
  it("reads j, k, Enter and ?", () => {
    expect(key({ key: "j" })).toBe("next");
    expect(key({ key: "k" })).toBe("prev");
    expect(key({ key: "Enter" })).toBe("open");
    // `?` is Shift with `/` on most layouts, so Shift may be down for it.
    expect(key({ key: "?", shiftKey: true })).toBe("help");
  });

  it("ignores every other key, and J and K with Shift", () => {
    for (const other of ["J", "K", "l", "ArrowDown", " ", "/", "Escape"]) {
      expect(key({ key: other }), other).toBeNull();
    }
    expect(key({ key: "j", shiftKey: true })).toBeNull();
  });

  it("does nothing with Ctrl, Meta or Alt down, so Cmd-K stays the shell's", () => {
    for (const k of ["j", "k", "Enter", "?"]) {
      expect(key({ key: k, ctrlKey: true }), k).toBeNull();
      expect(key({ key: k, metaKey: true }), k).toBeNull();
      expect(key({ key: k, altKey: true }), k).toBeNull();
    }
  });

  it("moves nothing while the member types in a field", () => {
    for (const tag of ["INPUT", "TEXTAREA", "SELECT"]) {
      for (const k of ["j", "k", "Enter", "?"]) {
        expect(key({ key: k, target: el(tag) }), `${tag} ${k}`).toBeNull();
      }
    }
    expect(key({ key: "j", target: el("DIV", { contenteditable: "true" }) })).toBeNull();
  });

  it("does nothing during IME composition", () => {
    expect(key({ key: "j", isComposing: true })).toBeNull();
    expect(key({ key: "Enter", keyCode: 229 })).toBeNull();
  });

  it("does nothing while a dialog, a menu or a popover is open", () => {
    for (const k of ["j", "k", "Enter", "?"]) expect(key({ key: k }, true), k).toBeNull();
  });

  it("does nothing on a widget that owns its keys", () => {
    expect(key({ key: "j", target: el("BUTTON", { role: "combobox" }) })).toBeNull();
    expect(key({ key: "j", target: el("BUTTON", {}, el("DIV", { role: "menu" })) })).toBeNull();
    expect(key({ key: "k", target: el("BUTTON", {}, el("DIV", { role: "dialog" })) })).toBeNull();
  });

  it("leaves Enter on a button or a link to that control", () => {
    expect(key({ key: "Enter", target: el("BUTTON") })).toBeNull();
    expect(key({ key: "Enter", target: el("A", { href: "/x" }) })).toBeNull();
    expect(key({ key: "Enter", target: el("DIV", { role: "button" }) })).toBeNull();
    // j and k still move from a focused button.
    expect(key({ key: "j", target: el("BUTTON") })).toBe("next");
  });

  it("names the overlays that stop the keys", () => {
    for (const role of ["dialog", "alertdialog", "menu", "listbox"]) {
      expect(LIST_OVERLAY).toContain(`[role="${role}"]`);
    }
  });
});

describe("the cursor follows the rows on screen", () => {
  const ids = ["a", "b", "c"];

  it("starts on the first row with j or k", () => {
    expect(moveCursor(ids, null, 1)).toBe("a");
    expect(moveCursor(ids, null, -1)).toBe("a");
  });

  it("steps and stops at each end", () => {
    expect(moveCursor(ids, "a", 1)).toBe("b");
    expect(moveCursor(ids, "b", -1)).toBe("a");
    expect(moveCursor(ids, "c", 1)).toBe("c");
    expect(moveCursor(ids, "a", -1)).toBe("a");
  });

  it("has no cursor on an empty list", () => {
    expect(moveCursor([], null, 1)).toBeNull();
    expect(moveCursor([], "a", 1)).toBeNull();
  });

  it("keeps a row that is still on screen, and drops one that left", () => {
    expect(keepCursor(["c", "a"], "a")).toBe("a");
    expect(keepCursor(["c", "d"], "a")).toBeNull();
    expect(keepCursor([], "a")).toBeNull();
    expect(keepCursor(ids, null)).toBeNull();
  });

  it("starts again from the first row after the cursor row left", () => {
    expect(moveCursor(["x", "y"], "a", 1)).toBe("x");
  });
});

describe("the list draws the cursor", () => {
  const noop = () => undefined;
  const rows = [
    { id: "r1", name: "Acme" },
    { id: "r2", name: "Globex" },
  ];

  it("marks each row's open control, so a key can move the focus to it", () => {
    const html = renderToStaticMarkup(
      createElement(RecordList, {
        entity: "leads",
        rows,
        total: 2,
        loading: false,
        sort: null,
        direction: "asc",
        onSort: noop,
        onOpen: noop,
      } as never),
    );
    expect(html).toContain(`${LIST_ROW_ATTR}="r1"`);
    expect(html).toContain(`${LIST_ROW_ATTR}="r2"`);
  });

  it("marks the phone cards and draws the ring on the cursor card only", () => {
    const html = renderToStaticMarkup(
      createElement(RecordCards, {
        rows,
        columns: [{ key: "name", label: "Name" }],
        extra: [],
        ctx: { statuses: [], mode: "native" },
        onOpen: noop,
        cursorId: "r2",
      } as never),
    );
    expect(html).toContain(`${LIST_ROW_ATTR}="r1"`);
    expect(html.match(/ring-ring/g)?.length).toBe(1);
  });

  const list = read("./RecordList.tsx");

  it("listens through listKey, and removes the listener on unmount", () => {
    expect(list).toMatch(/listKey\(/);
    expect(list).toMatch(/window\.addEventListener\("keydown", onKey\)/);
    expect(list).toMatch(/window\.removeEventListener\("keydown", onKey\)/);
    expect(list).toMatch(/document\.querySelector\(LIST_OVERLAY\)/);
  });

  it("leaves j and k to the record sheet while a record is open", () => {
    expect(list).toMatch(/if \(!listListens\(selectedId, otherCardOpen\)\) return;/);
    expect(listListens(null, false)).toBe(true);
    expect(listListens("a", false)).toBe(false);
  });

  it("listens for nothing while a card of the other kind is open", () => {
    expect(listListens(null, true)).toBe(false);
    const page = read("../page.tsx");
    expect(page).toMatch(/otherCardOpen=\{Boolean\(view\.record\)\}/);
    expect(page).toMatch(/otherCardOpen=\{Boolean\(view\.moduleRecord\)\}/);
    const moduleList = read("./ModuleList.tsx");
    expect(moduleList).toMatch(/otherCardOpen=\{otherCardOpen\}/);
    expect(moduleList).toMatch(/recordKeys=\{false\}/);
  });

  it("leaves a key that another handler used", () => {
    const used = { key: "Enter", target: null, metaKey: false, ctrlKey: false, altKey: false, shiftKey: false };
    expect(listKey(used, false)).toBe("open");
    expect(listKey({ ...used, defaultPrevented: true }, false)).toBeNull();
  });

  it("shows no record keys on a module list", () => {
    expect(listShortcuts(true).map((s) => s.section)).toEqual(["List", "Record"]);
    expect(listShortcuts(false).map((s) => s.section)).toEqual(["List"]);
  });

  it("scrolls the cursor row into view below the sticky header", () => {
    expect(list).toMatch(/scrollIntoView\(\{ block: "nearest" \}\)/);
    expect(list).toMatch(/scroll-pt-/);
  });

  it("draws the cursor ring with the shared ring token, never a colour", () => {
    // A card wears a ring. A table row draws no ring, so it wears a tint and a bar.
    expect(list).toMatch(/"ring-2 ring-inset ring-ring"/);
    expect(list).toMatch(/const ROW_CURSOR = "bg-secondary\/60"/);
    expect(list).toMatch(/absolute inset-y-0 left-0 w-0\.5 bg-ring/);
  });
});

describe("one shortcuts sheet, in a shared place", () => {
  it("lives in src/components, and Projects has no copy", () => {
    expect(exists("../../../components/ShortcutsSheet.tsx")).toBe(true);
    expect(exists("../../projects/components/ShortcutsSheet.tsx")).toBe(false);
  });

  it("is what Projects and the CRM list both import", () => {
    const shared = /import \{[^}]*\bShortcutsSheet\b[^}]*\} from "@\/components\/ShortcutsSheet"/;
    expect(read("../../projects/page.tsx")).toMatch(shared);
    expect(read("./RecordList.tsx")).toMatch(shared);
  });

  it("takes its sections from the caller, so the shared file names no app", () => {
    const sheet = read("../../../components/ShortcutsSheet.tsx");
    expect(sheet).not.toMatch(/from "@\/app\//);
    expect(sheet).not.toMatch(/from "\.\.\/app\//);
  });

  it("lists the keys that the CRM answers to", () => {
    const rows = CRM_SHORTCUTS.flatMap((s) => s.rows.map((r) => r.keys));
    for (const k of ["j", "k", "Enter", "?"]) expect(rows).toContain(k);
  });
});
