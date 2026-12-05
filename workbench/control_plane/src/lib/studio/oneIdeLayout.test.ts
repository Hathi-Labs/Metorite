/**
 * ONE-1a fence: the layout of the one Studio IDE.
 *
 * Mutation 1: make `writeFilesOpen` write nothing, or `readFilesOpen` ignore the stored value.
 *   "fold toggles and persists per member" turns red.
 * Mutation 2: put a file tab before App, or keep a closed tab in front. "App tab first, file tabs
 *   follow, close falls back to App" turns red.
 * Mutation 3: show the Problems line at 0. "problems line only when count > 0" turns red.
 * Mutation 4: register the key listener in the bubble phase. "listens in the capture phase" turns red.
 */
import { describe, expect, it } from "vitest";

import {
  APP_TAB, closeFile, fileTabId, initialTabs, isFoldKey, keepFiles, openFile, problemsLineShown, problemsLineText,
  readFilesOpen, showTab, tabFile, tabList, writeFilesOpen,
} from "./oneIdeLayout";
import { installFoldKey } from "./useIdeFoldKey";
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
});

describe("the Problems line", () => {
  it("problems line only when count > 0", () => {
    expect(problemsLineShown(0)).toBe(false);
    expect(problemsLineShown(1)).toBe(true);
    expect(problemsLineText(1)).toBe("1 problem");
    expect(problemsLineText(3)).toBe("3 problems");
  });
});
