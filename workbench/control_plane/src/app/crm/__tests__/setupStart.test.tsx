// CRM-SET SET-2 (task 6265): the start panel, the entry points and the Next steps.
// `crm_conversational.md` §15.5 SET-2: 1. an empty CRM shows the panel, and
// "I'll set it up myself" closes it for good. 2. Each entry point opens the same
// setup thread. 3. Next steps cards are optional and show no score.
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const open = vi.fn();
vi.mock("@/lib/shell/assistant", () => ({ openAssistant: (o: unknown) => open(o) }));

import { SetupStartCard } from "../components/SetupStart";
import { IMPROVE_ASK, SETUP_ASK, helpNames, nextSteps, setupWords } from "../lib/moduleHelp";
import {
  awayKey,
  nextStepsShown,
  openImproveThread,
  openNextStep,
  openSetupThread,
  readAway,
  startPanelShown,
  visibleSteps,
  writeAway,
} from "../lib/setupStart";

const names = helpNames();
const base = { flag: true, mode: "native", isAdmin: true, records: 0, closedAt: null, known: true };
const here = (p: string) => readFileSync(join(__dirname, "..", p), "utf-8");

beforeEach(() => open.mockClear());

describe("the start panel shows on an empty CRM only", () => {
  it("shows for an admin of an empty Native CRM on the flag", () => {
    expect(startPanelShown(base)).toBe(true);
  });
  it.each([
    ["the flag is off", { flag: false }],
    ["a Mirror CRM", { mode: "mirror" }],
    ["a member who is not an admin", { isAdmin: false }],
    ["records exist", { records: 3 }],
    ["the count is unread", { records: null }],
    ["the layout is unread", { known: false }],
    ["the member closed it", { closedAt: "2026-12-13T10:00:00.000Z" }],
  ])("shows nothing when %s", (_why, patch) => {
    expect(startPanelShown({ ...base, ...patch })).toBe(false);
  });
  it("is a card in the page, not a modal and not a wizard", () => {
    const html = renderToStaticMarkup(<SetupStartCard onSelf={() => undefined} />);
    expect(html).not.toMatch(/role="dialog"|aria-modal|fixed inset/);
    expect(html).toContain("Set up my CRM");
    expect(html).toContain("I&#x27;ll set it up myself");
  });
});

describe("\"I'll set it up myself\" closes it for good, on the server", () => {
  it("is a member mark of the shell layout, not only localStorage", () => {
    const shell = here("../../lib/shell/shellPrefs.ts");
    expect(shell).toContain("crm_start_closed_at");
    expect(shell).toMatch(/closeCrmStart[\s\S]{0,900}method: "PUT"/);
    const me = readFileSync(
      join(__dirname, "../../../../../../apps/services/gateway/gateway/routes/admin/me.py"), "utf-8");
    expect(me).toMatch(/_FIRST_MARKS = \([^)]*"crm_start_closed_at"/);
  });
  it("a setup that Mira applied closes the panel too, so it never offers the first setup again", () => {
    const writes = readFileSync(join(__dirname, "../../../lib/assistantWrites.ts"), "utf-8");
    expect(writes).toMatch(/"crm_apply_setup"\) \{[\s\S]{0,200}closeCrmStart\(\)/);
  });
  it("the panel closes through closeCrmStart", () => {
    expect(here("components/SetupStart.tsx")).toContain("closeCrmStart()");
  });
});

describe("each entry point opens the same setup thread", () => {
  it("opens a fresh chat with the one first message", () => {
    openSetupThread();
    expect(open).toHaveBeenCalledWith({ text: SETUP_ASK, fresh: true });
  });
  it("\"improve my setup\" never sends the first-setup ask", () => {
    openImproveThread();
    expect(open).toHaveBeenCalledWith({ text: IMPROVE_ASK, fresh: true });
    expect(IMPROVE_ASK).not.toMatch(/set up my crm/i);
  });
  it("the panel and the Home button open the setup thread, and the settings row opens the improve thread", () => {
    const start = here("components/SetupStart.tsx");
    // One handler, three places: the panel button, the Home button and the settings row.
    expect(start.match(/openSetupThread\(\)/g)?.length).toBe(2);
    expect(start).toContain("openImproveThread()");
    expect(start).toContain("SetupStartCard");
    expect(start).toContain("SetupAskButton");
    expect(here("components/CrmHome.tsx")).toMatch(/NextStepsCards[\s\S]*SetupStartPanel|SetupStartPanel[\s\S]*NextStepsCards/);
    expect(here("components/SetupHub.tsx")).toContain("SetupImproveRow");
    expect(here("page.tsx")).toContain("SetupStartPanel");
  });
  it("the CRM builds no assistant of its own", () => {
    const start = here("components/SetupStart.tsx") + here("lib/setupStart.ts");
    expect(start).not.toMatch(/fetch\(|new EventSource|createPortal|role="dialog"/);
    expect(here("lib/setupStart.ts")).toContain('from "@/lib/shell/assistant"');
  });
  it("is dark: each part waits on the setup flag of the mode read", () => {
    const start = here("components/SetupStart.tsx");
    expect(start.match(/useSetupChatFlag\(/g)?.length).toBe(3);
    expect(start).toContain("shell.fresh");
    expect(here("lib/useCrmMode.ts")).toContain("?.setup_chat === true");
  });
});

describe("the Next steps cards are optional and show no score", () => {
  it("shows for an admin of a new Native CRM on the flag", () => {
    const on = { flag: true, mode: "native", isAdmin: true, records: 3 };
    expect(nextStepsShown(on)).toBe(true);
    expect(nextStepsShown({ ...on, flag: false })).toBe(false);
    expect(nextStepsShown({ ...on, mode: "mirror" })).toBe(false);
    expect(nextStepsShown({ ...on, isAdmin: false })).toBe(false);
    expect(nextStepsShown({ ...on, records: null })).toBe(false);
    expect(nextStepsShown({ ...on, records: 500 })).toBe(false);
    // The setup comes first: Next steps wait while the start panel shows.
    expect(nextStepsShown({ ...on, panelOpen: true })).toBe(false);
  });
  it("has the three cards, and each one asks the assistant", () => {
    const steps = nextSteps(names);
    expect(steps.map((s) => s.title)).toEqual([
      "Add my first lead",
      "Bring in my old customers",
      "Add my products",
    ]);
    openNextStep(steps[0]);
    expect(open).toHaveBeenCalledWith({ text: steps[0].ask });
  });
  it("a card put away stays away, per member", () => {
    const mem = new Map<string, string>();
    const store = { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v) };
    expect(readAway("a@x|org1", store)).toEqual([]);
    writeAway("a@x|org1", ["products"], store);
    expect(readAway("a@x|org1", store)).toEqual(["products"]);
    expect(readAway("b@x|org1", store)).toEqual([]);
    expect(awayKey("a@x|org1")).not.toBe(awayKey("b@x|org1"));
    expect(visibleSteps(nextSteps(names), ["products"]).map((s) => s.id)).toEqual(["first-lead", "old-customers"]);
  });
  it("the words show no score, no red and no progress bar", () => {
    const all = [
      JSON.stringify(setupWords(names)),
      JSON.stringify(nextSteps(names)),
      renderToStaticMarkup(<SetupStartCard onSelf={() => undefined} />),
    ].join(" ");
    expect(all).not.toMatch(/\d+\s*%|score|progress|complete[d]?\b|\d+ of \d+|required|must\b|overdue|error|warning/i);
    const markup = readFileSync(join(__dirname, "..", "components/SetupStart.tsx"), "utf-8");
    expect(markup).not.toMatch(/text-destructive|bg-destructive|text-red|role="progressbar"|<progress/);
  });
  it("the words follow the org's names", () => {
    const renamed = helpNames({ leads: { label: "Prospects", singular_label: "Prospect" } });
    expect(nextSteps(renamed)[0].line).toContain("prospect");
  });
  it("uses short sentences (STE)", () => {
    for (const w of [...Object.values(setupWords(names)), ...nextSteps(names).flatMap((s) => [s.line])]) {
      for (const sentence of w.split(/(?<=[.!?])\s+/)) {
        expect(sentence.split(/\s+/).length).toBeLessThanOrEqual(25);
      }
    }
  });
});
