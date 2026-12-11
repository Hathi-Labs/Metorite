import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

import { seedForms } from "./__fixtures__/formsStub";
import { modelOf } from "./editorState";
import { mayOpenLate } from "./leaveGuard";
import { listenPage, livePick, partOf, PICK_SANDBOX, pickOf, type PagePick } from "./pagePick";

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
const el = (n: Fake | null): Element | null =>
  n &&
  ({
    of: n,
    closest: (s: string) => {
      for (let up: Fake | undefined = n; up; up = up.up) if (any(up, s)) return el(up);
      return null;
    },
    querySelector: (s: string) => el(below(n, s)),
    getAttribute: (name: string) => (name === "id" ? (n.id ?? null) : null),
  } as unknown as Element);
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
    ["the logo", logo, { kind: "look" }, logo],
    ["the ground", body, { kind: "look" }, null],
    ["the notice", notice, { kind: "consent" }, notice],
    ["the marketing box", tick.kids[0].kids[1], { kind: "consent" }, tick],
    ["a part of a landing page", points, { kind: "page" }, body.kids[0].kids[4]],
    ["the title over the form", formTitle, { kind: "page" }, formTitle],
    ["the foot", foot, { kind: "page" }, body.kids[1]],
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
  it("shows the list for a question that is gone, and for a page part of a plain form", () => {
    expect(livePick({ kind: "question", key }, model)).toEqual({ kind: "question", key });
    expect(livePick({ kind: "question", key: "gone" }, model)).toBeNull();
    expect(livePick({ kind: "page" }, { ...model, landing: null })).toBeNull();
    expect(livePick({ kind: "page" }, { ...model, landing: { parts: [{ kind: "form" }] } })).toEqual({ kind: "page" });
    expect(livePick({ kind: "look" }, model)).toEqual({ kind: "look" });
  });
  it("finds the part again after the page loads again", () => {
    const doc = { getElementById: (id: string) => el(below(body, `#${id}`)), querySelector: (s: string) => el(below(body, s)) } as unknown as Document;
    expect(of(partOf(doc, { kind: "question", key: "name" }))).toBe(row);
    expect(partOf(doc, { kind: "question", key: "gone" })).toBeNull();
    expect(of(partOf(doc, { kind: "words", part: "headline" }))).toBe(h1);
    expect(of(partOf(doc, { kind: "words", part: "button" }))).toBe(send);
    expect(of(partOf(doc, { kind: "consent" }))).toBe(notice);
    expect(partOf(doc, { kind: "look" })).toBeNull();
    expect(partOf(doc, null)).toBeNull();
  });
});

describe("the listeners of the page", () => {
  const start = (target: Fake | null = input) => {
    const on = { pick: vi.fn(), over: vi.fn(), escape: vi.fn() };
    const doc = Object.assign(new EventTarget(), { documentElement: { clientWidth: 360 }, elementFromPoint: () => el(target) });
    const off = listenPage(doc as unknown as Document, on);
    const fire = (name: string, at: object = {}) => {
      const e = Object.assign(new Event(name, { cancelable: true }), { button: 0, isPrimary: true, clientX: 10, clientY: 10, pointerType: "mouse", ...at });
      doc.dispatchEvent(e);
      return e;
    };
    return { on, off, fire };
  };
  it("reads the point of the press, so a disabled button is picked too", () => {
    const { on, fire } = start(send);
    fire("pointerdown");
    fire("pointerup");
    expect(on.pick).toHaveBeenCalledWith({ kind: "words", part: "button" });
    expect(on.pick).toHaveBeenCalledOnce();
  });
  it("is no pick after a drag, a right click, a press on the scroll bar or a lift with no press", () => {
    const { on, fire } = start();
    fire("pointerdown");
    fire("pointerup", { clientY: 60 });
    fire("pointerdown", { button: 2 });
    fire("pointerup", { button: 2 });
    fire("pointerdown", { clientX: 365 });
    fire("pointerup", { clientX: 365 });
    fire("pointerup");
    expect(on.pick).not.toHaveBeenCalled();
  });
  it.each(["click", "auxclick", "submit", "mousedown", "dragstart"])("stops the %s of the page", (name) => {
    expect(start().fire(name).defaultPrevented).toBe(true);
  });
  it("tells the part under a mouse, and none under a finger", () => {
    const { on, fire } = start();
    fire("pointermove");
    expect(of(on.over.mock.calls[0][0] as Element)).toBe(row);
    fire("pointermove", { pointerType: "touch" });
    expect(on.over).toHaveBeenLastCalledWith(null);
  });
  it("hears Escape, and nothing after it is taken off", () => {
    const { on, off, fire } = start();
    fire("keydown", { key: "a" });
    expect(on.escape).not.toHaveBeenCalled();
    fire("keydown", { key: "Escape" });
    expect(on.escape).toHaveBeenCalledOnce();
    off();
    fire("keydown", { key: "Escape" });
    fire("pointerdown");
    fire("pointerup");
    expect(on.escape).toHaveBeenCalledOnce();
    expect(on.pick).not.toHaveBeenCalled();
    expect(fire("click").defaultPrevented).toBe(false);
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
