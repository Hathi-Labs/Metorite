/**
 * Task 7135: what the Get started card does on a press, and where its links land.
 *
 * The real card and the real panel run on the small DOM, with a `fetch` that
 * answers. The layout is a stand-in: the panel lies below the screen.
 */
import { MiniElement, miniDocument } from "@/lib/testing/miniDom";

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const toast = vi.hoisted(() => ({ show: vi.fn(), dismiss: vi.fn() }));
const invite = vi.hoisted(() => ({ clean: true }));

vi.mock("@/components/ui/Toast", () => ({ useToast: () => toast }));
vi.mock("@/components/ContextMenu", () => ({ ContextMenu: () => null }));
vi.mock("@/components/InviteForm", () => ({
  default: ({ onSent }: { onSent: (info: { clean: boolean }) => void }) =>
    createElement("button", { "data-testid": "fake-send", onClick: () => onSent({ clean: invite.clean }) }, "Send"),
}));
vi.mock("@/lib/shell/doJob", () => ({ ShellJob: () => null }));
vi.mock("./doJob", () => ({ ShellJob: () => null }));
vi.mock("./shellPrefs", () => ({ useShellPrefs: () => ({ layout: { preset: { id: "founder" } } }) }));
vi.mock("./feed", () => ({
  loadFeedPrefs: async () => ({}),
  saveFeedPref: async () => ({}),
  saveSetupChange: async () => ({}),
}));

import { NOTIFICATIONS_ANCHOR } from "@/app/people/components/NotificationsSection";
import { NEW_PROJECT_HREF } from "@/app/projects/lib/projectsHome";

import GetStartedCard from "./GetStartedCard";
import { STEP_COPY } from "./getStartedModel";

const src = (rel: string) => readFileSync(join(__dirname, "../..", rel), "utf8");

describe("where each act lands (task 7135)", () => {
  it("opens the new-project form, not the Projects page", () => {
    expect(STEP_COPY.first_project.href).toBe(NEW_PROJECT_HREF);
    // Task 7399: the row that opens makes a space, so the words of the step say so.
    expect(STEP_COPY.first_project.act).toBe("New space");
    expect(`${STEP_COPY.first_project.title} ${STEP_COPY.first_project.why}`).toMatch(/first space.*A space/);
    expect(src("app/projects/page.tsx")).toContain('id="new-project"');
  });
  it("opens the Branding tab for the logo", () => {
    expect(STEP_COPY.org_profile.href).toBe("/settings/organization?tab=branding");
    expect(src("app/settings/organization/OrganizationAdmin.tsx")).toContain('id: "branding"');
  });
  it("lands on the notification control", () => {
    expect(STEP_COPY.phone_push.href).toBe(`/people/me#${NOTIFICATIONS_ANCHOR}`);
    const section = src("app/people/components/NotificationsSection.tsx");
    expect(section).toContain("id={NOTIFICATIONS_ANCHOR}");
    expect(section).toContain("useRevealOnHash(NOTIFICATIONS_ANCHOR,");
  });
  it("lands on the interview", () => {
    expect(STEP_COPY.know_me.href).toBe("/settings/assistant#assistant-interview");
    const pane = src("app/settings/assistant/AssistantPane.tsx");
    expect(pane).toContain('id="assistant-interview"');
    expect(pane).toContain('useRevealOnHash("assistant-interview", true)');
    // The section is a `SectionCard`, which takes the focus when it has an id.
    expect(pane).toContain("<SectionCard id={id}");
    expect(src("components/ui/SectionCard.tsx")).toContain("tabIndex={id ? -1 : undefined}");
  });
});

let root: Root;
let scroller: MiniElement;
let reduced = false;
let padding = "0px";
const scrolls: ScrollToOptions[] = [];
const rectOf = MiniElement.prototype.getBoundingClientRect;

const settle = () => act(async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0)); });
const byId = (id: string) => miniDocument.querySelector(`[data-testid="${id}"]`)!;
const press = async (id: string) => {
  await act(async () => byId(id).press());
  await settle();
};

beforeEach(async () => {
  reduced = false;
  padding = "0px";
  invite.clean = true;
  scrolls.length = 0;
  toast.show.mockClear();
  vi.stubGlobal("fetch", vi.fn(async (url: string) => Response.json(
    url === "/api/shell/connect"
      ? { surfaces: [{ id: "calendar", who: "you", state: "not_connected", href: "/calendar" }] }
      : { steps: ["connect_surfaces", "invite_team"].map((id) => ({ id, app: "x", status: "open", done_at: null })) },
  )));
  vi.stubGlobal("self", globalThis); // next/link asks for it.
  vi.stubGlobal("getComputedStyle", (el: unknown) => ({
    overflowY: el === scroller ? "auto" : "visible",
    paddingBottom: el === scroller ? padding : "0px",
  }));
  (window as unknown as { matchMedia: unknown }).matchMedia = () => ({
    matches: reduced, addEventListener() {}, removeEventListener() {},
  });
  // The panel lies below the screen, as on a phone.
  MiniElement.prototype.getBoundingClientRect = function (this: MiniElement) {
    const r = rectOf.call(this);
    return this.getAttribute("data-testid") === "connect-work" ? { ...r, top: 900, bottom: 1100 } : r;
  };
  scroller = miniDocument.createElement("div");
  Object.assign(scroller, {
    clientTop: 0, clientHeight: 800, scrollHeight: 2000,
    scrollTo: (o: ScrollToOptions) => scrolls.push(o),
  });
  miniDocument.body.appendChild(scroller);
  root = createRoot(scroller as unknown as Element);
  await act(async () => root.render(createElement(GetStartedCard)));
  await settle();
});

afterEach(async () => {
  await act(async () => root.unmount());
  miniDocument.body.removeChild(scroller);
  MiniElement.prototype.getBoundingClientRect = rectOf;
  vi.unstubAllGlobals();
});

describe("Choose (task 7135)", () => {
  it("brings the panel into view and gives its heading the focus", async () => {
    expect(scrolls).toEqual([]);
    await press("get-started-act-connect_surfaces");
    expect(scrolls[0]).toEqual({ top: 300, behavior: "smooth" });
    expect((miniDocument.activeElement as MiniElement).textContent).toBe("Connect your work");
  });
  it("keeps the panel clear of the bar that floats over the foot", async () => {
    padding = "80px";
    await press("get-started-act-connect_surfaces");
    expect(scrolls[0]).toEqual({ top: 380, behavior: "smooth" });
  });
  it("does not animate for a member who asked for less motion", async () => {
    reduced = true;
    await press("get-started-act-connect_surfaces");
    expect(scrolls[0]).toEqual({ top: 300, behavior: "auto" });
  });
  it("does it again on a second press", async () => {
    await press("get-started-act-connect_surfaces");
    await press("get-started-act-connect_surfaces");
    scrolls.length = 0;
    await press("get-started-act-connect_surfaces");
    expect(scrolls.length).toBeGreaterThan(0);
  });
});

describe("after an invite (task 7135)", () => {
  it("shows one confirmation for a clean send", async () => {
    await press("get-started-act-invite_team");
    await press("fake-send");
    expect(toast.show.mock.calls).toEqual([[{ key: "get-started-invited", title: "Added to your team." }]]);
  });
  it("leaves a refused send to the result lines of the form", async () => {
    invite.clean = false;
    await press("get-started-act-invite_team");
    await press("fake-send");
    expect(toast.show).not.toHaveBeenCalled();
  });
});
