import { COUNT_CLASS, STATUS_CLASS, TEAM_CHIP_CLASS } from "./AgentsOutline";
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { buildLensModel } from "../lib/agentLenses";
import { BEN, BATON_NOW, endedFleet, fleet, mapOf, run, session, splitFleet, workingFleet } from "../lib/agentLensesFixtures";
import { AgentDetails, type LensSelection, firstRun } from "./AgentDetails";
import {
  AgentLenses,
  type AgentLensesProps,
  COLLAPSE_ALL,
  EXPAND_ALL,
  NO_AGENT_OF_YOURS,
  NO_AGENT_WORKS,
  TREE_FAILED_COPY,
  endedPillText,
} from "./AgentLenses";
import { type AgentMapQuery, agentMapQuery, mapDetail } from "../lib/api";
import { Legend, leftClipped, panToShow, startAgain, startViewport } from "./AgentGraphLens";
import { refreshMap } from "./AgentsAtWork";
import { AgentsPhone, type AgentsPhoneProps } from "./AgentsPhone";
import { AgentProgramStrip } from "./AgentProgramStrip";
import { batonBoard } from "../lib/agentBaton";
import { programStrip } from "../lib/agentProgram";
import { NO_MACHINE_HINT, wholeTree } from "../lib/agentTree";

const NOW = Date.parse("2026-11-26T12:00:00Z");
const lenses = (over: Partial<AgentLensesProps> = {}) =>
  renderToStaticMarkup(
    createElement(AgentLenses, {
      read: { kind: "ready", map: fleet() },
      onOpenTask: () => {},
      emptyCopy: "Nothing here.",
      nowMs: NOW,
      phone: false,
      viewerEmail: BEN.email,
      ...over,
    }),
  );
const phone = (over: Partial<AgentsPhoneProps> = {}) =>
  renderToStaticMarkup(
    createElement(AgentsPhone, {
      model: buildLensModel(fleet(), new Map(), BEN),
      nowMs: NOW,
      nameOf: (e: string) => e,
      onOpenSession: () => {},
      onOpenTask: () => {},
      onOpenProject: () => {},
      questionsOn: false,
      ...over,
    }),
  );
/**
 * The markup inside the toolbar: after its own tag, up to the tag that opens
 * the map. AMR-10: the program strip stands between them, so it ends there.
 */
const toolbar = (out: string) => {
  const strip = out.indexOf('data-agent-program="map"');
  const end = strip >= 0 ? strip : out.indexOf('data-agent-graph=""');
  return out.slice(out.indexOf(">", out.indexOf('role="toolbar"')) + 1, out.lastIndexOf("<", end));
};
/** The accessible names and the words of the controls of a piece of markup. */
const words = (html: string) => html.replace(/<[^>]*>/g, "|").split("|").map((w) => w.trim()).filter(Boolean);

describe("the toolbar (AMR-5)", () => {
  it("holds People, Active or All, the whole-map controls, and Find, and no other control", () => {
    // AMR-23: Active draws the whole map too, so it holds the same controls as All.
    const out = toolbar(lenses());
    expect(words(out)).toEqual(["Everyone", "Active", "All", "Map", "List", "Collapse all", "Expand all", "Group by machine"]);
    expect(words(toolbar(lenses({ initialMode: "all" })))).toEqual(words(out));
    // In a narrow column the words of the switch hide, and stay its names.
    expect(out).toContain('<span class="@max-[46rem]:sr-only">Active</span>');
    expect(out).toContain('aria-label="Agents shown"');
    expect(out).toContain('aria-label="Find a session, task or subagent"');
    expect(out).toContain("People");
    // The People button, the two sides of the switch, Map and List, the two folds, the machine switch, the View options menu button (AMR-21b), and the find box.
    expect(out.split("<button").length - 1).toBe(9);
    expect(out.split("<input").length - 1).toBe(1);
  });
  it("starts on Active", () => {
    expect(toolbar(lenses())).toMatch(/aria-pressed="true"[^>]*title="Needs you, failed, working and waiting"|title="Needs you, failed, working and waiting"[^>]*aria-pressed="true"/);
  });
  it("draws no lens switch, no state chip, no breadcrumb and no Waits-on toggle", () => {
    const out = lenses();
    // AMR-21 added Map | List, so ">List<" is no longer a retired lens switch.
    for (const gone of [">Board<", ">Graph<", "data-agent-chip", "data-agent-crumbs", "Waits on<", "Fold all", "All agents", "data-agent-overview"]) {
      expect(out).not.toContain(gone);
    }
  });
  // The questions arrive after a read, so the server render holds no pager.
  it("shows Needs you N, with back and next, only when a question waits", () => {
    expect(lenses()).not.toContain("data-agent-question-pager");
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    expect(source).toContain("{stops.length > 0 ? (");
    expect(source).toContain("<span className={LAYOUT_WORD}>{NEEDS_YOU}</span> {stops.length}");
    for (const way of ["goQuestion(-1)", "goQuestion(1)"]) expect(source).toContain(way);
  });
  it("opens the legend from one button, and keeps it shut at the start", () => {
    const source = readFileSync(new URL("./AgentGraphLens.tsx", import.meta.url), "utf-8");
    expect(source).toContain("{legend ? <Legend /> : null}");
    expect(source).toContain('e.key === "Escape" && legend');
    expect(source).toContain("useState(false);\n  const [hover");
    expect(typeof Legend).toBe("function");
  });
});

describe("the map on the canvas", () => {
  it("draws the one map for each state of the switch", () => {
    for (const initialMode of ["active", "all"] as const) {
      const out = lenses({ initialMode });
      expect(out).toContain('data-agent-graph=""');
      expect(out).toContain('data-agent-lenses="map"');
    }
  });
  it("draws the empty words for a map with no session", () => {
    expect(lenses({ read: { kind: "ready", map: mapOf([]) } })).toContain("Nothing here.");
  });
  it("says that no agent is yours for Me with none", () => {
    const out = lenses({ viewerEmail: "nobody@x.test", initialPerson: "me" });
    expect(out).toContain(NO_AGENT_OF_YOURS);
    expect(out).not.toContain('data-agent-graph=""');
  });
  it("draws only my agents for Me, and nobody for Me with no address", () => {
    expect(lenses({ viewerEmail: "ben@x.test", initialPerson: "me" })).toContain('data-agent-graph=""');
    expect(lenses({ viewerEmail: "", initialPerson: "me" })).toContain(NO_AGENT_OF_YOURS);
  });
  it("changes no filter of the phone view from the details", () => {
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    expect(source).toContain('!phone && next.kind === "session" ? goToSession(next.id)');
  });
  it("opens a session of the details through the way to its card", () => {
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    expect(source).toContain('? goToSession(next.id) : setSelection(next))}');
  });
  it("draws untrusted names as text", () => {
    const map = fleet();
    map.sessions[0].name = "<img src=x onerror=1>";
    expect(lenses({ read: { kind: "ready", map }, phone: true })).not.toContain("<img src=x");
  });
  it("reads no session on the first draw", () => {
    const readSession = vi.fn();
    lenses({ readSession, read: { kind: "ready", map: splitFleet() } });
    expect(readSession).not.toHaveBeenCalled();
  });
  it("builds and draws 500 agents within two seconds on a loaded box", () => {
    const from = performance.now();
    lenses({ read: { kind: "ready", map: workingFleet(500) } });
    // A server render. The browser time (under 1 s) is in the AMR-5 captures.
    expect(performance.now() - from).toBeLessThan(2000);
  });
});

describe("the empty state (decision G6)", () => {
  const quiet = mapOf([session("a", { state: "quiet" }), session("b", { state: "done" })]);
  it("says that no agent works now, and offers them all", () => {
    const out = lenses({ read: { kind: "ready", map: quiet } });
    expect(out).toContain(NO_AGENT_WORKS);
    expect(out.replace(/<[^>]*>|<!-- -->/g, "")).toContain("Show all 2");
    expect(out).not.toContain('data-agent-graph=""');
  });
  it("draws the map under All", () => {
    const out = lenses({ read: { kind: "ready", map: quiet }, initialMode: "all" });
    expect(out).not.toContain(NO_AGENT_WORKS);
    expect(out).toContain('data-agent-graph=""');
  });
});

describe("the phone view", () => {
  it("never draws the map or the toolbar", () => {
    const out = lenses({ phone: true });
    expect(out).toContain("data-agent-phone");
    expect(out).not.toContain("data-agent-graph");
    expect(out).not.toContain('role="toolbar"');
  });
  it("draws four counts, the idle link and the people with their squares on the first screen", () => {
    const out = phone();
    for (const state of ["you", "failed", "working", "waiting"]) expect(out).toContain(`data-agent-phone-tile="${state}"`);
    expect(out).toContain("2 idle");
    expect(out).toContain('data-agent-square="you"');
    expect(out).toContain("ben@x.test");
    expect(out).not.toContain("data-agent-session=");
  });
  it("draws the one question list when it is on, and none when it is off", () => {
    expect(phone({ questionsOn: true })).toContain("data-questions");
    expect(phone()).not.toContain("data-questions");
  });
  it("names the sessions that no orchestrator started (G7)", () => {
    const out = phone({ initialPath: [{ kind: "person", person: "ana@x.test" }] });
    expect(out).toContain("Started directly");
    // AMR-5c: a touch screen shows no `title`, so the tip is a line of the row.
    expect(out).toContain(">Sessions that a person started, not an orchestrator.</span>");
    expect(out).not.toContain("No orchestrator");
  });
  it("draws one level: the orchestrators of a person, then their sessions", () => {
    const person = phone({ initialPath: [{ kind: "person", person: "ana@x.test" }] });
    expect(person).toContain("Orchestrator boss");
    expect(person).toContain("data-agent-phone-back");
    const group = phone({
      initialPath: [
        { kind: "person", person: "ana@x.test" },
        { kind: "group", person: "ana@x.test", key: "ana@x.test|boss" },
      ],
    });
    expect(group).toContain("lane-a");
    expect(group).toContain('data-agent-phone-section="waiting"');
    expect(group).toContain('aria-label="1 idle"');
  });
});

describe("the run that the details open on", () => {
  it("is the run that asks, not the newest one", () => {
    const map = mapOf(
      [session("s", { state: "waiting_on_person" })],
      [run("new", "s", { age: 1 }), run("ask", "s", { state: "awaiting", age: 900 })],
    );
    expect(firstRun(buildLensModel(map).sessions[0])?.run_id).toBe("ask");
  });
  it("is the newest run when none asks, and none with no run", () => {
    const map = mapOf([session("s")], [run("old", "s", { age: 900 }), run("new", "s", { age: 1 })]);
    expect(firstRun(buildLensModel(map).sessions[0])?.run_id).toBe("new");
    expect(firstRun({ runs: [] })).toBeNull();
  });
});

describe("a question of another member (EA3-50)", () => {
  it("reads Waiting for them, and no card needs the viewer", () => {
    const out = lenses({ viewerEmail: "ana@x.test", phone: true });
    expect(out).not.toContain('data-agent-square="you"');
    expect(lenses({ phone: true })).toContain('data-agent-square="you"');
  });
  it("never reads Needs you on a run in the details", () => {
    const details = (email: string) =>
      renderToStaticMarkup(
        createElement(AgentDetails, {
          model: buildLensModel(fleet(), new Map(), { email }),
          selection: { kind: "session", id: "lane-b" },
          onSelect: () => {},
          onOpenTask: () => {},
          nameOf: (e: string) => e,
          nowMs: NOW,
        }),
      );
    expect(details("ana@x.test")).not.toContain("Needs you");
    expect(details("ana@x.test")).toContain("Waiting for Ben");
    expect(details(BEN.email)).toContain("Needs you");
  });
  // No DOM runs in this suite, so the pin is read from the source.
  it("pins the first run of the details, so a re-read does not swap the panel", () => {
    const source = readFileSync(new URL("./AgentDetails.tsx", import.meta.url), "utf-8");
    expect(source).toContain("useState<string | null>(() => firstRun(session)?.run_id ?? null)");
    // AMR-4: the rows come from the read of the session, else from the map.
    expect(source).toContain("runs.find((r) => r.run_id === picked) ?? firstRun({ runs })");
  });
});

describe("the view of the graph", () => {
  it("starts a tall graph at its top, at a readable size", () => {
    const view = startViewport([{ x: 0, y: 0, w: 900, h: 3000 }], { width: 1000, height: 600 });
    expect(view.zoom).toBe(0.85);
    expect(view.y).toBeCloseTo(24 * 0.85);
  });
  it("never starts wider than the box", () => {
    expect(startViewport([{ x: 0, y: 0, w: 1952, h: 100 }], { width: 1000, height: 600 }).zoom).toBeCloseTo(0.5);
  });
  it("pans a selected node past the right edge into view, and leaves a visible one", () => {
    expect(panToShow({ x: 500, w: 300 }, { x: 0, zoom: 1 }, 600)).toBe(-224);
    expect(panToShow({ x: 100, w: 300 }, { x: 0, zoom: 1 }, 600)).toBeNull();
  });
});

describe("the person column stays inside the box (AMR-5e)", () => {
  const box = { width: 1440, height: 800 };
  const first = [
    { x: 0, y: 0, w: 240, h: 90 },
    { x: 320, y: 0, w: 1560, h: 90 },
  ];
  // A refresh puts a wider person card in the left column: the graph grows to the left.
  const grown = [
    { x: -180, y: 0, w: 420, h: 90 },
    { x: 320, y: 0, w: 1560, h: 90 },
  ];
  const key = "ana|people||";

  it("cuts the person card when the old view meets the grown graph", () => {
    const view = startViewport(first, box);
    expect(leftClipped(first, view)).toBe(false);
    expect(leftClipped(grown, view)).toBe(true);
  });
  it("sets the first view again under the same key, and then the card is whole", () => {
    const view = startViewport(first, box);
    expect(startAgain({ key, left: 0 }, key, grown, view)).toBe(true);
    expect(leftClipped(grown, startViewport(grown, box))).toBe(false);
  });
  it("moves nothing when the left edge is the same, or when the change cuts nothing", () => {
    const view = startViewport(first, box);
    expect(startAgain({ key, left: 0 }, key, first, view)).toBe(false);
    const wider = [{ x: -2, y: 0, w: 242, h: 90 }, first[1]];
    expect(startAgain({ key, left: 0 }, key, wider, view)).toBe(false);
  });
  it("always starts on the first draw and on a new key", () => {
    const view = { x: 0, y: 0, zoom: 1 };
    expect(startAgain(null, key, first, view)).toBe(true);
    expect(startAgain({ key, left: 0 }, "ben|people||", first, view)).toBe(true);
    expect(startAgain(null, key, [], view)).toBe(false);
  });
});

describe("a long machine name in the Health line (AMR-20)", () => {
  it("cuts the name, keeps the whole name in the tip, and never wraps the fact", () => {
    const long = "build-farm-eu-west-2-node-17.internal.example.company.com";
    const m = buildLensModel(fleet(), new Map(), BEN);
    const sessions = m.sessions.map((s, i) => ({ ...s, host: i === 0 ? long : "metorite-home", state: "working" as const, lastAt: "2026-11-26T11:59:00Z" }));
    const groups = programStrip(sessions, batonBoard(sessions, NOW), { nowMs: NOW });
    const out = renderToStaticMarkup(createElement(AgentProgramStrip, { groups }));
    const tag = out.match(new RegExp(`<span[^>]*data-agent-program-fact="machine:${long.replace(/\./g, "\\.")}"[^>]*>`))![0];
    expect(tag).toContain(`title="${long}"`);
    expect(tag).toContain("whitespace-nowrap");
    expect(out).toContain(`${long.slice(0, 24)}…`);
    expect(out).not.toContain(`>${long} `);
    // A short name is whole, with no tip.
    expect(out).toMatch(/data-agent-program-fact="machine:metorite-home"(?![^>]*title=)[^>]*>metorite-home /);
  });
});

describe("the program strip and the ended fold (AMR-10)", () => {
  const ended = (over: Partial<AgentLensesProps> = {}) =>
    lenses({ read: { kind: "ready", map: endedFleet() }, nowMs: BATON_NOW, initialMode: "all", ...over });
  /** The two forms of the map line: the wrapping row (md and wider) and the ScrollStrip (under md). */
  const forms = (out: string) => {
    const line = out.slice(out.indexOf('data-agent-program="map"'), out.indexOf('data-agent-graph=""'));
    const scroll = line.indexOf('data-agent-program-line="scroll"');
    return { wrap: line.slice(line.indexOf('data-agent-program-line="wrap"'), scroll), scroll: line.slice(scroll) };
  };
  const ALL_FACTS = ["working", "ci", "merge", "people", "main", "quota", "disk", "orch"];
  it("draws the strip between the toolbar and the map, with every group", () => {
    const out = ended();
    const strip = out.indexOf('data-agent-program="map"');
    expect(strip).toBeGreaterThan(out.indexOf('role="toolbar"'));
    expect(strip).toBeLessThan(out.indexOf('data-agent-graph=""'));
    // Flow today and Plan have no data today. The map line still draws them, with a dim "—".
    for (const key of ["now", "health", "flow", "plan"]) expect(out).toContain(`data-agent-program-group="${key}"`);
  });
  it("wraps the map line at md and wider, and scrolls it under md", () => {
    const { wrap, scroll } = forms(ended());
    // At md and wider: a row that wraps, with no ScrollStrip, so no fact hides behind an arrow.
    const out = ended();
    expect(out).toContain(
      '<div role="group" aria-label="Delivery and health" data-agent-program-line="wrap" class="hidden flex-wrap items-center gap-x-5 gap-y-1 md:flex">',
    );
    expect(wrap).not.toContain("overflow-x-auto");
    // Under md: the one ScrollStrip, which never wraps.
    expect(scroll).toContain('class="flex md:hidden"');
    expect(scroll).toContain("overflow-x-auto");
    expect(scroll).toContain("flex-nowrap");
    // A dot ends the span of its fact, so a wrapped line never starts with a dot.
    const now = wrap.slice(wrap.indexOf('data-agent-program-group="now"'));
    expect(now).toContain('<span aria-hidden="true" class="text-muted-foreground">·</span></span>');
    expect(now).not.toContain('gap-x-1.5"><span aria-hidden="true" class="text-muted-foreground">·');
  });
  it("puts Now first, as the phone does, and draws each \"—\" fact dim in its place with no tail", () => {
    const out = ended();
    for (const form of Object.values(forms(out))) {
      const order = [...form.matchAll(/data-agent-program-group="(\w+)"/g)].map((m) => m[1]);
      expect(order).toEqual(["now", "health", "flow", "plan"]);
      for (const key of ALL_FACTS) expect(form).toContain(`data-agent-program-fact="${key}"`);
      // Merge queue has no data: it reads a dim "—" between On CI and Waits on people.
      expect(form).toContain(
        'data-agent-program-fact="merge" class="whitespace-nowrap text-muted-foreground">Merge queue <span aria-hidden="true">—</span>',
      );
      expect(form.indexOf('data-agent-program-fact="ci"')).toBeLessThan(form.indexOf('data-agent-program-fact="merge"'));
      expect(form.indexOf('data-agent-program-fact="merge"')).toBeLessThan(form.indexOf('data-agent-program-fact="people"'));
      expect(form).not.toContain("data-agent-program-missing");
      expect(form).not.toContain("No data yet:");
    }
    const phoneOut = phone({ model: buildLensModel(endedFleet(), new Map(), BEN), nowMs: BATON_NOW });
    const list = phoneOut.slice(phoneOut.indexOf('data-agent-program="phone"'));
    expect([...list.matchAll(/data-agent-program-group="(\w+)"/g)].map((m) => m[1]).slice(0, 4)).toEqual(["now", "health", "flow", "plan"]);
  });
  it("draws no strip while the read loads, fails or is dark", () => {
    for (const read of [{ kind: "loading" }, { kind: "error" }, { kind: "dark" }] as const) {
      expect(lenses({ read })).not.toContain("data-agent-program");
    }
  });
  it("puts the pill in the toolbar, folded, with the count", () => {
    const bar = toolbar(ended());
    expect(bar).toContain('data-agent-ended-fold="folded"');
    expect(bar).toContain(endedPillText(2));
    expect(bar).toContain('aria-pressed="false"');
  });
  it("draws no pill when nothing ended", () => {
    expect(lenses()).not.toContain("data-agent-ended-fold");
  });
  it("gives the phone the same four groups as a list", () => {
    const out = phone({ model: buildLensModel(endedFleet(), new Map(), BEN), nowMs: BATON_NOW });
    expect(out).toContain('data-agent-program="phone"');
    for (const key of ["flow", "now", "health", "plan"]) expect(out).toContain(`data-agent-program-group="${key}"`);
    // The phone has no map to filter, so no number is a button.
    const list = out.slice(out.indexOf('data-agent-program="phone"'), out.indexOf("data-agent-phone-rail"));
    expect(list).not.toContain("<button");
    expect(list).toContain('data-agent-program-fact="merge"');
    // Every group, and every fact of a group with data, with no tail. A group
    // with no data reads its label and one "—".
    for (const key of ["working", "ci", "merge", "people", "main", "quota", "disk", "orch"]) {
      expect(list).toContain(`data-agent-program-fact="${key}"`);
    }
    expect(list).not.toContain("data-agent-program-missing");
    // A dot ends the span of its fact, so a wrapped line never starts with a dot.
    expect(list).toContain('<span aria-hidden="true" class="text-muted-foreground">·</span></span>');
    expect(list).not.toContain('gap-x-1.5"><span aria-hidden="true" class="text-muted-foreground">·');
  });
});

describe("the whole map (AMR-7)", () => {
  it("puts Collapse all and Expand all beside the switch under Active and All (AMR-23)", () => {
    const all = toolbar(lenses({ initialMode: "all" }));
    expect(all).toContain(`aria-label="${COLLAPSE_ALL}"`);
    expect(all).toContain(`aria-label="${EXPAND_ALL}"`);
    expect(all.indexOf(COLLAPSE_ALL)).toBeGreaterThan(all.indexOf('aria-label="Agents shown"'));
    const active = toolbar(lenses());
    expect(active).toContain(`aria-label="${COLLAPSE_ALL}"`);
    expect(active).toContain(`aria-label="${EXPAND_ALL}"`);
  });
  it("adds the scale group to the one strip under Active and All, first in the line (AMR-23)", () => {
    const out = lenses({ initialMode: "all" });
    const line = out.slice(out.indexOf('data-agent-program="map"'), out.indexOf('data-agent-graph=""'));
    expect(line).toContain('data-agent-program-scale=""');
    expect(line.indexOf("data-agent-program-scale")).toBeLessThan(line.indexOf("data-agent-program-group"));
    // Both forms hold it first: the wrap row at md and wider, and the ScrollStrip under md.
    expect(line.split("data-agent-program-scale").length - 1).toBe(2);
    const wrapRow = line.slice(line.indexOf('data-agent-program-line="wrap"'), line.indexOf('data-agent-program-line="scroll"'));
    const scrollRow = line.slice(line.indexOf('data-agent-program-line="scroll"'));
    for (const row of [wrapRow, scrollRow]) {
      expect(row.indexOf("data-agent-program-scale")).toBeGreaterThan(-1);
      expect(row.indexOf("data-agent-program-scale")).toBeLessThan(row.indexOf('data-agent-program-group="now"'));
    }
    expect(line).not.toContain("data-agent-program-missing");
    for (const key of ["people", "machines", "orchestrators", "agents", "subagents", "working"]) {
      expect(line).toContain(`data-agent-scale-fact="${key}"`);
    }
    // Each number is a text button: it opens the map to its level, or narrows it.
    expect(line).toMatch(/<button[^>]*data-agent-scale-fact="machines"/);
    // One strip: no second strip of the map.
    expect(out.split('data-agent-program="map"').length - 1).toBe(1);
    // AMR-23: Active draws the whole map, so it holds the scale group too, in the one strip.
    const active = lenses();
    expect(active).toContain("data-agent-program-scale");
    expect(active.split('data-agent-program="map"').length - 1).toBe(1);
  });
  it("offers Group by machine under Active and All, ON by default, and draws the machine level (AMR-20d, AMR-23)", () => {
    const all = toolbar(lenses({ initialMode: "all" }));
    expect(all).toMatch(/data-agent-group-machine=""[^>]*>\s*<button[^>]*role="switch"[^>]*aria-checked="true"[^>]*aria-label="Group by machine"/);
    expect(toolbar(lenses())).toMatch(/data-agent-group-machine=""[^>]*>\s*<button[^>]*role="switch"[^>]*aria-checked="true"[^>]*aria-label="Group by machine"/);
    expect(lenses({ initialMode: "active", initialLayout: "list" })).toContain('data-agent-outline-row="machine"');
    // A static render draws no node of the canvas, so List shows the tree of the canvas (`shape`).
    expect(lenses({ initialMode: "all", initialLayout: "list" })).toContain('data-agent-outline-row="machine"');
    // A choice of OFF draws no machine level.
    const off = lenses({ initialMode: "all", initialByMachine: false });
    expect(toolbar(off)).toMatch(/data-agent-group-machine=""[^>]*>\s*<button[^>]*role="switch"[^>]*aria-checked="false"/);
    expect(lenses({ initialMode: "all", initialLayout: "list", initialByMachine: false })).not.toContain('data-agent-outline-row="machine"');
    // The canvas reads the same choice.
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    expect(source).toContain("(whole ? { folds: treeFolds, subs: treeSubs, failed: treeFailed, byMachine } : null)");
  });
  it("says how to fix 'Machine not named' as text on the desktop List row (AMR-20d)", () => {
    // The fleet sends no host, so each person has one "Machine not named" row.
    const out = lenses({ initialMode: "all", initialLayout: "list" });
    expect(out).toContain(`data-agent-machine-hint="">${NO_MACHINE_HINT}</span>`);
    expect(NO_MACHINE_HINT).toContain("claim_task");
  });
  it("opens the map to the machine level from 'N machines', and turns the switch on when it is off (AMR-20d)", () => {
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    const scale = source.slice(source.indexOf("const onScale = useCallback"), source.indexOf("const scale = useMemo"));
    expect(scale).toContain("openToLevel(");
    // The click keeps its choice, as the switch does.
    expect(scale).toContain("if (next.byMachine !== byMachine) pickByMachine(next.byMachine)");
    const chip = source.slice(source.indexOf("const onMachine = useCallback"), source.indexOf("/** Unfolds the way to a session"));
    expect(chip).toContain("setSelection(machineSelection(s))");
  });
  it("never changes the scope on a click of a node", () => {
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    const pick = source.slice(source.indexOf("const onPick = useCallback"), source.indexOf("/** Unfolds the way to a session"));
    expect(pick).toContain("setSelection");
    expect(pick).not.toMatch(/setPerson|keep\(|setMode|setFind/);
  });
  it("makes exactly one read for each refresh: the tree under Active and under All (AMR-23)", async () => {
    const read = vi.fn(async (q: AgentMapQuery) => (agentMapQuery(q) ? fleet() : null));
    const pid = "0b1c2d3e-0000-4000-8000-000000000001";
    await refreshMap(mapDetail(true), { projectId: pid }, read);
    expect(read).toHaveBeenCalledTimes(1);
    expect(agentMapQuery(read.mock.calls[0][0])).toBe(`shape=map&project_id=${pid}&detail=tree`);
    // Active draws the whole map of the live agents, so it reads the tree too, and never the summary.
    await refreshMap(mapDetail(true), { projectId: pid }, read);
    expect(read).toHaveBeenCalledTimes(2);
    expect(agentMapQuery(read.mock.calls[1][0])).toBe(`shape=map&project_id=${pid}&detail=tree`);
    await refreshMap(mapDetail(false), { showQuiet: true }, read);
    expect(agentMapQuery(read.mock.calls[2][0])).toBe("shape=map&show_quiet=true");
    expect(read).toHaveBeenCalledTimes(3);
  });
});

describe("the phone outline (AMR-7 item 10)", () => {
  it("draws the outline under All on a phone, with chevrons and the fold buttons", () => {
    const out = lenses({ phone: true, initialMode: "all" });
    expect(out).toContain('data-agent-outline=""');
    expect(out).toContain('role="tree"');
    expect(out).toContain('data-agent-outline-row="person"');
    // AMR-20d: the machine row by default. The switch "Group by machine" sits at the top, on.
    expect(out).toContain('data-agent-outline-row="machine"');
    expect(out).toMatch(/data-agent-outline-group-machine=""[^>]*>\s*<button[^>]*role="switch"[^>]*aria-checked="true"[^>]*aria-label="Group by machine"/);
    // A "Machine not named" row says how to fix it as text: a phone has no hover.
    expect(out).toContain(`data-agent-machine-hint="">${NO_MACHINE_HINT}</span>`);
    // A choice of OFF draws no machine row.
    const off = lenses({ phone: true, initialMode: "all", initialByMachine: false });
    expect(off).not.toContain('data-agent-outline-row="machine"');
    expect(off).toMatch(/data-agent-outline-group-machine=""[^>]*>\s*<button[^>]*role="switch"[^>]*aria-checked="false"/);
    expect(out).toContain('data-agent-outline-row="orch"');
    expect(out).toContain("data-agent-outline-chevron");
    expect(out).toContain('aria-label="Collapse all"');
    expect(out).toContain('aria-label="Expand all"');
    expect(out).not.toContain("data-agent-graph");
    expect(out).not.toContain('role="toolbar"');
  });
  it("keeps the count of a row inside the row, and gives each name an overflow tip (task 4341)", () => {
    const out = lenses({ phone: true, initialMode: "all" });
    // Every row count is in the bounded, wrapping column. None keeps `shrink-0` and no wrap.
    const counts = (out.match(/class="[^"]*ml-auto[^"]*text-\[11px\][^"]*"/g) ?? []).filter((c) => !c.includes("whitespace-nowrap"));
    expect(counts.length).toBeGreaterThan(0);
    for (const c of counts) {
      expect(c).toContain("max-w-[60%]");
      expect(c).toContain("min-w-[5rem]");
      expect(c).toContain("[overflow-wrap:anywhere]");
      expect(c).not.toContain("shrink-0");
    }
    expect(COUNT_CLASS).toContain("max-w-[60%]");
    // A count never shrinks to a column of one letter, even beside a team chip and a long name.
    expect(COUNT_CLASS).toContain("min-w-[5rem]");
    expect(COUNT_CLASS).not.toContain("min-w-0");
    // The name of a person row cuts with an ellipsis, so a long name leaves room for the count.
    const person = out.slice(out.indexOf('data-agent-outline-row="person"'));
    expect(person.slice(0, person.indexOf("</li>"))).toMatch(/class="truncate [^"]*font-semibold/);
  });
  it("never wraps a status, and lets the topology chip give way first (task 4341, metorite-78)", () => {
    // A status cell is no-wrap and never shrinks, so "Working" cannot break into W / or / ki / n / g.
    expect(STATUS_CLASS).toContain("whitespace-nowrap");
    expect(STATUS_CLASS).toContain("shrink-0");
    expect(STATUS_CLASS).not.toContain("[overflow-wrap:anywhere]");
    expect(STATUS_CLASS).not.toContain("max-w-");
    // The chip is the part that gives way: it may shrink, cuts with an ellipsis, and has a max width.
    expect(TEAM_CHIP_CLASS).toContain("shrink");
    expect(TEAM_CHIP_CLASS).not.toContain("shrink-0");
    expect(TEAM_CHIP_CLASS).toContain("truncate");
    expect(TEAM_CHIP_CLASS).toContain("min-w-0");
    expect(TEAM_CHIP_CLASS).toMatch(/max-w-\[\d+%\]/);
    // In the drawn outline: every cell that holds only a status uses the status class, and every chip
    // carries its whole name in a title.
    const out = lenses({ phone: true, initialMode: "all" });
    const statusCells = out.match(/<span class="[^"]*whitespace-nowrap[^"]*"[^>]*>(Working|Waiting|Idle|Done|Quiet|Failed|Needs you|Open|Queued|Running)/g) ?? [];
    for (const c of statusCells) {
      expect(c).toContain("shrink-0");
      expect(c).not.toContain("max-w-[60%]");
    }
    for (const chip of out.match(/<span[^>]*data-agent-outline-team="[^"]*"[^>]*>/g) ?? []) {
      expect(chip).toContain('title="');
      expect(chip).toContain("truncate");
      expect(chip).not.toContain("shrink-0");
    }
  });
  it("keeps the level view under Active, with the switch to reach the outline", () => {
    const out = lenses({ phone: true });
    expect(out).not.toContain("data-agent-outline");
    expect(out).toContain('aria-label="Agents shown"');
  });
  it("draws untrusted names as text in the outline", () => {
    const map = fleet();
    map.sessions[0].name = "<img src=x onerror=1>";
    expect(lenses({ read: { kind: "ready", map }, phone: true, initialMode: "all" })).not.toContain("<img src=x");
  });
});

describe("the + marks follow the cut of the tree read (AMR-7)", () => {
  const scaleLine = (out: string) => out.slice(out.indexOf("data-agent-program-scale"), out.indexOf('data-agent-program-group="now"'));
  it("puts no + on any count when the per-session cap cut only sub-agents", () => {
    const map = { ...fleet(), truncated: true, cut: { sessions: 0, subagents: 4 } };
    const out = lenses({ read: { kind: "ready", map }, initialMode: "all" });
    const line = scaleLine(out);
    expect(line).not.toMatch(/\d\+ (people|person|machines?|orchestrators?|agents?)\b/);
    expect(line).toMatch(/\d\+ subagents?/);
    // The Now counts of the program strip read no + either.
    const now = out.slice(out.indexOf('data-agent-program-group="now"'));
    expect(now.slice(0, now.indexOf("</div>"))).not.toContain("+");
  });
  it("puts + on the session counts when the read left out sessions", () => {
    const map = { ...fleet(), truncated: true, cut: { sessions: 3, subagents: 0 } };
    const line = scaleLine(lenses({ read: { kind: "ready", map }, initialMode: "all" }));
    expect(line).toMatch(/\d\+ agents/);
    expect(line).not.toMatch(/\d\+ subagents?/);
  });
});

describe("a failed or a changing read keeps the switch (AMR-7)", () => {
  it("keeps the switch and Read again on the error view", () => {
    const onRefresh = vi.fn();
    const out = lenses({ read: { kind: "error" }, initialMode: "all", onRefresh });
    expect(out).toContain('data-agent-lenses="error"');
    expect(out).toContain('aria-label="Agents shown"');
    expect(out).toContain("The map did not load.");
    expect(out).toContain(">Read again<");
  });
  it("draws the summary that stands in for a failed tree, with the switch, the note and Read again", () => {
    const out = lenses({ read: { kind: "ready", map: fleet(), treeFailed: true }, initialMode: "all", onRefresh: () => {} });
    expect(out).toContain('data-agent-tree-failed=""');
    expect(out).toContain(TREE_FAILED_COPY);
    expect(out).toContain(">Read again<");
    expect(out).toContain('aria-label="Agents shown"');
    expect(out).toContain('data-agent-graph=""');
    // The whole map draws: its fold buttons are there.
    expect(out).toContain('aria-label="Collapse all"');
  });
  it("keeps the last map, the toolbar and the switch while a new choice loads, with a small cue", () => {
    const out = lenses({ read: { kind: "ready", map: fleet(), stale: true }, initialMode: "all" });
    expect(out).toContain('data-agent-loading-cue=""');
    expect(out).toContain('role="toolbar"');
    // The cue sits inline in the toolbar, beside the switch: it adds no row above the canvas.
    expect(toolbar(out)).toContain('data-agent-loading-cue=""');
    expect(out).not.toContain("data-agent-read-note");
    expect(out).toContain('data-agent-graph=""');
    expect(out).not.toContain('data-agent-lenses="loading"');
    expect(lenses()).not.toContain("data-agent-loading-cue");
  });
  it("says the tree did not load on the phone outline too", () => {
    const out = lenses({ read: { kind: "ready", map: fleet(), treeFailed: true }, initialMode: "all", phone: true, onRefresh: () => {} });
    expect(out).toContain('data-agent-outline=""');
    expect(out).toContain(TREE_FAILED_COPY);
  });
});

describe("AMR-20c: 'N machines' agrees with the Health line of the drawn view (task 4418)", () => {
  /** An orchestrator on one host, and its lanes on three other hosts. One lane host is quiet. */
  const spread = () => {
    const long = "build-farm-eu-west-2-node-17.internal.example.company.com";
    const on = (host: string, over: Record<string, unknown> = {}) => ({ host, host_kind: "server", host_source: "reported", ...over });
    return mapOf(
      [
        session("boss", on(long)),
        session("lane-1", on("Ingenuity")),
        session("lane-2", on("metorite-home")),
        session("lane-3", on("aroh-dev-1", { state: "quiet" })),
      ],
      [run("r-boss", "boss")],
      ["lane-1", "lane-2", "lane-3"].map((to) => ({ from: "boss", to })),
    );
  };
  /** One host name: one agent sends its kind and a checked source, two do not. */
  const twin = () =>
    mapOf(
      [
        session("boss", { host: "metorite-home", host_kind: "server", host_source: "checked" }),
        session("lane-1", { host: "metorite-home", host_source: "reported" }),
        session("lane-2", { host: "Metorite-Home" }),
      ],
      [run("r-boss", "boss")],
      ["lane-1", "lane-2"].map((to) => ({ from: "boss", to })),
    );
  const healthOf = (out: string) => {
    const line = out.slice(out.indexOf('data-agent-program-group="health"'));
    const named = [...line.slice(0, line.indexOf('data-agent-program-fact="quota"')).matchAll(/data-agent-program-fact="(machine[^"]*)"[^>]*>([^<]*)</g)];
    return named.map((m) => m[2]);
  };
  const draw = (map: ReturnType<typeof spread>, initialMode: "all" | "active") => {
    const out = lenses({ read: { kind: "ready", map }, initialMode });
    const line = out.slice(out.indexOf('data-agent-program-line="wrap"'), out.indexOf('data-agent-program-line="scroll"'));
    return { line, health: healthOf(line) };
  };
  it("counts 4 machines under All, names the 3 live ones and puts the quiet one in '+1'", () => {
    const { line, health } = draw(spread(), "all");
    expect(line).toMatch(/data-agent-scale-fact="machines"[^>]*>(?:<[^>]*>)*4 machines</);
    expect(health).toHaveLength(4);
    expect(health.at(-1)).toBe("+1");
    expect(line).toMatch(/data-agent-program-fact="machines:more"[^>]*title="aroh-dev-1"/);
    expect(line).not.toContain("0 live");
  });
  it("keeps the Health line of Active to the machines with a live session", () => {
    const { line, health } = draw(spread(), "active");
    expect(health).toHaveLength(3);
    expect(line).not.toContain("aroh-dev-1");
  });
  it("reads one host name as one machine under All, under Active and on the phone line", () => {
    const all = draw(twin(), "all");
    expect(all.line).toMatch(/data-agent-scale-fact="machines"[^>]*>(?:<[^>]*>)*1 machine</);
    expect(all.health).toEqual(["metorite-home 3 live"]);
    expect(draw(twin(), "active").health).toEqual(["metorite-home 3 live"]);
    const onPhone = phone({ model: buildLensModel(twin(), new Map(), BEN) });
    expect(healthOf(onPhone)).toEqual(["metorite-home 3 live"]);
  });
  it("lists in the details of a person and of the root the machines of their rollup", () => {
    const map = mapOf(
      [
        session("a1", { host: "metorite-home", host_kind: "server" }),
        session("a2", { host: "Metorite-Home", state: "quiet" }),
        session("a3", { host: "old-box", state: "done", last_at: "2026-11-20T10:00:00Z" }),
        session("a4", {}),
        session("b1", { person: "ben@x.test", host: "bens" }),
      ],
      [],
    );
    const m = buildLensModel(map, new Map(), BEN);
    const shown = wholeTree(m, { person: "", ended: { ids: new Set(["a3"]), open: false } }).sessions;
    const dock = (selection: LensSelection, mapSessions?: typeof shown) => {
      const out = renderToStaticMarkup(
        createElement(AgentDetails, { model: m, selection, mapSessions, onSelect: () => {}, onOpenTask: () => {}, nameOf: (e: string) => e, nowMs: NOW }),
      );
      return out.slice(out.indexOf(">Machines<")).match(/<dd[^>]*>([^<]*)</)![1];
    };
    // Under All: one spelling, the idle host in, the ended host out.
    expect(dock({ kind: "person", person: "ana@x.test" }, shown)).toBe("metorite-home, and agents with no machine named");
    expect(dock({ kind: "root", person: "" }, shown).split(", ").sort()).toEqual(["and agents with no machine named", "bens", "metorite-home"]);
    expect(dock({ kind: "person", person: "ben@x.test" }, shown)).toBe("bens");
    expect(dock({ kind: "person", person: "ben@x.test" }, [])).toBe("None");
    // Under Active the map has no count: the sessions of the node, with the same helper.
    expect(dock({ kind: "person", person: "ana@x.test" })).toContain("old-box");
    expect(dock({ kind: "person", person: "ana@x.test" }).toLowerCase().split("metorite-home")).toHaveLength(2);
  });
  it("hands the sessions of the map to the details", () => {
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    expect(source).toContain("mapSessions={shape?.sessions}");
  });
});

describe("the Machines button (MCAP-3)", () => {
  it("shows with a count when the read is ready, and not when it answers 404", () => {
    const row = { connection_id: "c1", member_email: "ana@x.test", reported_at: "2026-11-26T11:59:00Z", offline: false };
    const ready = { kind: "ready" as const, data: { machines: [row as never], offline_after_s: 180, truncated: false } };
    expect(lenses({ machinesRead: ready })).toContain("Machines (1)");
    expect(lenses({ machinesRead: { kind: "off" } })).not.toContain("data-agent-machines-button");
  });
});

describe("the Idle work half of the pill (IDLE-6c)", () => {
  const row = (offline: boolean, idle_counts: Record<string, unknown>) =>
    ({ connection_id: offline ? "c2" : "c1", member_email: "ana@x.test", reported_at: "2026-11-26T11:59:00Z", offline, idle_counts }) as never;
  const read = (machines: never[]) => ({ kind: "ready" as const, data: { machines, offline_after_s: 180, truncated: false } });
  it("draws the count beside the Ended pill, as no button", () => {
    const out = lenses({ machinesRead: read([row(false, { S1: { did: 4, would: 3 } }), row(true, { S2: { did: 0, would: 9 } })]) });
    expect(out).toContain("Idle work (3)");
    expect(out).toMatch(/<span[^>]*data-agent-idle-work/);
  });
  it("draws no half on a 404, an empty read, an all-offline read, or a failed read, and never 0", () => {
    for (const machinesRead of [{ kind: "off" }, { kind: "error" }, { kind: "loading" }, read([]), read([row(true, { S1: { did: 0, would: 5 } })]), read([row(false, {})])] as never[]) {
      const out = lenses({ machinesRead });
      expect(out).not.toContain("data-agent-idle-work");
      expect(out).not.toContain("Idle work");
    }
  });
});
