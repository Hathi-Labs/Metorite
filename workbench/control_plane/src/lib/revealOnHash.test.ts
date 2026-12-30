/** Task 7135: a link to an anchor lands on a section that draws after a read. */
import { MiniElement, miniDocument } from "@/lib/testing/miniDom";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { revealOnHash } from "./revealOnHash";

let scroller: MiniElement;
let section: MiniElement;
let hash = "";
let moved: (() => void) | null = null;
const scrolls: ScrollToOptions[] = [];
const heard = new Map<string, () => void>();
const win = {
  get location() { return { hash }; },
  matchMedia: () => ({ matches: false }),
  addEventListener: (t: string, fn: () => void) => heard.set(t, fn),
  removeEventListener: (t: string) => heard.delete(t),
  setTimeout: () => 1,
  clearTimeout: () => {},
} as unknown as Window;
const doc = miniDocument as unknown as Document;

beforeEach(() => {
  hash = "#here";
  moved = null;
  scrolls.length = 0;
  heard.clear();
  vi.stubGlobal("getComputedStyle", (el: unknown) => ({ overflowY: el === scroller ? "auto" : "visible" }));
  vi.stubGlobal("MutationObserver", class {
    constructor(private fn: () => void) {}
    observe() { moved = this.fn; }
    disconnect() { moved = null; }
  });
  scroller = miniDocument.createElement("div");
  Object.assign(scroller, { clientTop: 0, clientHeight: 800, scrollHeight: 2000, scrollTo: (o: ScrollToOptions) => scrolls.push(o) });
  section = miniDocument.createElement("section");
  section.setAttribute("id", "here");
  section.setAttribute("tabindex", "-1");
  section.getBoundingClientRect = () => ({ left: 0, top: 500, right: 100, bottom: 700, width: 100, height: 200 });
  scroller.appendChild(section);
  miniDocument.body.appendChild(scroller);
});

afterEach(() => {
  miniDocument.body.removeChild(scroller);
  vi.unstubAllGlobals();
});

describe("revealOnHash", () => {
  it("puts the section at the top and gives it the focus", () => {
    revealOnHash("here", win, doc);
    expect(scrolls).toEqual([{ top: 500, behavior: "smooth" }]);
    expect(miniDocument.activeElement).toBe(section);
  });
  it("leaves the space that the section asks for, on each align", () => {
    const spaced = { ...win, location: { hash }, getComputedStyle: () => ({ scrollMarginTop: "16px" }) } as unknown as Window;
    revealOnHash("here", spaced, doc);
    moved!();
    expect(scrolls.map((s) => s.top)).toEqual([484, 484]);
  });
  it("does nothing when the address does not ask", () => {
    hash = "";
    revealOnHash("here", win, doc);
    expect(scrolls).toEqual([]);
  });
  it("aligns again when the page draws more, until the member acts", () => {
    revealOnHash("here", win, doc);
    moved!();
    expect(scrolls).toHaveLength(2);
    heard.get("wheel")!();
    expect(moved).toBeNull();
    expect(heard.size).toBe(0);
  });
});
