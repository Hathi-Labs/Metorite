/**
 * The guide runner, one test per state and move (WS-OB GD-4, fence F4,
 * `assistant_guide.md` §9). The vitest environment is node with no DOM, so the
 * store is driven with a fake storage and the rest is pure.
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { guideAct } from "./assistant";
import { assistantFor } from "./GuideHost";
import { GuideCardBody, OWN_PART, bindAnchorClick, bindAnchorValue, bindEscape, pickVisible } from "./GuideSpotlight";
import { bindDialogEscape } from "./guideAnchor";
import {
  ANCHOR_MISSING_NOTE,
  GUIDE_STORAGE_KEY,
  TOUR_CHIP_MAX,
  TOUR_GUIDE_ID,
  createGuideRunner,
  guideFromSearch,
  namesJob,
  nextLabel,
  parseStored,
  queryHeld,
  tourChips,
  withoutGuideParam,
  type GuideSource,
} from "./guide";
import { GENERATED_GUIDES, type Guide } from "./guides.generated";
import { visibleSections } from "@/lib/nav";
import { starrableHeld } from "./presets";

const TOUR: Guide = {
  id: "t.tour",
  app: "t",
  feature: null,
  adminOnly: false,
  title: "Take the tour",
  asks: [],
  steps: [
    { kind: "point", say: "One.", anchor: "home.app-list" },
    { kind: "open", say: "Two.", path: "/projects" },
    { kind: "point", say: "Three.", anchor: "home.ask" },
    { kind: "say", say: "Four." },
  ],
  doTool: null,
};
const BAD_OPEN: Guide = { ...TOUR, id: "t.bad", steps: [{ kind: "open", say: "Go.", path: "//evil.com" }] };

function rig(guides: readonly Guide[] = [TOUR, BAD_OPEN], allowed: boolean | null = true) {
  const data = new Map<string, string>();
  const warns: string[] = [];
  const logs: { event: string; data: Record<string, unknown> }[] = [];
  const runner = createGuideRunner({
    allowed,
    guides,
    storage: () => ({
      getItem: (k) => data.get(k) ?? null,
      setItem: (k, v) => void data.set(k, v),
      removeItem: (k) => void data.delete(k),
    }),
    warn: (m) => warns.push(m),
    log: (event, d) => logs.push({ event, data: d }),
    isPath: (h) => h.startsWith("/") && !h.startsWith("//"),
  });
  return { runner, data, warns, logs };
}
const stored = (data: Map<string, string>) => JSON.parse(data.get(GUIDE_STORAGE_KEY) ?? "null");

describe("F4: a guide starts only on a member act", () => {
  it("no guide starts with no member act", () => {
    const { runner, data } = rig();
    // A mount with no mark in the address and none in storage starts nothing.
    expect(runner.resume()).toBe(false);
    expect(runner.get().phase).toBe("idle");
    expect(data.size).toBe(0);
  });

  it("only a member entry calls startGuide: the address link and the chip", () => {
    const SRC = fileURLToPath(new URL("../..", import.meta.url));
    const callers: string[] = [];
    const walk = (dir: string) => {
      for (const e of readdirSync(dir)) {
        const full = join(dir, e);
        if (statSync(full).isDirectory()) walk(full);
        else if (/\.tsx?$/.test(e) && !/\.test\.tsx?$/.test(e)) {
          const code = readFileSync(full, "utf-8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
          if (/\bstartGuide\(/.test(code) && !full.endsWith(`${sep}guide.ts`)) {
            callers.push(relative(SRC, full).split(sep).join("/"));
          }
        }
      }
    };
    walk(SRC);
    // GD-5a: the founder's "Show me around" is a click, so it is a member act.
    // The welcome dialog arms on `/` only (`SignUpForm`), where stop 4 lives.
    // The account menu and the phone drawer do NOT start in place. They go to
    // `/?guide=home.tour`, which the host reads (stop 4 lives on `/` only).
    // WS-BUD BUD-1: the hello's "Show me around" chip goes to `TOUR_HREF`
    // too, so `buddyHello.ts` never calls `startGuide` (D-GD-1).
    expect(callers.sort()).toEqual([
      "components/WelcomeDialog.tsx",
      "lib/shell/AssistantDock.tsx",
      "lib/shell/GuideHost.tsx",
    ]);
  });

  it("the host starts only from the address, and reads storage otherwise", () => {
    const host = readFileSync(join(__dirname, "GuideHost.tsx"), "utf-8");
    expect(host).toContain('startGuide(id, "url")');
    expect(host).toContain("resumeGuide()");
  });

  it("the host starts a guide in ONE place: inside the ?guide= handler, never on mount", () => {
    // The host is on the caller whitelist above, so a start anywhere else in
    // the file would pass that test. Count the calls and read where each sits.
    const host = readFileSync(join(__dirname, "GuideHost.tsx"), "utf-8")
      .replace(/\r\n/g, "\n")
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/^\s*\/\/.*$/gm, "");
    expect(host.match(/\bstartGuide\(/g) ?? []).toHaveLength(1);
    expect(host.match(/\bacceptGuideOffer\(|\bofferGuide\(|\b__guideRunner\b/g) ?? []).toHaveLength(0);
    // The call sits in the branch where an id came out of the address.
    const handler = host.match(/const id = guideFromSearch\([^)]*\);\s*if \(id !== null\) \{([\s\S]*?)\n    \} else/);
    expect(handler, "the ?guide= handler").not.toBeNull();
    expect(handler![1]).toContain('startGuide(id, "url")');
  });

  it("an unknown id is ignored with a warning, and nothing is stored", () => {
    const { runner, warns, data } = rig();
    expect(runner.start("nope.tour", "url")).toBe(false);
    expect(runner.get().phase).toBe("idle");
    expect(warns).toHaveLength(1);
    expect(data.size).toBe(0);
  });
});

describe("the states and moves", () => {
  it("start: a point step is pointing at step 0, and storage holds it", () => {
    const { runner, data } = rig();
    expect(runner.start("t.tour", "button")).toBe(true);
    const s = runner.get();
    expect([s.phase, s.guideId, s.step, s.total, s.source]).toEqual(["pointing", "t.tour", 0, 4, "button"]);
    expect(stored(data)).toEqual({ guideId: "t.tour", step: 0 });
    expect(runner.view()?.anchor).toBe("home.app-list");
  });

  it("open: the step waits for its route, pushes once, and points when the page arrives", () => {
    const { runner } = rig();
    runner.routeChanged("/");
    runner.start("t.tour", "button");
    runner.next();
    expect(runner.get().phase).toBe("opening");
    expect(runner.get().push).toBe("/projects");
    runner.pushed();
    expect(runner.get().push).toBeNull();
    expect(runner.get().phase).toBe("opening");
    runner.routeChanged("/projects");
    expect(runner.get().phase).toBe("pointing");
  });

  it("open: a member already on the page gets no push", () => {
    const { runner } = rig();
    runner.routeChanged("/projects");
    runner.start("t.tour", "button");
    runner.next();
    expect(runner.get().phase).toBe("pointing");
    expect(runner.get().push).toBeNull();
  });

  it("open: a job link is pushed in place, so the page runs the job (LCJ-1e)", () => {
    const JOB: Guide = {
      ...TOUR,
      id: "t.job",
      steps: [
        { kind: "open", say: "Open Connections.", path: "/integrations?view=connections" },
        { kind: "open", say: "The dialog opens.", path: "/integrations?view=connections&do=connect-tally" },
      ],
    };
    const { runner } = rig([JOB]);
    runner.routeChanged("/integrations");
    runner.start("t.job", "agent");
    // The first step has no job: a member already there gets no push.
    expect(runner.get()).toMatchObject({ phase: "pointing", push: null });
    runner.next();
    // The pathname stays the same, so the step points at once and pushes the job link.
    expect(runner.get()).toMatchObject({
      phase: "pointing",
      step: 1,
      push: "/integrations?view=connections&do=connect-tally",
    });
    runner.pushed();
    expect(runner.get().push).toBeNull();
    // From another page, the job link waits for its route as any open step does.
    const other = rig([JOB]).runner;
    other.routeChanged("/crm");
    other.start("t.job", "agent");
    other.routeChanged("/integrations");
    other.next();
    expect(other.get().push).toBe("/integrations?view=connections&do=connect-tally");
  });

  it("namesJob reads only a non-empty do parameter", () => {
    expect(namesJob("/integrations?do=connect-tally")).toBe(true);
    expect(namesJob("/integrations?view=connections&do=connect-tally#x")).toBe(true);
    expect(namesJob("/integrations?view=connections")).toBe(false);
    expect(namesJob("/integrations?do=")).toBe(false);
    expect(namesJob("/integrations")).toBe(false);
  });

  it("queryHeld compares only the keys that the path names (GD-10b-2)", () => {
    expect(queryHeld("/crm?tab=deals", "tab=deals")).toBe(true);
    expect(queryHeld("/crm?tab=deals", "tab=deals&view=abc")).toBe(true);
    expect(queryHeld("/crm?tab=deals", "tab=leads")).toBe(false);
    expect(queryHeld("/crm?tab=deals", "")).toBe(false);
    expect(queryHeld("/crm?tab=settings&section=stages", "tab=settings")).toBe(false);
    expect(queryHeld("/crm", "tab=leads")).toBe(true);
    // The host removes `guide`, and `do` runs a job: neither counts.
    expect(queryHeld("/crm?tab=deals&guide=x&do=y", "tab=deals")).toBe(true);
    // A caller that did not say what the query is leaves the step as it was.
    expect(queryHeld("/crm?tab=deals", null)).toBe(true);
  });

  it("open: the same pathname with another tab is pushed in place, and the step points at once", () => {
    const g: Guide = {
      ...TOUR,
      id: "t.crm",
      steps: [
        { kind: "open", say: "Open Deals.", path: "/crm?tab=deals" },
        { kind: "point", say: "New.", anchor: "crm.new" },
      ],
    };
    const { runner } = rig([g]);
    runner.routeChanged("/crm", "tab=leads");
    runner.start("t.crm", "agent");
    expect(runner.get()).toMatchObject({ phase: "pointing", step: 0, push: "/crm?tab=deals" });
    runner.pushed();
    expect(runner.get().push).toBeNull();
  });

  it("open: the same pathname with the right tab pushes nothing", () => {
    const g: Guide = {
      ...TOUR,
      id: "t.crm",
      steps: [
        { kind: "open", say: "Open Deals.", path: "/crm?tab=deals" },
        { kind: "point", say: "New.", anchor: "crm.new" },
      ],
    };
    const { runner } = rig([g]);
    runner.routeChanged("/crm", "tab=deals&view=x");
    runner.start("t.crm", "agent");
    expect(runner.get()).toMatchObject({ phase: "pointing", push: null });
  });

  it("open: a host that gives no query keeps the old rule, so no push", () => {
    const g: Guide = { ...TOUR, id: "t.crm", steps: [{ kind: "open", say: "Open Deals.", path: "/crm?tab=deals" }] };
    const { runner } = rig([g]);
    runner.routeChanged("/crm");
    runner.start("t.crm", "agent");
    expect(runner.get()).toMatchObject({ phase: "pointing", push: null });
  });

  it("a member on another tab does not skip an open step of this one", () => {
    const g: Guide = {
      ...TOUR,
      id: "t.crm",
      steps: [
        { kind: "say", say: "Hello." },
        { kind: "open", say: "Open Deals.", path: "/crm?tab=deals" },
      ],
    };
    const { runner } = rig([g]);
    runner.start("t.crm", "agent");
    runner.routeChanged("/crm", "tab=leads");
    expect(runner.get().step).toBe(0);
    runner.routeChanged("/crm", "tab=deals");
    expect(runner.get().step).toBe(1);
  });

  it("open: a path that is not an app path is a missing step and is never pushed", () => {
    const { runner, logs } = rig();
    runner.start("t.bad", "button");
    expect(runner.get().phase).toBe("missing");
    expect(runner.get().push).toBeNull();
    expect(logs[0].event).toBe("guide_anchor_missing");
  });

  it("a member who opens the next step's page moves the tour on", () => {
    const { runner } = rig();
    runner.routeChanged("/");
    runner.start("t.tour", "button");
    runner.routeChanged("/projects");
    expect(runner.get().step).toBe(1);
    expect(runner.get().phase).toBe("pointing");
    expect(runner.get().push).toBeNull();
  });

  it("missing: the words stay, the miss is logged with guide, step and anchor, and Next still works", () => {
    const { runner, logs } = rig();
    runner.start("t.tour", "button");
    runner.anchorMissing("home.app-list");
    expect(runner.get().phase).toBe("missing");
    expect(runner.view()).toMatchObject({ say: "One.", missing: true });
    expect(logs).toEqual([{ event: "guide_anchor_missing", data: { guide: "t.tour", step: 0, anchor: "home.app-list" } }]);
    runner.next();
    expect(runner.get().step).toBe(1);
  });

  it("missing: an anchor of another step is ignored", () => {
    const { runner, logs } = rig();
    runner.start("t.tour", "button");
    runner.anchorMissing("home.ask");
    expect(runner.get().phase).toBe("pointing");
    expect(logs).toHaveLength(0);
  });

  it("next and back move one step, and back stops at the first", () => {
    const { runner, data } = rig();
    runner.routeChanged("/projects");
    runner.start("t.tour", "button");
    runner.back();
    expect(runner.get().step).toBe(0);
    runner.next();
    runner.next();
    expect(runner.get().step).toBe(2);
    expect(stored(data).step).toBe(2);
    runner.back();
    expect(runner.get().step).toBe(1);
  });

  it("a say step shows words and no anchor", () => {
    const { runner } = rig();
    runner.routeChanged("/projects");
    runner.start("t.tour", "button");
    runner.next();
    runner.next();
    runner.next();
    expect(runner.view()).toMatchObject({ say: "Four.", anchor: null, isLast: true });
  });

  it("the last Next ends the guide as done and clears storage", () => {
    const { runner, data } = rig();
    runner.routeChanged("/projects");
    runner.start("t.tour", "button");
    for (let i = 0; i < 3; i++) runner.next();
    runner.next();
    expect(runner.get().phase).toBe("ended");
    expect(runner.get().reason).toBe("done");
    expect(data.size).toBe(0);
  });

  it("End ends it, the page is untouched (no push), and storage is cleared", () => {
    const { runner, data } = rig();
    runner.start("t.tour", "button");
    runner.end("end");
    expect(runner.get()).toMatchObject({ phase: "ended", reason: "end", push: null });
    expect(data.size).toBe(0);
    expect(runner.view()).toBeNull();
  });

  it("a guide can start again after it ended", () => {
    const { runner } = rig();
    runner.start("t.tour", "button");
    runner.end("end");
    runner.start("t.tour", "url");
    expect(runner.get()).toMatchObject({ phase: "pointing", step: 0, source: "url" });
  });
});

describe("F4: Escape removes the ring in the same frame", () => {
  it("one Escape keydown ends the tour before the handler returns", () => {
    const { runner, data } = rig();
    runner.start("t.tour", "button");
    let handler: ((e: Event) => void) | null = null;
    const doc = {
      addEventListener: (_t: string, h: (e: Event) => void) => void (handler = h),
      removeEventListener: () => {},
    };
    bindEscape(doc as never, () => runner.end("escape"));
    handler!({ key: "Escape" } as unknown as Event);
    // Synchronous: no timer, no exit move. The host unmounts the ring on this change.
    expect(runner.get()).toMatchObject({ phase: "ended", reason: "escape" });
    expect(runner.view()).toBeNull();
    expect(data.size).toBe(0);
  });

  it("the host binds Escape once, with no timer", () => {
    const host = readFileSync(join(__dirname, "GuideHost.tsx"), "utf-8");
    expect(host).toContain('bindEscape(document, () => endGuide("escape"), dialogOpen)');
    expect(host).not.toMatch(/setTimeout|requestAnimationFrame/);
  });

  it("a listener is told at once", () => {
    const { runner } = rig();
    runner.start("t.tour", "button");
    const seen: string[] = [];
    runner.subscribe(() => seen.push(runner.get().phase));
    runner.end("escape");
    expect(seen).toEqual(["ended"]);
  });
});

describe("resume from sessionStorage", () => {
  it("a reload resumes at the stored step, and an open step is not pushed again", () => {
    const { runner, data } = rig();
    data.set(GUIDE_STORAGE_KEY, JSON.stringify({ guideId: "t.tour", step: 1 }));
    expect(runner.resume()).toBe(true);
    expect(runner.get()).toMatchObject({ phase: "pointing", step: 1, source: "resume", push: null });
  });

  it.each([
    ["not JSON", "{oops"],
    ["a number", "5"],
    ["an unknown guide", JSON.stringify({ guideId: "gone", step: 0 })],
    ["a step out of range", JSON.stringify({ guideId: "t.tour", step: 9 })],
    ["a fractional step", JSON.stringify({ guideId: "t.tour", step: 0.5 })],
    ["a string step", JSON.stringify({ guideId: "t.tour", step: "1" })],
  ])("a broken value (%s) is ignored and removed", (_n, raw) => {
    const { runner, data } = rig();
    data.set(GUIDE_STORAGE_KEY, raw);
    expect(runner.resume()).toBe(false);
    expect(runner.get().phase).toBe("idle");
    expect(data.has(GUIDE_STORAGE_KEY)).toBe(false);
  });

  it("parseStored reads a good value", () => {
    expect(parseStored(JSON.stringify({ guideId: "t.tour", step: 3 }), [TOUR])).toEqual({ guideId: "t.tour", step: 3 });
    expect(parseStored(null, [TOUR])).toBeNull();
  });
});

describe("the address entry", () => {
  it("reads ?guide= and drops only that parameter", () => {
    expect(guideFromSearch("?guide=home.tour")).toBe("home.tour");
    expect(guideFromSearch("?a=1")).toBeNull();
    expect(guideFromSearch("?guide=")).toBeNull();
    expect(withoutGuideParam("/", "?guide=home.tour", "")).toBe("/");
    expect(withoutGuideParam("/projects", "?guide=x&task=4", "#a")).toBe("/projects?task=4#a");
  });
});

describe("the agent entry: the guide event", () => {
  const base = { open: true, threadId: "a", activeId: "a", guideId: "home.tour" };
  it("starts beside the side panel and leaves a chip on a phone or in the full view", () => {
    expect(guideAct({ ...base, phone: false, form: "dock" })).toBe("start");
    expect(guideAct({ ...base, phone: false, form: "full" })).toBe("offer");
    expect(guideAct({ ...base, phone: true, form: "full" })).toBe("offer");
    expect(guideAct({ ...base, phone: true, form: "peek" })).toBe("offer");
  });
  it("does nothing for a closed assistant, another chat or an empty id", () => {
    expect(guideAct({ ...base, open: false, phone: false, form: "dock" })).toBe("none");
    expect(guideAct({ ...base, threadId: "b", phone: false, form: "dock" })).toBe("none");
    expect(guideAct({ ...base, guideId: "", phone: false, form: "dock" })).toBe("none");
  });
  it("a chip waits for a tap and then starts with source agent", () => {
    const { runner } = rig();
    expect(runner.offer("t.tour")).toBe(true);
    expect(runner.get().phase).toBe("idle");
    expect(runner.get().offer?.title).toBe("Take the tour");
    runner.acceptOffer();
    expect(runner.get()).toMatchObject({ phase: "pointing", source: "agent", offer: null });
  });
  it("a chip for an unknown id is ignored with a warning", () => {
    const { runner, warns } = rig();
    expect(runner.offer("nope")).toBe(false);
    expect(runner.get().offer).toBeNull();
    expect(warns).toHaveLength(1);
  });
  it("the event is wired and draws nothing in the transcript", () => {
    const hook = readFileSync(join(__dirname, "../../hooks/useAgentChat.ts"), "utf-8");
    expect(hook).toContain('emitAgentEvent("onGuide"');
    expect(hook.match(/evtName !== GUIDE_EVENT/g)).toHaveLength(2);
  });
});

describe("where the assistant goes for a step (phone strip, spec 4.3)", () => {
  const f = { missing: false, open: false, mode: "dock" as const };
  it("a phone drops to the strip for a page anchor and rises to the sheet for a chat anchor", () => {
    expect(assistantFor({ ...f, phone: true, anchor: "home.ask" })).toBe("peek");
    expect(assistantFor({ ...f, phone: true, anchor: null })).toBe("peek");
    expect(assistantFor({ ...f, phone: true, anchor: "chat.panel" })).toBe("full");
    expect(assistantFor({ ...f, phone: true, anchor: "home.ask", open: true, mode: "peek" })).toBeNull();
    expect(assistantFor({ ...f, phone: true, anchor: "home.ask", open: true, mode: "full" })).toBe("peek");
  });
  it("a desktop opens the panel for a chat anchor, a bare step or a miss only", () => {
    expect(assistantFor({ ...f, phone: false, anchor: "chat.message-field" })).toBe("dock");
    expect(assistantFor({ ...f, phone: false, anchor: null })).toBe("dock");
    expect(assistantFor({ ...f, phone: false, anchor: "home.ask", missing: true })).toBe("dock");
    expect(assistantFor({ ...f, phone: false, anchor: "home.ask" })).toBeNull();
    expect(assistantFor({ ...f, phone: false, anchor: "chat.panel", open: true })).toBeNull();
  });
});

describe("the views", () => {
  it("the tour card shows the line, 2 of 5, Back, End tour and Next", () => {
    const html = renderToStaticMarkup(
      createElement(GuideCardBody, {
        say: "Type here.",
        step: { index: 2, total: 5 },
        onBack: () => {},
        onNext: () => {},
        onEnd: () => {},
      }),
    );
    for (const t of ["Type here.", "2 of 5", "Back", "End tour", "Next"]) expect(html).toContain(t);
    expect(html).not.toContain("point at it");
  });
  it("a missing anchor adds the note, and the first step has no Back", () => {
    const html = renderToStaticMarkup(
      createElement(GuideCardBody, {
        say: "Type here.",
        step: { index: 1, total: 5 },
        missing: true,
        onNext: () => {},
        onEnd: () => {},
      }),
    );
    expect(ANCHOR_MISSING_NOTE).toBe("I can't point at it on this screen.");
    expect(html).toContain("point at it on this screen.");
    expect(html).not.toContain("Back");
  });
  it("the first visible match of an anchor wins", () => {
    expect(pickVisible(["hidden", "shown", "also"], (e) => e !== "hidden")).toBe("shown");
    expect(pickVisible(["hidden"], () => false)).toBeNull();
  });
});

describe("a press on the ringed part moves on, but not a press on the guide's own parts", () => {
  it("ignores a press inside the tour card", () => {
    let handler: ((e?: Event) => void) | null = null;
    const el = {
      addEventListener: (_t: string, h: (e?: Event) => void) => void (handler = h),
      removeEventListener: () => {},
    };
    let n = 0;
    bindAnchorClick(el as unknown as HTMLElement, () => void n++);
    handler!({ target: { closest: (sel: string) => (sel === OWN_PART ? {} : null) } } as unknown as Event);
    expect(n).toBe(0);
    handler!({ target: { closest: () => null } } as unknown as Event);
    expect(n).toBe(1);
    expect(OWN_PART).toContain("[data-guide-card]");
  });
});

describe("a text box moves on when it gets a value, not when the member clicks into it (GD-10b-2)", () => {
  function box() {
    const on = new Map<string, (e?: Event) => void>();
    return {
      on,
      el: {
        addEventListener: (t: string, h: (e?: Event) => void) => void on.set(t, h),
        removeEventListener: (t: string) => void on.delete(t),
      },
    };
  }
  const ev = (value: string, relatedTarget: unknown = null) =>
    ({ target: { value }, relatedTarget }) as unknown as Event;
  const CARD = { closest: (s: string) => (s === OWN_PART ? {} : null) };
  const inDialog = new Set<unknown>();
  const scope = { contains: (n: unknown) => inDialog.has(n) };
  const nextField = { closest: () => null };
  inDialog.add(nextField);

  it("moves on at focus out with a value, and never at a click, a key or a change", () => {
    const { on, el } = box();
    let n = 0;
    const off = bindAnchorValue(el as unknown as HTMLElement, () => void n++);
    // No `click`, no `input` (the first key must not move the ring) and no
    // `change` (it fires just before the focus moves to the card).
    expect([...on.keys()].sort()).toEqual(["focusout", "keydown"]);
    on.get("focusout")!(ev("Acme, 50 pumps"));
    expect(n).toBe(1);
    off();
    expect(on.size).toBe(0);
  });

  it("stays on the step when the value is empty or only spaces", () => {
    const { on, el } = box();
    let n = 0;
    bindAnchorValue(el as unknown as HTMLElement, () => void n++);
    on.get("focusout")!(ev(""));
    on.get("focusout")!(ev("   "));
    expect(n).toBe(0);
  });

  it("one press on Next moves one step: a move of the focus to the card is no answer", () => {
    const { on, el } = box();
    let n = 0;
    bindAnchorValue(el as unknown as HTMLElement, () => void n++, scope, null);
    on.get("focusout")!(ev("Acme, 50 pumps", CARD));
    on.get("focusout")!(ev("", CARD));
    expect(n).toBe(0);
  });

  it("a blur with no related target after a press on the card moves nothing (Safari, Firefox on a Mac)", () => {
    const { on, el } = box();
    const d = box();
    let t = 1000;
    let n = 0;
    bindAnchorValue(el as unknown as HTMLElement, () => void n++, scope, null, d.el as unknown as Document, () => t);
    d.on.get("pointerdown")!({ target: CARD } as unknown as Event);
    t += 5;
    on.get("focusout")!(ev("Acme, 50 pumps", null));
    expect(n).toBe(0);
    // The click of that press moves one step by itself. A later blur counts again.
    t += 2000;
    on.get("focusout")!(ev("Acme, 50 pumps", null));
    expect(n).toBe(1);
  });

  it("only a Tab from the keyboard skips an empty box: a mouse into another field does nothing", () => {
    const { on, el } = box();
    const d = box();
    let n = 0;
    bindAnchorValue(el as unknown as HTMLElement, () => void n++, scope, null, d.el as unknown as Document);
    // The mouse: a press, then the blur toward another field of the dialog.
    d.on.get("pointerdown")!({ target: { closest: () => null } } as unknown as Event);
    on.get("focusout")!(ev("", nextField));
    expect(n).toBe(0);
    // Shift+Tab is a key too.
    on.get("keydown")!({ key: "Tab", shiftKey: true } as unknown as Event);
    on.get("focusout")!(ev("", nextField));
    expect(n).toBe(1);
    // A key that is not Tab, then a mouse blur: nothing.
    on.get("keydown")!({ key: "a" } as unknown as Event);
    on.get("focusout")!(ev("", nextField));
    // Tab, then a pointer press, then the blur: the pointer wins.
    on.get("keydown")!({ key: "Tab" } as unknown as Event);
    d.on.get("pointerdown")!({ target: { closest: () => null } } as unknown as Event);
    on.get("focusout")!(ev("", nextField));
    expect(n).toBe(1);
  });

  it("a Tab out of an empty box into the same dialog is a skip", () => {
    const { on, el } = box();
    let n = 0;
    bindAnchorValue(el as unknown as HTMLElement, () => void n++, scope, null);
    on.get("keydown")!({ key: "Tab" } as unknown as Event);
    on.get("focusout")!(ev("", nextField));
    expect(n).toBe(1);
    // A move out of the dialog, or to nowhere, is not.
    on.get("keydown")!({ key: "Tab" } as unknown as Event);
    on.get("focusout")!(ev("", { closest: () => null }));
    on.get("keydown")!({ key: "Tab" } as unknown as Event);
    on.get("focusout")!(ev("", null));
    expect(n).toBe(1);
    // Without a dialog (no scope) an empty box never skips.
    const other = box();
    bindAnchorValue(other.el as unknown as HTMLElement, () => void n++);
    other.on.get("keydown")!({ key: "Tab" } as unknown as Event);
    other.on.get("focusout")!(ev("", nextField));
    expect(n).toBe(1);
  });

  it("Escape is stopped in the capture phase while the ring sits in a dialog", () => {
    const seen: { type: string; cap: unknown; h: (e: Event) => void }[] = [];
    const doc = {
      addEventListener: (type: string, h: (e: Event) => void, cap?: unknown) => void seen.push({ type, cap, h }),
      removeEventListener: () => {},
    };
    let ended = 0;
    let dlg = true;
    bindDialogEscape(doc, () => dlg, () => void ended++);
    expect(seen[0]).toMatchObject({ type: "keydown", cap: true });
    let stopped = 0;
    const key = (k: string) =>
      ({ key: k, stopImmediatePropagation: () => void stopped++, preventDefault: () => {} }) as unknown as Event;
    seen[0].h(key("Enter"));
    expect([ended, stopped]).toEqual([0, 0]);
    seen[0].h(key("Escape"));
    expect([ended, stopped]).toEqual([1, 1]);
    // Outside a dialog it leaves the key to the host's own Escape.
    dlg = false;
    seen[0].h(key("Escape"));
    expect([ended, stopped]).toEqual([1, 1]);
  });

  it("a list that is open in the form gets the Escape first, and the tour stays", () => {
    const seen: ((e: Event) => void)[] = [];
    const doc = { addEventListener: (_t: string, h: (e: Event) => void) => void seen.push(h), removeEventListener: () => {} };
    let ended = 0;
    let stopped = 0;
    let open = true;
    bindDialogEscape(doc, () => true, () => void ended++, () => open);
    const esc = { key: "Escape", stopImmediatePropagation: () => void stopped++, preventDefault: () => {} } as unknown as Event;
    seen[0](esc);
    expect([ended, stopped]).toEqual([0, 0]);
    open = false;
    seen[0](esc);
    expect([ended, stopped]).toEqual([1, 1]);
  });

  it("the host catches Escape for any step kind while a dialog is open, and yields it to a list", () => {
    const host = readFileSync(join(__dirname, "GuideHost.tsx"), "utf-8");
    // `say` steps have no anchor: the test is the open dialog, not the anchor.
    expect(host).toContain("isActive(guideState()) && dialogOpen()");
    expect(host).toContain("popupOpenInDialog");
    expect(host).not.toMatch(/guideView\(\)\?\.anchor/);
    // The generic Escape and the spotlight's own both yield while a dialog is open.
    const spot = readFileSync(join(__dirname, "GuideSpotlight.tsx"), "utf-8");
    expect(spot).toContain("onEnd(), dialogOpen)");
  });
});

describe("the shipped table", () => {
  it("the tour runs from its first step", () => {
    const data = new Map<string, string>();
    const runner = createGuideRunner({
      allowed: true,
      guides: GENERATED_GUIDES,
      storage: () => ({
        getItem: (k) => data.get(k) ?? null,
        setItem: (k, v) => void data.set(k, v),
        removeItem: (k) => void data.delete(k),
      }),
      warn: () => {},
      log: () => {},
      isPath: () => true,
    });
    expect(runner.start("home.tour", "button")).toBe(true);
    expect(runner.view()).toMatchObject({ index: 1, total: 5, anchor: "home.app-list" });
  });
});

describe("GD-5a: the switch (GUIDE_ORGS) gates every start in ONE place", () => {
  const SOURCES: GuideSource[] = ["button", "url", "agent", "welcome", "account-menu"];

  it("off refuses every source, the offer and the resume, and stores nothing", () => {
    const { runner, data } = rig([TOUR, BAD_OPEN], false);
    for (const s of SOURCES) expect(runner.start("t.tour", s)).toBe(false);
    expect(runner.get().phase).toBe("idle");
    expect(runner.offer("t.tour")).toBe(false);
    runner.acceptOffer();
    expect(runner.get().phase).toBe("idle");
    data.set(GUIDE_STORAGE_KEY, JSON.stringify({ guideId: "t.tour", step: 2 }));
    expect(runner.resume()).toBe(false);
    expect(runner.get().phase).toBe("idle");
    expect(runner.allowed()).toBe(false);
  });

  it("before the read answers, a start waits, and on starts it with its own source", () => {
    const { runner, data } = rig([TOUR, BAD_OPEN], null);
    expect(runner.start("t.tour", "url")).toBe(false);
    expect(runner.get().phase).toBe("idle");
    expect(data.size).toBe(0);
    runner.setAllowed(true);
    expect(runner.get()).toMatchObject({ phase: "pointing", guideId: "t.tour", step: 0, source: "url" });
  });

  it("before the read answers, a start waits, and off drops it", () => {
    const { runner, data } = rig([TOUR, BAD_OPEN], null);
    runner.start("t.tour", "url");
    runner.setAllowed(false);
    expect(runner.get().phase).toBe("idle");
    expect(data.size).toBe(0);
    // A later on does not bring the dropped start back.
    runner.setAllowed(true);
    expect(runner.get().phase).toBe("idle");
  });

  it("a resume after a reload waits for the read too", () => {
    const { runner, data } = rig([TOUR, BAD_OPEN], null);
    data.set(GUIDE_STORAGE_KEY, JSON.stringify({ guideId: "t.tour", step: 2 }));
    expect(runner.resume()).toBe(false);
    expect(runner.get().phase).toBe("idle");
    runner.setAllowed(true);
    expect(runner.get()).toMatchObject({ phase: "pointing", step: 2, source: "resume" });
  });

  it("an unknown id is refused at once, with its warning, whatever the switch", () => {
    const { runner, warns } = rig([TOUR, BAD_OPEN], null);
    expect(runner.start("nope.tour", "url")).toBe(false);
    expect(warns).toHaveLength(1);
    runner.setAllowed(true);
    expect(runner.get().phase).toBe("idle");
  });

  it("off after on ends a tour on screen, and removes an offer", () => {
    const a = rig();
    a.runner.start("t.tour", "welcome");
    expect(a.runner.get().source).toBe("welcome");
    a.runner.setAllowed(false);
    expect(a.runner.get()).toMatchObject({ phase: "ended", reason: "end" });
    expect(a.data.size).toBe(0);
    const b = rig();
    expect(b.runner.offer("t.tour")).toBe(true);
    b.runner.setAllowed(false);
    expect(b.runner.get().offer).toBeNull();
  });

  it("a new member (null) keeps a tour on screen and waits for their own read", () => {
    const { runner } = rig();
    runner.start("t.tour", "account-menu");
    runner.setAllowed(null);
    expect(runner.get().phase).toBe("pointing");
    expect(runner.start("t.tour", "button")).toBe(false);
    runner.setAllowed(true);
    expect(runner.get()).toMatchObject({ phase: "pointing", step: 0, source: "button" });
  });

  it("the singleton waits for the read: no read, no tour", () => {
    // Fail closed: a runner made without the switch treats it as not known.
    const runner = createGuideRunner({
      guides: [TOUR],
      storage: () => undefined,
      warn: () => {},
      log: () => {},
      isPath: () => true,
    });
    expect(runner.allowed()).toBeNull();
    expect(runner.start("t.tour", "button")).toBe(false);
    expect(runner.get().phase).toBe("idle");
    const guide = readFileSync(join(__dirname, "guide.ts"), "utf-8");
    expect(guide).not.toMatch(/allowed:\s*true/);
  });

  it("the shell read is the one writer of the switch", () => {
    const prefs = readFileSync(join(__dirname, "shellPrefs.ts"), "utf-8");
    expect(prefs).toContain("setGuideAllowed(guideOn(body));");
    expect(prefs).toContain("setGuideAllowed(null);");
  });
});

describe("GD-5a: the app chips of the tour's last stop", () => {
  const ALL = visibleSections(
    ["tasks", "projects", "email", "chat", "people", "approvals", "calendar", "crm", "notes", "whatsapp", "artifacts", "knowledge"],
    true,
    false,
  );

  it("the tour id is the shipped guide's", () => {
    expect(GENERATED_GUIDES.some((g) => g.id === TOUR_GUIDE_ID)).toBe(true);
  });

  it("at most six, in nav order, from the held live apps", () => {
    const held = starrableHeld(ALL);
    const chips = tourChips(held);
    expect(chips.length).toBe(Math.min(TOUR_CHIP_MAX, held.length));
    expect(chips.map((c) => c.href)).toEqual(held.slice(0, TOUR_CHIP_MAX).map((p) => p.href));
    for (const c of chips) expect(Object.keys(c).sort()).toEqual(["href", "icon", "label"]);
  });

  it("names no pane the member does not hold, and no preview pane", () => {
    const few = tourChips(starrableHeld(visibleSections(["tasks"], false, false)));
    expect(few.map((c) => c.href)).not.toContain("/projects");
    const preview = visibleSections(["crm"], false, true).flatMap((s) => s.items).filter((p) => p.launch === "preview");
    const live = tourChips(starrableHeld(ALL)).map((c) => c.href);
    for (const p of preview) expect(live).not.toContain(p.href);
    expect(tourChips(starrableHeld(visibleSections(null, false, false)))).toEqual([]);
  });

  it("the card draws one chip per app on the last stop, and none without", () => {
    const chips = [
      { href: "/tasks", label: "My Tasks", icon: "CheckSquare" },
      { href: "/projects", label: "Projects", icon: "FolderKanban" },
    ];
    const html = renderToStaticMarkup(
      createElement(GuideCardBody, {
        say: "Try it.",
        step: { index: 5, total: 5 },
        last: true,
        onNext: () => {},
        onEnd: () => {},
        chips,
        onChip: () => {},
      }),
    );
    expect(html).toContain("data-guide-chips");
    for (const t of ["My Tasks", "Projects", "5 of 5", "End tour", "Done"]) expect(html).toContain(t);
    const none = renderToStaticMarkup(
      createElement(GuideCardBody, {
        say: "Try it.",
        step: { index: 4, total: 5 },
        onNext: () => {},
        onEnd: () => {},
      }),
    );
    expect(none).not.toContain("data-guide-chips");
  });

  it("a chip ends the tour as done and opens its app, and marks the chapter seam", () => {
    const host = readFileSync(join(__dirname, "GuideHost.tsx"), "utf-8").replace(/\r\n/g, "\n");
    expect(host).toContain("// GD-10: start the app's chapter");
    // Ended as done, the sheet out of the way on a phone (the chat link's
    // one rule), and then the app.
    expect(host).toMatch(/endGuide\("done"\);[\s\S]*?onChatLink\(\{ phone, chatFirst: chatFirstOn\(\) \}\)[\s\S]*?router\.push\(c\.href\);/);
    expect(host).toContain("view.guide.id === TOUR_GUIDE_ID && view.isLast");
    // The chat and the dock draw no chip.
    const dock = readFileSync(join(__dirname, "AssistantDock.tsx"), "utf-8");
    expect(dock).not.toContain("tourChips");
  });
});

describe("GD-4 repair 2", () => {
  it("the welcome picker holds a start and a resume, and the close lets them run", () => {
    const a = rig();
    a.runner.setHeld(true);
    expect(a.runner.start("t.tour", "url")).toBe(false);
    expect(a.runner.get().phase).toBe("idle");
    a.runner.setHeld(false);
    expect(a.runner.get()).toMatchObject({ phase: "pointing", guideId: "t.tour", source: "url" });

    const b = rig();
    b.data.set(GUIDE_STORAGE_KEY, JSON.stringify({ guideId: "t.tour", step: 2 }));
    b.runner.setHeld(true);
    expect(b.runner.resume()).toBe(false);
    expect(b.runner.get().phase).toBe("idle");
    b.runner.setHeld(false);
    expect(b.runner.get()).toMatchObject({ phase: "pointing", step: 2, source: "resume" });
  });

  it("a hold set before the switch answers still waits for the dialog", () => {
    const a = rig([TOUR, BAD_OPEN], null);
    a.runner.setHeld(true);
    a.runner.start("t.tour", "url");
    a.runner.setAllowed(true);
    expect(a.runner.get().phase).toBe("idle");
    a.runner.setHeld(false);
    expect(a.runner.get().phase).toBe("pointing");
  });

  it("a close with the switch off or unknown starts nothing", () => {
    const off = rig([TOUR, BAD_OPEN], false);
    off.runner.setHeld(true);
    off.runner.start("t.tour", "url");
    off.runner.setHeld(false);
    expect(off.runner.get().phase).toBe("idle");
    const unknown = rig([TOUR, BAD_OPEN], null);
    unknown.runner.setHeld(true);
    unknown.runner.setHeld(false);
    expect(unknown.runner.get().phase).toBe("idle");
  });

  it("a hold does not stop a tour already on screen", () => {
    const a = rig();
    a.runner.start("t.tour", "button");
    a.runner.setHeld(true);
    expect(a.runner.get().phase).toBe("pointing");
    a.runner.next();
    expect(a.runner.get().step).toBeGreaterThan(0);
  });

  it("the card sits on the top layer, above a dialog, whatever the dock does", () => {
    const src = readFileSync(join(__dirname, "GuideSpotlight.tsx"), "utf-8");
    expect(src).toMatch(/data-guide-card=""[\s\S]*?\$\{PANEL_LAYERS\.guide\}/);
    const host = readFileSync(join(__dirname, "GuideHost.tsx"), "utf-8");
    expect(host).not.toMatch(/showsPopover|anchorInDialog/);
  });

  it("the last stop says Done in the card, and the others say Next", () => {
    expect(nextLabel(true)).toBe("Done");
    expect(nextLabel(false)).toBe("Next");
    expect(nextLabel(undefined)).toBe("Next");
    const card = (last: boolean) =>
      renderToStaticMarkup(createElement(GuideCardBody, { say: "x", onNext: () => {}, onEnd: () => {}, last }));
    expect(card(true)).toContain(">Done<");
    expect(card(true)).not.toContain(">Next<");
    expect(card(false)).toContain(">Next<");
  });

  it("the host removes ?guide= through the router, and puts the live region on body", () => {
    const host = readFileSync(join(__dirname, "GuideHost.tsx"), "utf-8")
      .replace(/\r\n/g, "\n")
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/^\s*\/\/.*$/gm, "");
    expect(host).toContain("router.replace(withoutGuideParam(");
    expect(host).toContain("scroll: false");
    expect(host).not.toMatch(/history\.replaceState/);
    expect(host).toMatch(/createPortal\(\s*<div role="status" aria-live="polite" data-guide-live=""[\s\S]*?document\.body/);
  });

  it("the welcome dialog and the shell read set the hold", () => {
    const steps = readFileSync(join(__dirname, "welcomeSteps.ts"), "utf-8");
    expect(steps).toContain("setGuideHold(open)");
    const prefs = readFileSync(join(__dirname, "shellPrefs.ts"), "utf-8");
    expect(prefs.indexOf("setGuideHold(true)")).toBeGreaterThan(-1);
    expect(prefs.indexOf("setGuideHold(true)")).toBeLessThan(prefs.indexOf("setGuideAllowed(guideOn(body))"));
  });
});
