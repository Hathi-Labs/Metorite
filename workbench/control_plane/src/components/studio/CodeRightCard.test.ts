/**
 * J7-UI fence: the card "Who can write code".
 *
 * The suite runs in `node` with no DOM. Two ways in. `CodeRightView` draws
 * each state to markup. `CodeRightCard` runs with a small hook store (below),
 * so a test can read its props, press its handlers and see what it shows
 * while a call is still open.
 *
 * Mutation (d): draw the controls for a refusal (drop the `refused` branch of
 * `Body`). "a 403 and a 404 draw no control" turns red.
 * Mutation (e): set the list before the call ends (an optimistic `setLoad`
 * in `remove` or `add`). "shows the old list until the server answers" turns red.
 *
 * Focus: the stub `document` records each `focus()` by element id. Drop the
 * focus effect, or the focus of one act, and "the focus comes back" turns red.
 * Touch: drop `TOUCH` from a control and "each control is a touch target" turns
 * red. Invalid: drop `aria-invalid` or `data-refused` and "draws the words
 * under the add field" turns red.
 *
 * Task 5540: the add field is the shared `SearchPicker`. Draw a raw input
 * again, and "draws the add field as the shared people-and-group picker"
 * turns red.
 *
 * D258: draw the list for `restricted: false`, and "draws Everyone who can use
 * AI Studio" turns red. Open code with no dialog, and "Allow everyone asks
 * first" turns red.
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// ── a small hook store, so the card runs without a DOM ─────────────────────
const hooks: { slots: unknown[]; i: number; effects: (() => unknown)[] } = { slots: [], i: 0, effects: [] };
vi.mock("react", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react")>();
  const useState = (init: unknown) => {
    const at = hooks.i++;
    if (!(at in hooks.slots)) hooks.slots[at] = typeof init === "function" ? (init as () => unknown)() : init;
    const set = (v: unknown) => {
      hooks.slots[at] = typeof v === "function" ? (v as (p: unknown) => unknown)(hooks.slots[at]) : v;
    };
    return [hooks.slots[at], set];
  };
  const useRef = (init: unknown) => {
    const at = hooks.i++;
    if (!(at in hooks.slots)) hooks.slots[at] = { current: init };
    return hooks.slots[at];
  };
  // As React does: an effect runs again only when one of its deps changed.
  const useEffect = (fn: () => unknown, deps?: unknown[]) => {
    const at = hooks.i++;
    const before = hooks.slots[at] as unknown[] | undefined;
    hooks.slots[at] = deps;
    if (!before || !deps || deps.some((d, i) => !Object.is(d, before[i]))) hooks.effects.push(fn);
  };
  return { ...actual, default: { ...actual, useState, useRef, useEffect }, useState, useRef, useEffect };
});

const { default: CodeRightCard, CodeRightView } = await import("./CodeRightCard");
type Props = import("./CodeRightCard").CodeRightViewProps;
type Load = import("./CodeRightCard").CodeRightLoad;
import {
  SEARCH_FAILED_HINT,
  EMPTY_LIST,
  EMPTY_RESTRICTED,
  INTRO_LIST,
  INTRO_OPEN,
  OPEN_AGAIN_LABEL,
  OPEN_LABEL,
  RESTRICT_LABEL,
  NO_RIGHT,
  NOT_AVAILABLE,
  UNREADABLE_READ,
  type CodeSetting,
} from "@/lib/studio/codeRightModel";

const SETTING: CodeSetting = {
  writers: ["ada@x.io", "group:design"], paused: false, paused_at: null, paused_by: null,
  updated_by: "boss@x.io", updated_at: "2026-12-01T10:00:00+00:00",
};
const noop = () => {};
const view = (over: Partial<Props> = {}): string =>
  renderToStaticMarkup(createElement(CodeRightView, {
    load: { kind: "ready", setting: SETTING }, busy: false, search: async () => [], fieldError: null, failure: null,
    notice: null, onPick: noop, onRemove: noop, onRestrict: noop, onOpenAll: noop, onToggle: noop,
    onRetry: noop, ...over,
  }));
const asLoad = (setting: CodeSetting): Load => ({ kind: "ready", setting });

describe("the card draws each state", () => {
  it("draws the title and the list, each row with a Remove button named for its writer", () => {
    const html = view();
    expect(html).toContain("Who can write code");
    expect(html).toContain("ada@x.io");
    expect(html).toContain(">design<");
    expect(html).toContain('aria-label="Remove ada@x.io"');
    expect(html).toContain('aria-label="Remove group:design"');
    expect(html.match(/>Remove</g)).toHaveLength(2);
  });
  it("draws the add field as the shared people-and-group picker, with a label", () => {
    const html = view();
    expect(html).toMatch(/<label[^>]*for="code-right-writer"[^>]*>Add a person or a group</);
    const input = html.match(/<input[^>]*>/)?.[0] ?? "";
    expect(input).toContain('id="code-right-writer"');
    expect(input).toContain('role="combobox"');
    expect(input).toContain('aria-autocomplete="list"');
    expect(input).toContain('placeholder="Search people and groups, or type an email"');
    // A pick adds at once, so the field has no form and no Add button.
    expect(html).not.toMatch(/<form/);
    expect(html).not.toMatch(/>Add<\/button>/);
  });
  it("says code is on, and labels the switch with the act", () => {
    const html = view();
    expect(html).toContain("Code is on for the people below.");
    expect(html).toContain("Pause code for everyone");
    expect(html).not.toContain("Resume code");
  });
  it("draws the paused state in words, with a Resume button, and keeps the list", () => {
    const html = view({ load: asLoad({ ...SETTING, paused: true, paused_at: "2026-12-01T10:00:00+00:00", paused_by: "boss@x.io" }) });
    expect(html).toMatch(/Code is paused since [^<]*2026[^<]* by boss@x\.io\./);
    expect(html).toContain("Resume code");
    expect(html).not.toContain("Pause code for everyone");
    expect(html).toContain("ada@x.io");
  });
  it("names the last change", () => {
    expect(view()).toMatch(/Last changed by boss@x\.io at [^<]*2026/);
  });
  it("draws the empty list with its words, says code is off, and keeps the picker", () => {
    const html = view({ load: asLoad({ ...SETTING, writers: [] }) });
    expect(html).toContain(EMPTY_LIST);
    expect(html).toContain("code is off for every member");
    expect(html).not.toContain(">Remove<");
    expect(html).toContain("Add a person or a group");
    expect(html).toMatch(/<input[^>]*role="combobox"/);
    expect(html).not.toContain(OPEN_LABEL);
    expect(html).not.toContain(OPEN_AGAIN_LABEL);
    // The switch line never says that code is on for the people of an empty list.
    expect(html).not.toContain("Code is on for the people below.");
    expect(html).toContain("Code is off for every member, because the list is empty.");
  });
  it("says when the search failed, and links the words to the field", () => {
    const html = view({ searchFailed: true });
    expect(html).toContain(SEARCH_FAILED_HINT.replace("<", "&lt;").replace(">", "&gt;"));
    expect(html).toMatch(/<input[^>]*aria-describedby="code-right-search-note"/);
    expect(view()).not.toContain("The search of people and groups failed");
  });
  it("with no restricted key, draws the card as before the flag", () => {
    const html = view();
    expect(html).toContain(INTRO_LIST);
    expect(html).not.toContain(OPEN_LABEL);
    expect(html).not.toContain(RESTRICT_LABEL);
    expect(html).not.toContain(OPEN_AGAIN_LABEL);
  });
  it("draws Everyone who can use AI Studio for restricted false, with no list and no picker", () => {
    const html = view({ load: asLoad({ ...SETTING, writers: [], restricted: false }) });
    expect(html).toContain(OPEN_LABEL);
    expect(html).toContain(INTRO_OPEN);
    expect(html).not.toContain(INTRO_LIST);
    expect(html).toContain("Code is on for everyone who can use AI Studio.");
    expect(html).not.toContain("Code is on for the people below.");
    expect(html).not.toContain(EMPTY_LIST);
    expect(html).not.toContain("Nobody can write code");
    expect(html).not.toMatch(/<input/);
    expect(html).toMatch(new RegExp(`<button[^>]*id="code-right-restrict"[^>]*>(?:(?!</button>)[\\s\\S])*${RESTRICT_LABEL}`));
    const restrict = html.match(/<button[^>]*id="code-right-restrict"[^>]*>/)?.[0] ?? "";
    expect(restrict).toMatch(/max-sm:min-h-11/);
    expect(restrict).toMatch(/pointer-coarse:min-h-11/);
    expect(view({ busy: true, load: asLoad({ ...SETTING, restricted: false }) }))
      .toMatch(/<button[^>]*id="code-right-restrict"[^>]*disabled=""|<button[^>]*disabled=""[^>]*id="code-right-restrict"/);
    expect(html).not.toContain(OPEN_AGAIN_LABEL);
    // The pause switch stays.
    expect(html).toContain("Pause code for everyone");
  });
  it("in the open state, says that a kept list counts again later", () => {
    const html = view({ load: asLoad({ ...SETTING, restricted: false }) });
    expect(html).toContain("The list of 2 named people and groups is kept.");
    expect(html).not.toContain('aria-label="Remove ada@x.io"');
  });
  it("draws the list, the picker and Allow everyone again for restricted true", () => {
    const html = view({ load: asLoad({ ...SETTING, restricted: true }) });
    expect(html).toContain(INTRO_LIST);
    expect(html).toContain("Code is on for the people below.");
    expect(html).toContain('aria-label="Remove ada@x.io"');
    expect(html).toMatch(/<input[^>]*role="combobox"/);
    expect(html).toMatch(new RegExp(`<button[^>]*max-sm:min-h-11[^>]*>(?:(?!</button>)[\\s\\S])*${OPEN_AGAIN_LABEL}`));
    expect(html).not.toContain(OPEN_LABEL);
  });
  it("a restricted empty list says that nobody can write code", () => {
    const html = view({ load: asLoad({ ...SETTING, writers: [], restricted: true }) });
    expect(html).toContain(EMPTY_RESTRICTED);
    expect(html).toContain("Code is off for every member, because the list is empty.");
    expect(html).toContain(OPEN_AGAIN_LABEL);
    expect(html).toMatch(/<input[^>]*role="combobox"/);
  });
  it("in a paused open org, the switch line names the pause and Resume stays", () => {
    const html = view({ load: asLoad({ ...SETTING, restricted: false, paused: true, paused_at: "2026-12-01T10:00:00+00:00", paused_by: "boss@x.io" }) });
    expect(html).toMatch(/Code is paused since/);
    expect(html).toContain("Resume code");
    expect(html).toContain(OPEN_LABEL);
  });
  it("draws the words under the add field and links them to it", () => {
    const html = view({ fieldError: "That writer is on the list already." });
    expect(html).toContain("That writer is on the list already.");
    expect(html).toMatch(/<input[^>]*aria-invalid="true"/);
    expect(html).toMatch(/<input[^>]*data-refused="true"/);
    expect(html).toMatch(/aria-describedby="code-right-writer-error"/);
    expect(html).toMatch(/id="code-right-writer-error"[^>]*role="alert"|role="alert"[^>]*id="code-right-writer-error"/);
  });
  it("a field with no error does not look invalid", () => {
    const input = view().match(/<input[^>]*>/)?.[0] ?? "";
    expect(input).not.toContain("aria-invalid");
    expect(input).not.toContain("aria-describedby");
    expect(input).not.toContain("data-refused");
  });
  it("each control is a touch target on a phone", () => {
    const ready = view();
    const error = view({ load: { kind: "error", words: UNREADABLE_READ } });
    const controls = [...(ready.match(/<(?:button|input)[^>]*>/g) ?? []), ...(error.match(/<button[^>]*>/g) ?? [])];
    // The switch, two Remove, the field and Try again.
    expect(controls).toHaveLength(5);
    for (const c of controls) {
      expect(c, c).toMatch(/max-sm:min-h-11/);
      expect(c, c).toMatch(/pointer-coarse:min-h-11/);
    }
  });
  it("draws the ids that the focus goes to", () => {
    expect(view()).toMatch(/<button[^>]*id="code-right-toggle"/);
    expect(view()).toMatch(/<input[^>]*id="code-right-writer"/);
    expect(view({ load: { kind: "error", words: UNREADABLE_READ } })).toMatch(/<button[^>]*id="code-right-retry"/);
  });
  it("draws a failure that is not about the field, and a notice", () => {
    const html = view({ failure: "The server did not answer.", notice: "Saved." });
    expect(html).toContain("The server did not answer.");
    expect(html).toContain("Saved.");
  });
  it("draws a loading line", () => {
    const html = view({ load: { kind: "loading" } });
    expect(html).toContain("Loading who can write code");
    expect(html).not.toContain("<input");
  });
  it("draws a retry button for a read that failed, and nothing else to press", () => {
    const html = view({ load: { kind: "error", words: UNREADABLE_READ } });
    expect(html).toContain(UNREADABLE_READ);
    expect(html.match(/<button/g)).toHaveLength(1);
    expect(html).toContain("Try again");
    expect(html).not.toContain("<input");
  });
  it("a 403 and a 404 draw no control", () => {
    for (const words of [NO_RIGHT, NOT_AVAILABLE]) {
      const html = view({ load: { kind: "refused", words } });
      expect(html).toContain(words);
      expect(html).not.toContain("<button");
      expect(html).not.toContain("<input");
      expect(html).not.toContain("<form");
      expect(html).not.toContain("ada@x.io");
    }
  });
  it("busy turns each button and the field off", () => {
    const html = view({ busy: true });
    const buttons = html.match(/<button[^>]*>/g) ?? [];
    expect(buttons.length).toBe(3);
    for (const b of buttons) expect(b, b).toContain('disabled=""');
    expect(html.match(/<input[^>]*>/)?.[0]).toContain('disabled=""');
  });
  it("at rest each button is on", () => {
    for (const b of view().match(/<button[^>]*>/g) ?? []) expect(b, b).not.toContain('disabled=""');
  });
  it("long writers wrap and a row wraps at 390 px", () => {
    const html = view({ load: asLoad({ ...SETTING, writers: ["a".repeat(60) + "@example.com"] }) });
    expect(html).toContain("break-words");
    expect(html).toContain("flex-wrap");
  });
});

// ── the card, with its calls ────────────────────────────────────────────────
type Pending = { resolve: (status: number, body: unknown) => void };
let calls: { url: string; init?: RequestInit }[] = [];
let pending: Pending[] = [];

function stubServer() {
  calls = [];
  pending = [];
  vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
    calls.push({ url, init });
    return new Promise<Response>((res) => {
      pending.push({ resolve: (status, body) => res(new Response(JSON.stringify(body), { status })) });
    });
  }));
}
const tick = () => new Promise((r) => setTimeout(r, 0));
function render(): Props {
  hooks.i = 0;
  hooks.effects = [];
  const el = (CodeRightCard as unknown as () => { props: Props })();
  return el.props;
}
/** Mount: render, run the effects, answer the first read with `first`. */
async function mount(first: { status: number; body: unknown }): Promise<Props> {
  hooks.slots = [];
  render();
  for (const e of hooks.effects) e();
  pending.shift()!.resolve(first.status, first.body);
  await tick();
  return render();
}
const writersOf = (p: Props) => (p.load.kind === "ready" ? p.load.setting.writers : null);

// ── the focus ───────────────────────────────────────────────────────────────
let focused: string[] = [];
const FIELD = "code-right-writer";
const TOGGLE = "code-right-toggle";
const RETRY = "code-right-retry";
/** One commit: render, then run the effects whose deps changed. */
function commit(): Props {
  const p = render();
  for (const e of hooks.effects) e();
  return p;
}

beforeEach(() => {
  stubServer();
  focused = [];
  vi.stubGlobal("document", { getElementById: (id: string) => ({ focus: () => focused.push(id) }) });
});
afterEach(() => vi.unstubAllGlobals());

describe("the card, with its calls", () => {
  it("loads, then shows the server list", async () => {
    hooks.slots = [];
    const first = render();
    expect(first.load.kind).toBe("loading");
    for (const e of hooks.effects) e();
    expect(calls[0].url).toBe("/api/studio/settings/code");
    pending.shift()!.resolve(200, SETTING);
    await tick();
    expect(writersOf(render())).toEqual(["ada@x.io", "group:design"]);
  });
  it("a 503 on the read shows plain words and a retry that reads again", async () => {
    const p = await mount({ status: 503, body: { detail: { code: "setting_unreadable", message: "RAW" } } });
    expect(p.load).toEqual({ kind: "error", words: UNREADABLE_READ });
    p.onRetry();
    expect(render().load.kind).toBe("loading");
    for (const e of hooks.effects) e();
    expect(calls).toHaveLength(2);
  });
  it("a 403 and a 404 on the read leave words and no controls", async () => {
    let p = await mount({ status: 403, body: { detail: { code: "forbidden", message: "x" } } });
    expect(p.load).toEqual({ kind: "refused", words: NO_RIGHT });
    p = await mount({ status: 404, body: { detail: "Not found" } });
    expect(p.load).toEqual({ kind: "refused", words: NOT_AVAILABLE });
  });
  it("an add sends the whole list with If-Match, and shows the server answer, not the list it sent", async () => {
    let p = await mount({ status: 200, body: SETTING });
    p.onPick("  New@X.io ");
    // The call is open. The card still shows the old list, and each button is off.
    p = render();
    expect(writersOf(p)).toEqual(["ada@x.io", "group:design"]);
    expect(p.busy).toBe(true);
    expect(calls[1].init?.method).toBe("PUT");
    expect(JSON.parse(String(calls[1].init?.body))).toEqual({ writers: ["ada@x.io", "group:design", "new@x.io"] });
    expect((calls[1].init?.headers as Record<string, string>)["If-Match"]).toBe(SETTING.updated_at);
    // The server answers with a list that differs from the one that was sent.
    pending.shift()!.resolve(200, { ...SETTING, writers: ["ada@x.io", "new@x.io"], updated_at: "2026-12-01T11:00:00+00:00", changed: true });
    await tick();
    p = render();
    expect(writersOf(p)).toEqual(["ada@x.io", "new@x.io"]);
    expect(p.busy).toBe(false);
    expect(p.notice).toBe("Saved.");
  });
  it("shows the old list until the server answers a remove", async () => {
    let p = await mount({ status: 200, body: SETTING });
    p.onRemove("ada@x.io");
    p = render();
    expect(writersOf(p)).toEqual(["ada@x.io", "group:design"]);
    expect(JSON.parse(String(calls[1].init?.body))).toEqual({ writers: ["group:design"] });
    pending.shift()!.resolve(200, { ...SETTING, writers: ["group:design"], changed: true });
    await tick();
    expect(writersOf(render())).toEqual(["group:design"]);
  });
  it("the next write sends the updated_at of the server answer", async () => {
    let p = await mount({ status: 200, body: SETTING });
    p.onRemove("ada@x.io");
    pending.shift()!.resolve(200, { ...SETTING, writers: ["group:design"], updated_at: "2026-12-01T12:00:00+00:00", changed: true });
    await tick();
    p = render();
    p.onRemove("group:design");
    expect((calls[2].init?.headers as Record<string, string>)["If-Match"]).toBe("2026-12-01T12:00:00+00:00");
  });
  it("a bad writer never calls the server, and says why under the field", async () => {
    let p = await mount({ status: 200, body: SETTING });
    for (const bad of ["org", "nobody", "ADA@x.io", ""]) {
      p.onPick(bad);
      p = render();
      expect(p.fieldError, bad).toBeTruthy();
    }
    expect(calls).toHaveLength(1);
  });
  it("one press at a time: a second add while a call runs sends nothing", async () => {
    const p = await mount({ status: 200, body: SETTING });
    p.onPick("new@x.io");
    p.onPick("new@x.io");
    p.onRemove("ada@x.io");
    p.onRestrict?.();
    p.onToggle();
    expect(calls).toHaveLength(2);
  });
  it("a 412 shows the server message and replaces the list with the current one", async () => {
    let p = await mount({ status: 200, body: SETTING });
    p.onRemove("ada@x.io");
    const current = { ...SETTING, writers: ["zed@x.io"], updated_at: "2026-12-01T13:00:00+00:00" };
    pending.shift()!.resolve(412, { detail: { code: "precondition_failed", message: "Another admin changed the list since you loaded it. Load it again, then make your change.", current } });
    await tick();
    p = render();
    expect(writersOf(p)).toEqual(["zed@x.io"]);
    expect(p.failure).toContain("Another admin changed the list since you loaded it.");
    expect(p.failure).not.toContain("precondition_failed");
    expect(p.busy).toBe(false);
  });
  it("a 422 shows the server message under the field", async () => {
    let p = await mount({ status: 200, body: SETTING });
    p.onPick("new@x.io");
    pending.shift()!.resolve(422, { detail: { code: "bad_subject", message: "A writer is at most 320 characters." } });
    await tick();
    p = render();
    expect(p.fieldError).toBe("A writer is at most 320 characters.");
    expect(p.failure).toBeNull();
  });
  it("a 403 on a write leaves words and no list", async () => {
    let p = await mount({ status: 200, body: SETTING });
    p.onRemove("ada@x.io");
    pending.shift()!.resolve(403, { detail: { code: "forbidden", message: NO_RIGHT } });
    await tick();
    p = render();
    expect(p.load).toEqual({ kind: "refused", words: NO_RIGHT });
  });
  it("a 503 on a write keeps the list and says nothing changed", async () => {
    let p = await mount({ status: 200, body: SETTING });
    p.onRemove("ada@x.io");
    pending.shift()!.resolve(503, { detail: { code: "setting_unreadable", message: "RAW" } });
    await tick();
    p = render();
    expect(writersOf(p)).toEqual(["ada@x.io", "group:design"]);
    expect(p.failure).toContain("Nothing changed");
    expect(p.failure).not.toContain("RAW");
  });
  it("pause and resume call their route, and show the server answer", async () => {
    let p = await mount({ status: 200, body: SETTING });
    p.onToggle();
    expect(calls[1].url).toBe("/api/studio/settings/code/pause");
    expect(calls[1].init?.method).toBe("POST");
    expect(p.load.kind === "ready" && p.load.setting.paused).toBe(false);
    pending.shift()!.resolve(200, { ...SETTING, paused: true, paused_at: "2026-12-01T14:00:00+00:00", paused_by: "boss@x.io", changed: true });
    await tick();
    p = render();
    expect(p.load.kind === "ready" && p.load.setting.paused).toBe(true);
    expect(writersOf(p)).toEqual(["ada@x.io", "group:design"]);
    p.onToggle();
    expect(calls[2].url).toBe("/api/studio/settings/code/resume");
  });
  it("a switch shows no Saved. line, and it clears an older one", async () => {
    let p = await mount({ status: 200, body: SETTING });
    p.onRemove("ada@x.io");
    pending.shift()!.resolve(200, { ...SETTING, writers: ["group:design"], changed: true });
    await tick();
    p = render();
    expect(p.notice).toBe("Saved.");
    p.onToggle();
    pending.shift()!.resolve(200, { ...SETTING, paused: true, changed: true });
    await tick();
    expect(render().notice).toBeNull();
  });
  it("a bad pick clears the Saved. line, and the next good pick clears the error", async () => {
    let p = await mount({ status: 200, body: SETTING });
    p.onRemove("ada@x.io");
    pending.shift()!.resolve(200, { ...SETTING, writers: [], changed: true });
    await tick();
    p = render();
    expect(p.notice).toBe("Saved.");
    p.onPick("n");
    p = render();
    expect(p.notice).toBeNull();
    expect(p.fieldError).toBeTruthy();
    p.onPick("new@x.io");
    expect(render().fieldError).toBeNull();
  });
  it("Restrict sends the list with restricted true and If-Match, at once", async () => {
    let p = await mount({ status: 200, body: { ...SETTING, writers: [], restricted: false } });
    p.onRestrict?.();
    p = render();
    expect(p.busy).toBe(true);
    expect(p.asking).toBe(false);
    expect(calls[1].init?.method).toBe("PUT");
    expect(JSON.parse(String(calls[1].init?.body))).toEqual({ writers: [], restricted: true });
    expect((calls[1].init?.headers as Record<string, string>)["If-Match"]).toBe(SETTING.updated_at);
    pending.shift()!.resolve(200, { ...SETTING, writers: [], restricted: true, changed: true });
    await tick();
    p = render();
    expect(p.load.kind === "ready" && p.load.setting.restricted).toBe(true);
  });
  it("Allow everyone asks first, and sends nothing until the admin says yes", async () => {
    let p = await mount({ status: 200, body: { ...SETTING, restricted: true } });
    p.onOpenAll?.();
    p = render();
    expect(p.asking).toBe(true);
    expect(calls).toHaveLength(1);
    p.onCancelOpen?.();
    p = render();
    expect(p.asking).toBe(false);
    expect(calls).toHaveLength(1);
    p.onOpenAll?.();
    p = render();
    p.onConfirmOpen?.();
    p = render();
    expect(p.asking).toBe(false);
    expect(JSON.parse(String(calls[1].init?.body))).toEqual({ writers: ["ada@x.io", "group:design"], restricted: false });
    pending.shift()!.resolve(200, { ...SETTING, restricted: false, changed: true });
    await tick();
    p = render();
    expect(p.load.kind === "ready" && p.load.setting.restricted).toBe(false);
  });
  it("an add in a restricted org sends no restricted key, so the server keeps it", async () => {
    const p = await mount({ status: 200, body: { ...SETTING, restricted: true } });
    p.onPick("new@x.io");
    expect(JSON.parse(String(calls[1].init?.body))).toEqual({ writers: ["ada@x.io", "group:design", "new@x.io"] });
  });
  it("a failed read of the directory keeps the typed row and says the search failed", async () => {
    let p = await mount({ status: 200, body: SETTING });
    const asked = p.search("new@x.io");
    pending.shift()!.resolve(403, { detail: "Forbidden" });
    expect(await asked).toEqual([{ id: "new@x.io", name: "new@x.io", hint: "Add this email address" }]);
    p = render();
    expect(p.searchFailed).toBe(true);
    // The next read that works clears the words.
    const again = p.search("bo");
    pending.shift()!.resolve(200, { people: [{ subject: "bo@x.io", displayName: "Bo", kind: "person" }], groups: [] });
    await again;
    expect(render().searchFailed).toBe(false);
  });
  it("the search reads the one directory and drops each writer on the list", async () => {
    const p = await mount({ status: 200, body: SETTING });
    const asked = p.search("ad");
    expect(calls[1].url).toBe("/api/chat/directory?q=ad");
    pending.shift()!.resolve(200, {
      people: [
        { subject: "ada@x.io", displayName: "Ada", kind: "person" },
        { subject: "bo@x.io", displayName: "Bo Lee", kind: "person" },
      ],
      groups: [
        { subject: "group:design", displayName: "Design", kind: "group", memberCount: 4 },
        { subject: "group:admins", displayName: "Admins team", kind: "group", memberCount: 1 },
      ],
    });
    expect(await asked).toEqual([
      { id: "bo@x.io", name: "Bo Lee", hint: "bo@x.io" },
      { id: "group:admins", name: "Admins team", hint: "Group, 1 member" },
    ]);
  });
  it("a 412 with no current shows the list of a new read", async () => {
    let p = await mount({ status: 200, body: SETTING });
    p.onRemove("ada@x.io");
    pending.shift()!.resolve(412, { detail: { code: "precondition_failed" } });
    await tick();
    expect(calls).toHaveLength(3);
    expect(render().busy).toBe(true);
    pending.shift()!.resolve(200, { ...SETTING, writers: ["zed@x.io"] });
    await tick();
    p = render();
    expect(writersOf(p)).toEqual(["zed@x.io"]);
    expect(p.failure).toContain("The card now shows the current list.");
  });
  it("a 412 with no current and a failed read keeps the old list and does not call it current", async () => {
    let p = await mount({ status: 200, body: SETTING });
    p.onRemove("ada@x.io");
    pending.shift()!.resolve(412, { detail: { code: "precondition_failed" } });
    await tick();
    pending.shift()!.resolve(503, {});
    await tick();
    p = render();
    expect(writersOf(p)).toEqual(["ada@x.io", "group:design"]);
    expect(p.failure).toBe("Another admin changed the list. Reload the page to see the current list.");
  });
  it("a write that changed nothing says so", async () => {
    let p = await mount({ status: 200, body: SETTING });
    p.onToggle();
    pending.shift()!.resolve(200, { ...SETTING, changed: false });
    await tick();
    p = render();
    expect(p.notice).toMatch(/Nothing changed/);
  });
});

describe("the focus comes back", () => {
  /** Start one act, check that nothing moves while it runs, then answer it. */
  async function act(
    start: (p: Props) => void, status: number, body: unknown, setting: CodeSetting = SETTING,
  ): Promise<Props> {
    const p = await mount({ status: 200, body: setting });
    focused = [];
    start(p);
    commit();
    expect(focused).toEqual([]);
    pending.shift()!.resolve(status, body);
    await tick();
    return commit();
  }

  it("the first load moves no focus", async () => {
    await mount({ status: 200, body: SETTING });
    commit();
    expect(focused).toEqual([]);
  });
  it("after an add that worked, to the field", async () => {
    await act((x) => x.onPick("new@x.io"), 200, { ...SETTING, changed: true });
    expect(focused).toEqual([FIELD]);
  });
  it("after an add that failed, to the field with its error", async () => {
    const body = { detail: { code: "bad_subject", message: "No." } };
    const p = await act((x) => x.onPick("new@x.io"), 422, body);
    expect(focused).toEqual([FIELD]);
    expect(p.fieldError).toBe("No.");
  });
  it("after Restrict, to the field", async () => {
    await act((x) => x.onRestrict?.(), 200, { ...SETTING, restricted: true, changed: true },
      { ...SETTING, restricted: false });
    expect(focused).toEqual([FIELD]);
  });
  it("after Allow everyone, to Restrict to named people", async () => {
    await act((x) => { x.onOpenAll?.(); render().onConfirmOpen?.(); }, 200,
      { ...SETTING, restricted: false, changed: true }, { ...SETTING, restricted: true });
    expect(focused).toEqual(["code-right-restrict"]);
  });
  it("after a bad writer that never left the page, to the field", async () => {
    const p = await mount({ status: 200, body: SETTING });
    p.onPick("nobody");
    expect(focused).toEqual([FIELD]);
    expect(calls).toHaveLength(1);
  });
  it("after a remove, to the add field", async () => {
    await act((x) => x.onRemove("ada@x.io"), 200, { ...SETTING, writers: ["group:design"], changed: true });
    expect(focused).toEqual([FIELD]);
  });
  it("after a remove that failed, to the add field", async () => {
    await act((x) => x.onRemove("ada@x.io"), 503, {});
    expect(focused).toEqual([FIELD]);
  });
  it("after a pause, a resume and a failed pause, to the switch button", async () => {
    await act((x) => x.onToggle(), 200, { ...SETTING, paused: true, changed: true });
    expect(focused).toEqual([TOGGLE]);
    await act((x) => x.onToggle(), 200, { ...SETTING, changed: true }, { ...SETTING, paused: true });
    expect(focused).toEqual([TOGGLE]);
    await act((x) => x.onToggle(), 503, {});
    expect(focused).toEqual([TOGGLE]);
  });
  it("after a 403 on a write, nowhere: no control is left", async () => {
    await act((x) => x.onRemove("ada@x.io"), 403, {});
    expect(focused).toEqual([]);
  });
  it("after a retry that fails again, to Try again", async () => {
    let p = await mount({ status: 503, body: {} });
    commit();
    expect(focused).toEqual([]);
    p.onRetry();
    commit();
    expect(focused).toEqual([]);
    pending.shift()!.resolve(503, {});
    await tick();
    p = commit();
    expect(p.load.kind).toBe("error");
    expect(focused).toEqual([RETRY]);
  });
  it("after a retry that works, to the add field", async () => {
    const p = await mount({ status: 503, body: {} });
    p.onRetry();
    commit();
    pending.shift()!.resolve(200, SETTING);
    await tick();
    commit();
    expect(focused).toEqual([FIELD]);
  });
});

describe("the sources", () => {
  const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf8");
  const card = read("./CodeRightCard.tsx");
  const page = read("../../app/studio/settings/page.tsx");
  it("the card and the page never fetch /api/studio by hand: the one client does", () => {
    for (const src of [card, page]) {
      expect(src).not.toMatch(/\bfetch\(/);
      expect(src).not.toContain("/api/studio");
    }
    expect(card).toContain("@/lib/studio/codeRightApi");
  });
  it("the card never asks the member route", () => {
    expect(card).not.toContain("settings/code/mine");
  });
  it("no hex colour, no px colour, no library icon, no raw palette class", () => {
    for (const src of [card, page]) {
      expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
      expect(src).not.toMatch(/\b(?:rgb|rgba|hsl|hsla)\(/);
      expect(src).not.toMatch(/\[\d+px\]/);
      expect(src).not.toContain("lucide-react");
      expect(src).not.toMatch(/\b(?:bg|text|border)-(?:sky|red|green|blue|slate|gray|zinc|amber|white|black)\b/);
    }
  });
  it("the card uses the shared controls and draws no raw button, input or select", () => {
    expect(card).toContain('@/components/ui/Button');
    // Task 5540: the add field is the ONE search picker, not a second one.
    expect(card).toContain('@/components/ui/SearchPicker');
    // The focus that comes back after a save never opens the list by itself.
    expect(card).toContain("openOnFocus={false}");
    // Opening code to everyone asks in the one dialog (D258).
    expect(card).toContain('@/components/ui/ConfirmDialog');
    expect(card).toContain("fetchDirectory");
    expect(card).not.toMatch(/<button\b/);
    expect(card).not.toMatch(/<input\b/);
    expect(card).not.toMatch(/<select\b/);
  });
  it("the page holds the card under the one app bar, with a way back", () => {
    expect(page).toContain("<AppTopBar");
    expect(page).toContain("<CodeRightCard />");
    expect(page).toContain('href: "/studio"');
    expect(page).toContain("Studio settings");
  });
  it("the Studio home links to the page", () => {
    const home = read("../../app/studio/page.tsx");
    expect(home).toMatch(/href="\/studio\/settings"/);
    expect(home).toContain("Studio settings");
  });
  it("sets no value from the request: the card takes no prop", () => {
    expect(card).toMatch(/export default function CodeRightCard\(\)/);
  });
});
