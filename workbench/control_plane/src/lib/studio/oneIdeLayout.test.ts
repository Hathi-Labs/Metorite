/**
 * ONE-1a fence: the layout of the one Studio IDE.
 *
 * Mutation 1: make `writeFilesOpen` write nothing, or `readFilesOpen` ignore the stored value.
 *   "fold toggles and persists per member" turns red.
 * Mutation 2: put a file tab before App, or keep a closed tab in front. "App tab first, file tabs
 *   follow, close falls back to App" turns red.
 * Mutation 3: show the Problems line at 0. "problems line only when count > 0" turns red.
 * Mutation 4: register the key listener in the bubble phase. "listens in the capture phase" turns red.
 * Mutation 5: drop the contenteditable return in `installFoldKey`. "leaves Ctrl+B to a rich text field" turns red.
 * Mutation 6: append the new path on a rename, or keep the tab of a deleted file. "a rename keeps the
 *   place" or "a delete closes the tab" turns red.
 * Mutation 7: give no Files tab in `openFilesView`. "the Files branch opens the Files tab" turns red.
 * Mutation 8: copy the Mac rule into the IDE. "shares the Mac rule" turns red.
 */
import { describe, expect, it } from "vitest";

import {
  APP_TAB, closeFile, followSheet, initialPhone, phoneAppTabs, phonePick, phoneStart, PHONE_VIEWS, setPhoneView, closeTab, FILES_VIEW, fileTabId, followSelected, initialTabs, isFoldKey, keepFiles, openFile,
  openFilesView, problemsLineShown, problemsLineText, readFilesOpen, showTab, tabFile, tabList, writeFilesOpen,
} from "./oneIdeLayout";
import { foldKeyLabel, installFoldKey } from "./useIdeFoldKey";
import { isMacPlatform } from "@/lib/keyboard";
import { readFileSync } from "node:fs";
import { bindChatScope, chatKey, chatScope } from "@/lib/sessions";

function store() {
  const m = new Map<string, string>();
  return {
    map: m,
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, v),
    removeItem: (k: string) => void m.delete(k),
  } as unknown as Storage & { map: Map<string, string> };
}

const key = (e: Partial<{ key: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean; shiftKey: boolean; repeat: boolean }>) => {
  const ev = new Event("keydown", { cancelable: true });
  return Object.assign(ev, { key: "b", ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, repeat: false, ...e });
};

describe("the Files fold", () => {
  it("fold toggles and persists per member", () => {
    const s = store();
    const ana = chatKey("studioIde", undefined, chatScope("ana@x.test", "org-1"));
    const ben = chatKey("studioIde", undefined, chatScope("ben@x.test", "org-1"));
    expect(readFilesOpen(s, ana)).toBe(true);
    writeFilesOpen(!readFilesOpen(s, ana), s, ana);
    expect(readFilesOpen(s, ana)).toBe(false);
    // Another member on the same browser keeps the default.
    expect(readFilesOpen(s, ben)).toBe(true);
    writeFilesOpen(!readFilesOpen(s, ana), s, ana);
    expect(readFilesOpen(s, ana)).toBe(true);
  });

  it("uses the member's own chat namespace, and keeps nothing with no member", () => {
    const s = store();
    bindChatScope(chatScope("ana@x.test", "org-1"));
    try {
      writeFilesOpen(false, s);
      expect([...s.map.keys()]).toEqual(["cc-chat::ana@x.test|org-1::studioIde"]);
    } finally {
      bindChatScope(null);
    }
    const t = store();
    writeFilesOpen(false, t);
    expect(t.map.size).toBe(0);
    expect(readFilesOpen(t)).toBe(true);
  });

  it("reads a broken value as open", () => {
    const s = store();
    s.setItem("k", "{not json");
    expect(readFilesOpen(s, "k")).toBe(true);
  });

  it("folds on Ctrl+B and Cmd+B only", () => {
    expect(isFoldKey(key({ ctrlKey: true }))).toBe(true);
    expect(isFoldKey(key({ metaKey: true, key: "B" }))).toBe(true);
    expect(isFoldKey(key({}))).toBe(false);
    expect(isFoldKey(key({ ctrlKey: true, shiftKey: true }))).toBe(false);
    expect(isFoldKey(key({ ctrlKey: true, altKey: true }))).toBe(false);
    expect(isFoldKey(key({ ctrlKey: true, key: "k" }))).toBe(false);
  });

  it("listens in the capture phase, stops the browser default, and takes the listener away", () => {
    const calls: Array<{ type: string; capture: unknown }> = [];
    const target = new EventTarget();
    const add = target.addEventListener.bind(target);
    target.addEventListener = (type: string, fn: EventListenerOrEventListenerObject | null, opt?: boolean | AddEventListenerOptions) => {
      calls.push({ type, capture: opt });
      add(type, fn, opt);
    };
    let n = 0;
    const off = installFoldKey(target, () => { n += 1; });
    expect(calls).toEqual([{ type: "keydown", capture: { capture: true } }]);
    const ev = key({ ctrlKey: true });
    target.dispatchEvent(ev);
    expect(n).toBe(1);
    expect(ev.defaultPrevented).toBe(true);
    target.dispatchEvent(key({ ctrlKey: true, repeat: true }));
    target.dispatchEvent(key({ key: "b" }));
    expect(n).toBe(1);
    off();
    target.dispatchEvent(key({ ctrlKey: true }));
    expect(n).toBe(1);
  });

  it("leaves Ctrl+B to a rich text field, and still folds in a textarea such as Monaco", () => {
    // A rich text field: Ctrl+B is bold there, so the fold does not run and the default stays.
    const rich = Object.assign(new EventTarget(), { isContentEditable: true });
    let n = 0;
    installFoldKey(rich, () => { n += 1; });
    const bold = key({ ctrlKey: true });
    rich.dispatchEvent(bold);
    expect(n).toBe(0);
    expect(bold.defaultPrevented).toBe(false);
    // A textarea (the input of Monaco) and a plain input fold.
    for (const tagName of ["TEXTAREA", "INPUT"]) {
      const field = Object.assign(new EventTarget(), { tagName, isContentEditable: false });
      let m = 0;
      installFoldKey(field, () => { m += 1; });
      const ev = key({ metaKey: true });
      field.dispatchEvent(ev);
      expect(m).toBe(1);
      expect(ev.defaultPrevented).toBe(true);
    }
  });

  it("shares the Mac rule of the sidebar fold for the rail words", () => {
    expect(isMacPlatform({ platform: "MacIntel" })).toBe(true);
    expect(isMacPlatform({ platform: "iPhone" })).toBe(true);
    expect(isMacPlatform({ platform: "Win32" })).toBe(false);
    expect(isMacPlatform(undefined)).toBe(false);
    expect(foldKeyLabel(true)).toBe("⌘B");
    expect(foldKeyLabel(false)).toBe("Ctrl+B");
    // One copy of the rule: the sidebar fold and the IDE hook both import it.
    const src = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf8");
    expect(src("../../components/SidebarFold.tsx")).toContain("const FOLD_KEYS = isMacPlatform() ?");
    const hook = src("./useIdeFoldKey.ts");
    expect(hook).toContain("useSyncExternalStore(noSubscribe, () => isMacPlatform(), () => false)");
    expect(hook).not.toMatch(/navigator\.platform/);
  });
});

describe("the tabs", () => {
  it("App tab first, file tabs follow, close falls back to App", () => {
    let s = initialTabs();
    expect(tabList(s).map((t) => t.id)).toEqual([APP_TAB]);
    expect(s.active).toBe(APP_TAB);
    s = openFile(s, "screens/MaterialList.tsx");
    s = openFile(s, "lib/a.ts");
    expect(tabList(s).map((t) => t.label)).toEqual(["App", "MaterialList.tsx", "a.ts"]);
    expect(s.active).toBe(fileTabId("lib/a.ts"));
    // A file that is open already comes to the front, with no second tab.
    s = openFile(s, "screens/MaterialList.tsx");
    expect(s.files).toEqual(["screens/MaterialList.tsx", "lib/a.ts"]);
    expect(tabFile(s.active)).toBe("screens/MaterialList.tsx");
    // Close of a tab behind keeps the front tab.
    s = closeFile(s, "lib/a.ts");
    expect(tabFile(s.active)).toBe("screens/MaterialList.tsx");
    // Close of the front tab gives the App.
    s = closeFile(s, "screens/MaterialList.tsx");
    expect(s.active).toBe(APP_TAB);
    expect(tabList(s).map((t) => t.id)).toEqual([APP_TAB]);
  });

  it("gives the App for an unknown tab, and closes the tabs of files that are gone", () => {
    let s = openFile(initialTabs(), "a.ts");
    expect(showTab(s, fileTabId("zz.ts")).active).toBe(APP_TAB);
    expect(showTab(s, APP_TAB).active).toBe(APP_TAB);
    expect(keepFiles(s, ["a.ts"])).toBe(s);
    s = keepFiles(s, ["b.ts"]);
    expect(s).toEqual({ files: [], active: APP_TAB });
    expect(tabFile(APP_TAB)).toBeNull();
  });

  it("a new file opens its tab in front (add)", () => {
    let s = openFile(initialTabs(), "a.ts");
    s = followSelected(s, "a.ts", "b.ts", ["a.ts", "b.ts"]);
    expect(s.files).toEqual(["a.ts", "b.ts"]);
    expect(s.active).toBe(fileTabId("b.ts"));
    // From the Files tab, with no file picked, the first file opens its tab.
    let v = openFilesView(initialTabs());
    v = followSelected(v, null, "screens/A.tsx", ["screens/A.tsx"]);
    expect(v.files).toEqual(["screens/A.tsx"]);
    expect(v.active).toBe(fileTabId("screens/A.tsx"));
    // The same pick changes nothing.
    expect(followSelected(s, "b.ts", "b.ts", ["a.ts", "b.ts"])).toBe(s);
  });

  it("a rename keeps the place of the tab, and the tab stays in front", () => {
    let s = openFile(openFile(openFile(initialTabs(), "a.ts"), "b.ts"), "c.ts");
    s = showTab(s, fileTabId("b.ts"));
    s = followSelected(s, "b.ts", "lib/b2.ts", ["a.ts", "lib/b2.ts", "c.ts"]);
    expect(s.files).toEqual(["a.ts", "lib/b2.ts", "c.ts"]);
    expect(s.active).toBe(fileTabId("lib/b2.ts"));
    expect(tabList(s).map((t) => t.label)).toEqual(["App", "a.ts", "b2.ts", "c.ts"]);
  });

  it("a delete closes the tab, and the App comes to the front", () => {
    let s = openFile(openFile(initialTabs(), "a.ts"), "b.ts");
    s = followSelected(s, "b.ts", null, ["a.ts"]);
    expect(s.files).toEqual(["a.ts"]);
    expect(s.active).toBe(APP_TAB);
    // A pick that goes to none while the file stays (the Files tab opens) keeps every tab.
    const t = openFile(initialTabs(), "a.ts");
    expect(followSelected(t, "a.ts", null, ["a.ts"])).toBe(t);
  });

  it("the Files branch opens the Files tab, and its close gives the App", () => {
    let s = openFilesView(initialTabs());
    expect(s.active).toBe(FILES_VIEW);
    expect(tabList(s).map((t) => t.label)).toEqual(["App", "Files"]);
    expect(showTab(s, FILES_VIEW).active).toBe(FILES_VIEW);
    // No Files tab: its id is unknown, so the App comes to the front.
    expect(showTab(initialTabs(), FILES_VIEW).active).toBe(APP_TAB);
    s = openFile(s, "a.ts");
    expect(tabList(s).map((t) => t.id)).toEqual([APP_TAB, FILES_VIEW, fileTabId("a.ts")]);
    expect(closeTab(s, FILES_VIEW).active).toBe(fileTabId("a.ts"));
    s = closeTab(showTab(s, FILES_VIEW), FILES_VIEW);
    expect(s.active).toBe(APP_TAB);
    expect(tabList(s).map((t) => t.id)).toEqual([APP_TAB, fileTabId("a.ts")]);
    expect(closeTab(s, fileTabId("a.ts")).files).toEqual([]);
  });
});

describe("the Problems line", () => {
  it("problems line only when count > 0", () => {
    expect(problemsLineShown(0)).toBe(false);
    expect(problemsLineShown(1)).toBe(true);
    expect(problemsLineText(1)).toBe("1 problem");
    expect(problemsLineText(3)).toBe("3 problems");
  });
});

// ── ONE-1b: the phone switch ──
// Mutation: make `initialPhone` start on "app", or let `followSheet` flip before the sheet was seen.
//   "first view is Chat" or "a sheet not yet open is no close" turns red.
describe("phone view (ONE-1b)", () => {
  it("first view is Chat, and the switch has two views", () => {
    expect(initialPhone().view).toBe("chat");
    expect(PHONE_VIEWS.map((v) => v.id)).toEqual(["chat", "app"]);
  });
  it("the first view follows the sheet (ONE-1b fix)", () => {
    expect(phoneStart({ open: true, mode: "peek" }).view).toBe("app");
    expect(phoneStart({ open: false, mode: "full" }).view).toBe("chat");
    expect(phoneStart({ open: true, mode: "full" }).view).toBe("chat");
  });
  it("the switch toggles", () => {
    const app = setPhoneView(initialPhone(), "app");
    expect(app.view).toBe("app");
    expect(setPhoneView(app, "chat").view).toBe("chat");
    expect(setPhoneView(app, "nope")).toBe(app);
  });
  it("a file pick or an Explorer pick shows App", () => {
    expect(phonePick(initialPhone()).view).toBe("app");
    const app = phonePick(initialPhone());
    expect(phonePick(app)).toBe(app);
  });
  it("Problems shows only with a problem", () => {
    const tabs = [{ id: "explorer" }, { id: "editor" }, { id: "problems" }];
    expect(phoneAppTabs(tabs, 0).map((t) => t.id)).toEqual(["explorer", "editor"]);
    expect(phoneAppTabs(tabs, 2).map((t) => t.id)).toEqual(["explorer", "editor", "problems"]);
  });
  it("a sheet not yet open is no close", () => {
    const s = initialPhone();
    expect(followSheet(s, false)).toBe(s);
  });
  it("a sheet that the member closes by itself gives App", () => {
    const seen = followSheet(initialPhone(), true);
    expect(seen).toEqual({ view: "chat", sheetSeen: true });
    expect(followSheet(seen, false)).toEqual({ view: "app", sheetSeen: false });
  });
  it("a close with App in front keeps App, and the sheet may open again", () => {
    const seen = followSheet(setPhoneView(initialPhone(), "app"), true);
    expect(followSheet(seen, false).view).toBe("app");
    expect(followSheet(initialPhone(), true).sheetSeen).toBe(true);
  });
});
