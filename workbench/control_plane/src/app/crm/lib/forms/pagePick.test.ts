import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

import { seedForms } from "./__fixtures__/formsStub";
import { modelOf } from "./editorState";
import { mayOpenLate } from "./leaveGuard";
import { livePick, partOf, pickAt, PICK_SANDBOX, pickOf, type PagePick } from "./pagePick";

// Click the page (CRM-M10 WF-3b, task 6090). The tests run with no DOM, so a page is a small tree of the
// elements of `form_page.py` and `form_landing.py`. `e2e/crm-form-pick.spec.ts` runs it in a browser.

type Fake = { tag: string; id?: string; cls?: string; kids: Fake[]; up?: Fake };
const node = (tag: string, at: { id?: string; cls?: string } = {}, ...kids: Fake[]): Fake => {
  const me: Fake = { tag, ...at, kids };
  for (const k of kids) k.up = me;
  return me;
};
/** One simple selector, or the last of a pair such as `.l-form h2`. */
function fits(n: Fake, one: string): boolean {
  const [last, ...before] = one.trim().split(" ").reverse();
  const prefix = /^\[id\^="(.+)"\]$/.exec(last)?.[1];
  const hit = prefix ? !!n.id?.startsWith(prefix) : last[0] === "." ? !!n.cls?.split(" ").includes(last.slice(1)) : last[0] === "#" ? n.id === last.slice(1) : n.tag === last;
  if (!hit || before.length === 0) return hit;
  for (let up = n.up; up; up = up.up) if (fits(up, before.join(" "))) return true;
  return false;
}
const any = (n: Fake, selector: string) => selector.split(",").some((s) => fits(n, s));
const below = (n: Fake, selector: string): Fake | null => {
  for (const k of n.kids) {
    const hit = any(k, selector) ? k : below(k, selector);
    if (hit) return hit;
  }
  return null;
};
const made = new Map<Fake, Element>();
const el = (n: Fake | null): Element | null => {
  if (!n) return null;
  if (!made.has(n)) made.set(n, build(n));
  return made.get(n)!;
};
const build = (n: Fake): Element =>
  ({
    of: n,
    closest: (s: string) => {
      for (let up: Fake | undefined = n; up; up = up.up) if (any(up, s)) return el(up);
      return null;
    },
    querySelector: (s: string) => el(below(n, s)),
    // `indexOf` compares elements, so each node keeps one.
    get ownerDocument() {
      return { querySelectorAll: (q: string) => all(body, q) };
    },
    getAttribute: (name: string) => (name === "id" ? (n.id ?? null) : null),
  } as unknown as Element);
const all = (n: Fake, q: string): Element[] => n.kids.flatMap((k) => [...(any(k, q) ? [el(k)!] : []), ...all(k, q)]);
const of = (e: Element | null) => (e as unknown as { of: Fake } | null)?.of ?? null;

const input = node("input", { id: "f_name" });
const label = node("label");
const err = node("span", { id: "e_name" });
const row = node("div", { cls: "f" }, label, input, err);
const tick = node("div", { cls: "f w" }, node("div", { cls: "cb" }, node("input", { id: "mk" }), node("label")));
const logo = node("img", { cls: "logo plate" });
const h1 = node("h1");
const intro = node("p", { cls: "intro" });
const notice = node("p", { cls: "notice", id: "notice" });
const send = node("button", { id: "send" });
const points = node("li");
const formTitle = node("h2");
const cta = node("a", { cls: "l-cta" });
const foot = node("p");
const body = node(
  "body", {},
  node("main", {}, logo, h1, intro, node("p", {}, cta), node("section", { cls: "l-p l-points" }, node("ul", {}, points)),
    node("section", { cls: "l-form" }, formTitle, node("form", { id: "form" }, row, tick, notice, send))),
  node("footer", { cls: "l-foot" }, foot),
);

describe("the right of the frame", () => {
  it("is to be read, and nothing else: no script, no form, no window, no top page", () => {
    expect(PICK_SANDBOX).toBe("allow-same-origin");
    expect(PICK_SANDBOX).not.toMatch(/allow-(scripts|forms|popups|top-navigation|modals|downloads)/);
  });
  it("comes with a rule file that writes nothing into the page", () => {
    const src = readFileSync(new URL("./pagePick.ts", import.meta.url), "utf8").replace(/^\s*(\/\/|\*|\/\*).*$/gm, "");
    expect(src).not.toMatch(/innerHTML|outerHTML|insertAdjacent|setAttribute|append|document\.write|textContent|classList/);
  });
});

describe("a click on the page", () => {
  it.each<[string, Fake, PagePick, Fake | null]>([
    ["the label of a question", label, { kind: "question", key: "name" }, row],
    ["its box", input, { kind: "question", key: "name" }, row],
    ["its error line", err, { kind: "question", key: "name" }, row],
    ["the headline", h1, { kind: "words", part: "headline" }, h1],
    ["the line under it", intro, { kind: "words", part: "intro" }, intro],
    ["the send button", send, { kind: "words", part: "button" }, send],
    ["the button of a landing page", cta, { kind: "words", part: "button" }, cta],
    ["the logo", logo, { kind: "look", on: "logo" }, logo],
    ["the ground", body, { kind: "look" }, null],
    ["the notice", notice, { kind: "consent" }, notice],
    ["the marketing box", tick.kids[0].kids[1], { kind: "consent" }, tick],
    ["a part of a landing page", points, { kind: "page", part: 0 }, body.kids[0].kids[4]],
    ["the title over the form", formTitle, { kind: "page", part: 1 }, formTitle],
    ["the foot", foot, { kind: "page", part: 2 }, body.kids[1]],
  ])("on %s opens its settings", (_, from, pick, box) => {
    const found = pickOf(el(from));
    expect(found?.pick).toEqual(pick);
    expect(of(found?.box ?? null)).toBe(box);
  });
  it("outside the page opens nothing", () => {
    expect(pickOf(null)).toBeNull();
  });
});

describe("the pick and the form", () => {
  const model = modelOf(seedForms()[0]);
  const key = model.fields[0].key;
  it("shows the list for a question that is gone, and keeps the Page card of a plain form for its Undo", () => {
    expect(livePick({ kind: "question", key }, model)).toEqual({ kind: "question", key });
    expect(livePick({ kind: "question", key: "gone" }, model)).toBeNull();
    expect(livePick({ kind: "page" }, model)).toEqual({ kind: "page" });
    expect(livePick({ kind: "look" }, model)).toEqual({ kind: "look" });
  });
  it("finds the part again after the page loads again", () => {
    const doc = { getElementById: (id: string) => el(below(body, `#${id}`)), querySelector: (s: string) => el(below(body, s)), querySelectorAll: (s: string) => all(body, s), documentElement: el(body) } as unknown as Document;
    expect(of(partOf(doc, { kind: "question", key: "name" }))).toBe(row);
    expect(partOf(doc, { kind: "question", key: "gone" })).toBeNull();
    expect(of(partOf(doc, { kind: "words", part: "headline" }))).toBe(h1);
    expect(of(partOf(doc, { kind: "words", part: "button" }))).toBe(send);
    expect(of(partOf(doc, { kind: "consent" }))).toBe(notice);
    expect(of(partOf(doc, { kind: "look" }))).toBe(body);
    expect(of(partOf(doc, { kind: "look", on: "logo" }))).toBe(logo);
    expect(of(partOf(doc, { kind: "page", part: 1 }))).toBe(formTitle);
    expect(partOf(doc, { kind: "page", part: 9 })).toBeNull();
    expect(partOf(doc, null)).toBeNull();
  });
});

describe("the point of the page", () => {
  it("reads the point of the page, so a disabled button is picked too", () => {
    const at = vi.fn(() => el(send));
    expect(pickAt({ elementFromPoint: at } as unknown as Document, 3, 4)?.pick).toEqual({ kind: "words", part: "button" });
    expect(at).toHaveBeenCalledWith(3, 4);
    expect(pickAt({ elementFromPoint: () => null } as unknown as Document, 3, 4)).toBeNull();
  });
});

describe("a publish that ends late (review of PR 4393)", () => {
  it("opens the form only over the list, or over that same form", () => {
    expect(mayOpenLate({ tab: "forms", form: null }, "a")).toBe(true);
    expect(mayOpenLate({ tab: "forms", form: "a" }, "a")).toBe(true);
    expect(mayOpenLate({ tab: "forms", form: "b" }, "a")).toBe(false);
    expect(mayOpenLate({ tab: "leads" }, "a")).toBe(false);
  });
});
