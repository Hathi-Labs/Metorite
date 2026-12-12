// No jsdom in this package (vitest runs in node), so a minimal fake DOM stands
// in. The script is read from disk and run unchanged with `new Function`.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { transformSync } from "esbuild";
import { afterEach, describe, expect, it, vi } from "vitest";

const PATH = resolve(__dirname, "../../../../../public/embed/form.js");
const SRC = readFileSync(PATH, "utf-8");
/** The script that the first lines loaded. A line with no `data-show` must get the same page from both. */
const V1 = readFileSync(resolve(__dirname, "__fixtures__/embedV1.txt"), "utf-8");
const ORIGIN = "https://forms.example.com";

type Listener = (e: unknown) => void;
interface FakeEl {
  tag: string;
  attrs: Record<string, string>;
  style: { cssText: string; height?: string };
  parentNode: FakeEl | null;
  children: FakeEl[];
  contentWindow: object;
  href?: string;
  protocol?: string;
  host?: string;
  pathname?: string;
  src?: string;
  getAttribute(k: string): string | null;
  setAttribute(k: string, v: string): void;
  insertBefore(n: FakeEl, ref: FakeEl | null): void;
}

function makeEl(tag: string): FakeEl {
  const el: FakeEl = {
    tag,
    attrs: {},
    style: { cssText: "" },
    parentNode: null,
    children: [],
    contentWindow: {},
    getAttribute(k) {
      return k in el.attrs ? el.attrs[k] : null;
    },
    setAttribute(k, v) {
      el.attrs[k] = v;
    },
    insertBefore(n, ref) {
      n.parentNode = el;
      const i = ref ? el.children.indexOf(ref) : -1;
      if (i < 0) el.children.push(n);
      else el.children.splice(i, 0, n);
    },
  };
  return el;
}

function applyStyle(el: FakeEl) {
  const m = /height:(\d+(?:\.\d+)?px)/.exec(el.style.cssText);
  if (m && el.style.height === undefined) el.style.height = m[1];
}

function makePage(search = "", referrer = "") {
  const body = makeEl("body");
  const listeners: Record<string, Listener[]> = {};
  const fired: { type: string; detail: unknown }[] = [];
  const doc = {
    currentScript: null as FakeEl | null,
    referrer,
    createElement(tag: string) {
      const el = makeEl(tag);
      if (tag === "a") {
        Object.defineProperty(el, "href", {
          set(v: string) {
            const u = new URL(v);
            el.protocol = u.protocol;
            el.host = u.host;
            el.pathname = u.pathname;
          },
          get: () => "",
        });
      }
      return el;
    },
    getElementsByTagName(tag: string): FakeEl[] {
      return body.children.filter((c) => c.tag === tag);
    },
  };
  const win = {
    location: { href: "https://customer.example.org/page" + search, search, origin: "https://customer.example.org", pathname: "/page" },
    addEventListener(t: string, fn: Listener) {
      (listeners[t] ||= []).push(fn);
    },
    dispatchEvent(ev: { type: string; detail: unknown }) {
      fired.push({ type: ev.type, detail: ev.detail });
      return true;
    },
  };
  class CustomEventFake {
    type: string;
    detail: unknown;
    constructor(type: string, init: { detail: unknown }) {
      this.type = type;
      this.detail = init.detail;
    }
  }
  function addScript(token: string | null, extra: Record<string, string> = {}, src = ORIGIN + "/f/embed.js") {
    const s = makeEl("script");
    s.src = src;
    if (token !== null) s.attrs["data-form"] = token;
    Object.assign(s.attrs, extra);
    body.insertBefore(s, null);
    return s;
  }
  function run(script: FakeEl, current = true, source = SRC) {
    doc.currentScript = current ? script : null;
    new Function("document", "window", "CustomEvent", source)(doc, win, CustomEventFake);
    body.children.filter((c) => c.tag === "iframe").forEach(applyStyle);
  }
  const frames = () => body.children.filter((c) => c.tag === "iframe");
  function post(data: unknown, origin: string, source: unknown) {
    (listeners.message || []).forEach((l) => l({ data, origin, source }));
  }
  const setPath = (path: string) => { win.location.pathname = path; };
  return { addScript, run, frames, post, fired, listeners, setPath, body, doc, win };
}

function query(src: string): Record<string, string> {
  const out: Record<string, string> = {};
  new URL(src).searchParams.forEach((v, k) => (out[k] = v));
  return out;
}

const TOKEN = "tok_demoABC123";

describe("form.js source", () => {
  it("is small", () => {
    expect(Buffer.byteLength(SRC, "utf-8")).toBeLessThan(3072);
  });
  it.each([/cookie/i, /localStorage/, /sessionStorage/, /eval/, /innerHTML/, /document\.write/, /metorite/i, /aroh/i, /fetch/, /XMLHttpRequest/, /sendBeacon/, /WebSocket/])(
    "does not contain %s",
    (re) => {
      expect(SRC).not.toMatch(re);
    },
  );
  it("is one IIFE with no global", () => {
    expect(SRC.startsWith("(function(){")).toBe(true);
    expect(SRC.trimEnd().endsWith("})();")).toBe(true);
    expect(SRC).not.toMatch(/window\.\w+\s*=/);
  });
});

describe("form.js iframe", () => {
  it("builds the src with page_url, referrer, origin, embed=1 and the five utm tags", () => {
    const p = makePage("?utm_source=a&utm_medium=b&utm_campaign=c&utm_term=d&utm_content=e&x=1", "https://ref.example/");
    p.run(p.addScript(TOKEN));
    const [f] = p.frames();
    expect(f.attrs["src"] ?? (f as unknown as { src: string }).src).toBeTruthy();
    const src = (f as unknown as { src: string }).src;
    expect(src.startsWith(`${ORIGIN}/f/${TOKEN}?`)).toBe(true);
    const q = query(src);
    expect(q.page_url).toBe("https://customer.example.org/page?utm_source=a&utm_medium=b&utm_campaign=c&utm_term=d&utm_content=e");
    expect(q.referrer).toBe("https://ref.example/");
    expect(q.origin).toBe("https://customer.example.org");
    expect(q.embed).toBe("1");
    expect(q.tag).toBeUndefined();
    expect([q.utm_source, q.utm_medium, q.utm_campaign, q.utm_term, q.utm_content]).toEqual(["a", "b", "c", "d", "e"]);
    expect(q.x).toBeUndefined();
  });
  it("sends the page as its origin and path plus the utm keys only (S6, B3)", () => {
    const p = makePage("?token=secret&email=a%40b.example&utm_source=a");
    p.run(p.addScript(TOKEN));
    const q = query((p.frames()[0] as unknown as { src: string }).src);
    expect(q.page_url).toBe("https://customer.example.org/page?utm_source=a");
    expect(q.token).toBeUndefined();
    const bare = makePage();
    bare.run(bare.addScript(TOKEN));
    expect(query((bare.frames()[0] as unknown as { src: string }).src).page_url).toBe("https://customer.example.org/page");
  });
  it("sends the referrer as its origin and path, with no user part, query or fragment", () => {
    const p = makePage("", "https://user:pw@ref.example:8443/a/b?q=secret#h");
    p.run(p.addScript(TOKEN));
    expect(query((p.frames()[0] as unknown as { src: string }).src).referrer).toBe("https://ref.example:8443/a/b");
    const other = makePage("", "android-app://com.example/x");
    other.run(other.addScript(TOKEN));
    expect(query((other.frames()[0] as unknown as { src: string }).src).referrer).toBeUndefined();
  });
  it("passes data-tag as tag, and drops a bad one", () => {
    const ok = makePage();
    ok.run(ok.addScript("demo_form_x", { "data-tag": "poster_1" }));
    expect(query((ok.frames()[0] as unknown as { src: string }).src).tag).toBe("poster_1");
    const bad = makePage();
    bad.run(bad.addScript("demo_form_x", { "data-tag": "a b&c" }));
    expect(query((bad.frames()[0] as unknown as { src: string }).src).tag).toBeUndefined();
  });
  it("gives the iframe a title when the script names none", () => {
    const p = makePage();
    p.run(p.addScript(TOKEN));
    expect(p.frames()[0].attrs["title"]).toBe("Form");
  });
  it("skips an empty tag and an empty referrer", () => {
    const p = makePage("?utm_source=&utm_medium=m");
    p.run(p.addScript(TOKEN));
    const q = query((p.frames()[0] as unknown as { src: string }).src);
    expect(q.utm_source).toBeUndefined();
    expect(q.utm_medium).toBe("m");
    expect(q.referrer).toBeUndefined();
  });
  it("cuts a value at 500 chars and encodes it", () => {
    const p = makePage("?utm_source=" + "a".repeat(900) + "&utm_term=a%26b%20c");
    p.run(p.addScript(TOKEN));
    const q = query((p.frames()[0] as unknown as { src: string }).src);
    expect(q.utm_source).toHaveLength(500);
    expect(q.utm_term).toBe("a&b c");
  });
  it("sets width, border, display, first height, title and marker", () => {
    const p = makePage();
    p.run(p.addScript(TOKEN, { "data-title": "<b>Hi</b>" }));
    const [f] = p.frames();
    expect(f.style.cssText).toBe("width:100%;border:0;display:block;height:420px");
    expect(f.attrs["title"]).toBe("<b>Hi</b>");
    expect(f.attrs["loading"]).toBe("lazy");
    expect(f.attrs["data-form-frame"]).toBe(TOKEN);
  });
  it("places the iframe right after the script", () => {
    const p = makePage();
    const s = p.addScript(TOKEN);
    p.run(s);
    const kids = s.parentNode!.children;
    expect(kids[kids.indexOf(s) + 1].tag).toBe("iframe");
  });
  it("uses a valid data-page-path and ignores a bad one", () => {
    const ok = makePage();
    ok.run(ok.addScript(TOKEN, { "data-page-path": "/forms/v2" }));
    expect((ok.frames()[0] as unknown as { src: string }).src.startsWith(`${ORIGIN}/forms/v2/${TOKEN}`)).toBe(true);
    const bad = makePage();
    bad.run(bad.addScript(TOKEN, { "data-page-path": "//evil.example" }));
    expect((bad.frames()[0] as unknown as { src: string }).src.startsWith(`${ORIGIN}/f/${TOKEN}`)).toBe(true);
  });
  it("takes the origin from its own src", () => {
    const p = makePage();
    p.run(p.addScript(TOKEN, {}, "http://localhost:4001/embed/form.js"));
    expect((p.frames()[0] as unknown as { src: string }).src.startsWith(`http://localhost:4001/f/${TOKEN}`)).toBe(true);
  });
  it("finds the last script with data-form when currentScript is null (late add)", () => {
    const p = makePage();
    p.addScript(null);
    const s = p.addScript(TOKEN);
    p.run(s, false);
    expect(p.frames()).toHaveLength(1);
  });
});

describe("form.js token check", () => {
  it.each([null, "", "short", "has space123", "a/b/c/d/e/f/g", "x".repeat(65)])("does nothing for %j", (t) => {
    const p = makePage();
    p.run(p.addScript(t));
    expect(p.frames()).toHaveLength(0);
    expect(p.listeners.message).toBeUndefined();
  });
});

describe("form.js messages", () => {
  function setup() {
    const p = makePage();
    p.run(p.addScript(TOKEN));
    const f = p.frames()[0];
    return { p, f, h: () => f.style.height };
  }
  it("applies a resize from the right origin and window", () => {
    const { p, f, h } = setup();
    p.post({ type: "form:resize", token: TOKEN, height: 900 }, ORIGIN, f.contentWindow);
    expect(h()).toBe("900px");
  });
  it("ignores another origin", () => {
    const { p, f, h } = setup();
    p.post({ type: "form:resize", token: TOKEN, height: 900 }, "https://evil.example.com", f.contentWindow);
    expect(h()).toBe("420px");
  });
  it("ignores another source window", () => {
    const { p, h } = setup();
    p.post({ type: "form:resize", token: TOKEN, height: 900 }, ORIGIN, {});
    expect(h()).toBe("420px");
  });
  it("ignores another token", () => {
    const { p, f, h } = setup();
    p.post({ type: "form:resize", token: "other_token_1", height: 900 }, ORIGIN, f.contentWindow);
    expect(h()).toBe("420px");
  });
  it.each([null, "str", 5, undefined])("ignores data %j", (d) => {
    const { p, f, h } = setup();
    p.post(d, ORIGIN, f.contentWindow);
    expect(h()).toBe("420px");
  });
  it.each([NaN, Infinity, -Infinity, "900", null, undefined, {}])("ignores height %j", (height) => {
    const { p, f, h } = setup();
    p.post({ type: "form:resize", token: TOKEN, height }, ORIGIN, f.contentWindow);
    expect(h()).toBe("420px");
  });
  it("clamps the height", () => {
    const { p, f, h } = setup();
    for (const [input, out] of [[-5, "120px"], [0, "120px"], [1e9, "6000px"], [119, "120px"], [6001, "6000px"], [333.5, "333.5px"]] as const) {
      p.post({ type: "form:resize", token: TOKEN, height: input }, ORIGIN, f.contentWindow);
      expect(h()).toBe(out);
    }
  });
  it("fires form:done on window", () => {
    const { p, f } = setup();
    p.post({ type: "form:done", token: TOKEN }, ORIGIN, f.contentWindow);
    expect(p.fired).toEqual([{ type: "form:done", detail: { token: TOKEN } }]);
  });
  it("does not fire form:done from a foreign origin or an unknown type", () => {
    const { p, f } = setup();
    p.post({ type: "form:done", token: TOKEN }, "https://evil.example.com", f.contentWindow);
    p.post({ type: "form:other", token: TOKEN }, ORIGIN, f.contentWindow);
    expect(p.fired).toEqual([]);
  });
});

describe("form.js several forms", () => {
  it("serves two forms on one page and keeps messages apart", () => {
    const p = makePage();
    const t2 = "tok_secondXYZ";
    p.run(p.addScript(TOKEN));
    p.run(p.addScript(t2));
    const [f1, f2] = p.frames();
    expect(p.frames()).toHaveLength(2);
    p.post({ type: "form:resize", token: t2, height: 700 }, ORIGIN, f2.contentWindow);
    expect(f2.style.height).toBe("700px");
    expect(f1.style.height).toBe("420px");
    p.post({ type: "form:resize", token: t2, height: 800 }, ORIGIN, f1.contentWindow);
    expect(f2.style.height).toBe("700px");
    expect(f1.style.height).toBe("420px");
  });
  it("adds no second iframe for the same token", () => {
    const p = makePage();
    p.run(p.addScript(TOKEN));
    p.run(p.addScript(TOKEN));
    expect(p.frames()).toHaveLength(1);
  });
});

describe("form.js never throws on a bad value", () => {
  const src = (p: ReturnType<typeof makePage>) => (p.frames()[0] as unknown as { src: string }).src;
  it("cuts on a code point boundary (the crafted utm link)", () => {
    const p = makePage("?utm_source=" + "a".repeat(499) + "%F0%9F%98%80");
    p.run(p.addScript(TOKEN));
    expect(p.frames()).toHaveLength(1);
    expect(query(src(p)).utm_source).toBe("a".repeat(499));
  });
  it("skips a lone surrogate in page and ref and still builds the iframe", () => {
    const p = makePage("?utm_medium=m", "https://ref.example/\uD83D");
    p.run(p.addScript(TOKEN));
    expect(p.frames()).toHaveLength(1);
    const q = query(src(p));
    expect(q.referrer).toBe("https://ref.example/%EF%BF%BD");
    expect(q.utm_medium).toBe("m");
    const p2 = makePage("?utm_medium=m");
    p2.setPath("/\uD83D\uD83D");
    p2.run(p2.addScript(TOKEN));
    expect(p2.frames()).toHaveLength(1);
    expect(query(src(p2)).utm_medium).toBe("m");
  });
});

describe("form.js stays inert without a usable origin", () => {
  it.each([
    ["inline", ""],
    ["data", "data:text/javascript,1"],
    ["blob", "blob:https://x.example/abc"],
    ["ftp", "ftp://x.example/a.js"],
    ["no host", "https:///a.js"],
    ["page url (empty src resolved)", "javascript:void(0)"],
  ])("%s", (_n, srcUrl) => {
    const p = makePage();
    const s = p.addScript(TOKEN, {}, srcUrl);
    p.run(s);
    expect(p.frames()).toHaveLength(0);
    expect(p.listeners.message).toBeUndefined();
  });
  it("inert when src is missing", () => {
    const p = makePage();
    const s = p.addScript(TOKEN);
    delete (s as { src?: string }).src;
    p.run(s);
    expect(p.frames()).toHaveLength(0);
  });
});

describe("form.js fallback script choice", () => {
  it("each async run picks its own unmarked script", () => {
    const p = makePage();
    const s1 = p.addScript(TOKEN);
    p.run(s1, false);
    const s2 = p.addScript("tok_secondXYZ");
    p.run(s2, false);
    expect(p.frames().map((f) => f.attrs["data-form-frame"])).toEqual([TOKEN, "tok_secondXYZ"]);
  });
  it("two scripts in the page, two async runs: each picks its own", () => {
    const p = makePage();
    p.addScript(TOKEN);
    const s2 = p.addScript("tok_secondXYZ");
    p.run(s2, false);
    p.run(s2, false);
    expect(p.frames().map((f) => f.attrs["data-form-frame"]).sort()).toEqual(["tok_secondXYZ", TOKEN].sort());
  });
  it("marks the script processed", () => {
    const p = makePage();
    const s = p.addScript(TOKEN);
    p.run(s, false);
    expect(s.attrs["data-form-frame"]).toBeTruthy();
  });
});

describe("form.js against the first one", () => {
  it("is its source, made small", () => {
    // `node scripts/build-embed.mjs` writes it, with these options.
    const source = readFileSync(resolve(__dirname, "../../../../../embed/form.js"), "utf-8");
    expect(SRC).toBe(transformSync(source, { minify: true, target: "es2017", charset: "ascii", legalComments: "none" }).code);
  });

  const LINES: [string, string | null, Record<string, string>, string, string, string][] = [
    ["a plain line", TOKEN, {}, "", "", `${ORIGIN}/f/embed.js`],
    ["every part", TOKEN, { "data-tag": "poster", "data-title": "A & B", "data-page-path": "/x/y" }, "?utm_source=a%20b&utm_medium=&utm_content=%F0%9F%98%80&q=1", "https://user:pw@ref.example:8443/a?b=1#c", `${ORIGIN}/f/embed.js`],
    ["bad parts", TOKEN, { "data-tag": "A B", "data-page-path": "//e" }, "?utm_term=" + "a".repeat(499) + "%F0%9F%98%80", "android-app://x/y", "http://localhost:4001/embed/form.js?v=2"],
    ["a wrong way to show", TOKEN, { "data-show": "popups" }, "", "", `${ORIGIN}/f/embed.js`],
    ["no token", null, {}, "", "", `${ORIGIN}/f/embed.js`],
    ["a bad token", "a b", {}, "", "", `${ORIGIN}/f/embed.js`],
    ["no address", TOKEN, {}, "", "", "javascript:void(0)"],
  ];
  it.each(LINES)("%s: the same page", (_n, token, extra, search, referrer, src) => {
    const [old, now] = [V1, SRC].map((source) => {
      const p = makePage(search, referrer);
      for (const current of [true, false]) p.run(p.addScript(token, extra, src), current, source);
      p.run(p.addScript("tok_secondXYZ", extra, src), true, source);
      const frame = p.frames()[0];
      const origin = new URL(src).origin;
      if (frame) {
        for (const height of [1, 900, 1e9, NaN, "9"]) p.post({ type: "form:resize", token, height }, origin, frame.contentWindow);
        for (const m of [null, 5, "x", { type: "form:done", token }, { type: "form:close", token }, { type: "form:done", token: "other" }]) p.post(m, origin, frame.contentWindow);
      }
      return { page: p.body.children.map((c) => [c.tag, c.attrs, c.style.cssText, c.style.height, c.src]), fired: p.fired, listens: p.listeners.message?.length };
    });
    expect(now).toEqual(old);
  });
});

// ── The popup and the side tab (WF-3e, task 6094) ──
//
// `e2e/crm-form-popup.spec.ts` proves them in a real browser, with a strict CSP.

type Pop = FakeEl & { kids: Pop[]; textContent?: string; onclick?: () => void; offsetWidth?: number; open?: number; focused?: boolean; shadowRoot?: Pop };

function makePopPage(dialog = true) {
  const p = makePage();
  const made = p.doc.createElement;
  const full = (tag: string): Pop => {
    const el = made(tag) as Pop;
    el.kids = [];
    Object.assign(el, {
      append: (...all: Pop[]) => all.forEach((k) => { k.parentNode = el; el.kids.push(k); }),
      attachShadow: () => (el.shadowRoot = full("shadow")),
      focus: () => { el.focused = true; },
      showModal: () => { el.open = (el.open ?? 0) + 1; size(el, 900); },
      close: () => { if (el.open) { el.open = 0; size(el, 0); } },
    });
    if (tag === "iframe") el.src = "";
    return el;
  };
  p.doc.createElement = full;
  const style = { overflow: "scroll", set: [] as string[], setProperty(k: string, v: string, how: string) { style.set.push(`${k}:${v}:${how}`); style.overflow = v; } };
  const body = p.body as unknown as { append: (n: FakeEl) => void };
  body.append = (n) => p.body.insertBefore(n, null);
  Object.assign(p.doc, { documentElement: { style }, body: p.body, head: makeEl("head") });
  if (dialog) Object.assign(p.win, { HTMLDialogElement: class {} });
  // A browser tells the size of the dialog: 0 when it is shut, or out of the page.
  const sized: [Pop, () => void][] = [];
  vi.stubGlobal("ResizeObserver", class { constructor(private tell: () => void) {} observe(el: Pop) { sized.push([el, this.tell]); } });
  const size = (el: Pop, width: number) => { el.offsetWidth = width; sized.forEach(([of, tell]) => of === el && tell()); };
  const boxes = () => p.body.children.filter((c) => c.tag.startsWith("form-")) as Pop[];
  const parts = (n = 0) => {
    const [button, dialogEl] = boxes()[n].shadowRoot!.kids;
    return { button, dialog: dialogEl, close: dialogEl.kids[0], frame: dialogEl.kids[1] };
  };
  return { ...p, style, boxes, parts, size };
}

describe("form.js popup and side tab", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("loads nothing and opens nothing before a click, and locks the page while it is open", () => {
    const p = makePopPage();
    p.run(p.addScript(TOKEN, { "data-show": "popup", "data-title": "<b>Ask us</b>" }));
    const { button, dialog, close, frame } = p.parts();
    expect(p.frames()).toHaveLength(0);
    expect([frame.src, dialog.open]).toEqual(["", undefined]);
    expect(button.textContent).toBe("<b>Ask us</b>");
    expect([dialog.attrs["aria-label"], button.attrs["aria-haspopup"], close.attrs["aria-label"], frame.attrs.title]).toEqual(["<b>Ask us</b>", "dialog", "Close", "<b>Ask us</b>"]);
    button.onclick!();
    expect([dialog.open, button.focused]).toEqual([1, true]);
    expect(p.style.set).toEqual(["overflow:hidden:important"]);
    const src = frame.src!;
    expect(query(src)).toMatchObject({ embed: "1", popup: "1", origin: "https://customer.example.org" });
    close.onclick!();
    expect([dialog.open, p.style.overflow]).toEqual([0, "scroll"]);
    button.onclick!();
    expect(frame.src).toBe(src);
  });
  it("closes for an Escape of its own form only, and stays after an answer", () => {
    const p = makePopPage();
    p.run(p.addScript(TOKEN, { "data-show": "tab" }));
    const { button, dialog, frame } = p.parts();
    button.onclick!();
    p.post({ type: "form:done", token: TOKEN }, ORIGIN, frame.contentWindow);
    expect([dialog.open, p.fired.length]).toEqual([1, 1]);
    p.post({ type: "form:close", token: TOKEN }, "https://evil.example.com", frame.contentWindow);
    p.post({ type: "form:close", token: TOKEN }, ORIGIN, {});
    p.post({ type: "form:close", token: "other_token_1" }, ORIGIN, frame.contentWindow);
    expect(dialog.open).toBe(1);
    p.post({ type: "form:resize", token: TOKEN, height: 700 }, ORIGIN, frame.contentWindow);
    expect(frame.style.height).toBe("700px");
    p.post({ type: "form:close", token: TOKEN }, ORIGIN, frame.contentWindow);
    expect(dialog.open).toBe(0);
  });
  it("frees the scroll when a router takes the dialog away, and closes on Back", () => {
    const p = makePopPage();
    p.run(p.addScript(TOKEN, { "data-show": "popup" }));
    const { button, dialog } = p.parts();
    button.onclick!();
    expect(p.style.overflow).toBe("hidden");
    p.size(dialog, 500); // A phone turns.
    p.size(dialog, 0);
    expect(p.style.overflow).toBe("scroll");
    button.onclick!();
    p.listeners.popstate.forEach((l) => l({}));
    expect([dialog.open, p.style.overflow]).toEqual([0, "scroll"]);
    const inline = makePage();
    inline.run(inline.addScript(TOKEN));
    expect(inline.listeners.popstate).toBeUndefined();
  });
  it("puts the popup where the line stands, and each tab at the side under the one before", () => {
    const p = makePopPage();
    const s = p.addScript(TOKEN, { "data-show": "popup" });
    p.run(s);
    p.run(p.addScript(TOKEN, { "data-show": "tab" }));
    p.run(p.addScript("tok_secondXYZ", { "data-show": "tab", "data-color": "#8a3b1f", "data-ink": "#fff" }));
    expect(p.body.children[1].tag).toBe("form-popup");
    expect(p.boxes().map((b) => [b.tag, b.style.cssText])).toEqual(["form-popup", "form-tab", "form-tab"].map((t) => [t, "all:initial!important"]));
    const css = p.boxes().map((_, n) => p.parts(n).button.style.cssText);
    expect(css[0]).not.toContain("fixed");
    expect([css[1], css[2]].map((c) => /top:(\d+vh)/.exec(c)?.[1])).toEqual(["25vh", "50vh"]);
    expect(css[0]).toContain("background:#222;color:#fff");
    expect(css[2]).toContain("background:#8a3b1f;color:#fff");
  });
  it("draws one button for a form, beside its inline form", () => {
    const p = makePopPage();
    for (const show of ["popup", "popup", "inline"]) p.run(p.addScript(TOKEN, { "data-show": show }));
    expect([p.boxes().length, p.frames().length]).toEqual([1, 1]);
  });
  it("shows the form in the page when the browser has no dialog", () => {
    const p = makePopPage(false);
    p.run(p.addScript(TOKEN, { "data-show": "tab" }));
    expect([p.boxes().length, p.frames().length]).toEqual([0, 1]);
    expect(query(p.frames()[0].src!).popup).toBeUndefined();
  });
  it("shows a popup of the head in the body", () => {
    const p = makePopPage();
    const s = p.addScript(TOKEN, { "data-show": "popup" });
    s.parentNode = (p.doc as unknown as { head: FakeEl }).head;
    p.run(s);
    expect(p.boxes()).toHaveLength(1);
  });
  it("writes no markup, so a strict style rule of a page stops nothing", () => {
    expect(SRC).not.toMatch(/style=|<style|insertAdjacent|outerHTML|srcdoc/i);
  });
});
