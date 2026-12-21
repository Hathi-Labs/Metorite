// CONN-10c (task 6331): the on-prem cards of Browse, and the On-prem view of
// the rail. Both ride the gate of the guide entries (`LINK_CONNECTOR_ORGS` and
// `CONNECT_GUIDE_ORGS`, `integrations:manage`). Spec: integrations_console.md §3.8.17.

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => undefined, replace: () => undefined }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/integrations",
}));

import { ON_PREM_BUTTON, buildCards, cardState, kindPills, onPremCards, searchCards } from "../lib/catalog";
import { guideEntries } from "../lib/connectGuide";
import type { Connection } from "../lib/connections";
import { BC_KIND } from "../lib/connectorPairing";
import { parseView, viewLine, visibleViews } from "../lib/views";
import { ProviderCard, type CardActions } from "./CatalogView";
import { DOWNLOAD_LABEL } from "./ConnectorDownloadButton";
import OnPremView, { ON_PREM_EMPTY, ON_PREM_INTRO, onPremRows } from "./OnPremView";

const noop = () => undefined;
const ON = guideEntries(true, true);
const PAGE = readFileSync(join(__dirname, "../page.tsx"), "utf-8");

const link = (over: Partial<Connection> & { detail?: Record<string, unknown> } = {}): Connection =>
  ({
    id: "mcp:tally-office",
    kind: "mcp",
    provider: "mcp",
    label: "tally-office",
    owning_app: "console",
    scope: "org",
    status: "connected",
    last_sync_at: null,
    last_error: null,
    ...over,
    detail: { transport: "link", name: "tally-office", machine: "OFFICE-PC", ...(over.detail ?? {}) },
  }) as unknown as Connection;

describe("the on-prem cards", () => {
  it("are none while the guide entries are off", () => {
    expect(onPremCards(guideEntries(false, true))).toEqual([]);
    expect(onPremCards(guideEntries(true, false))).toEqual([]);
    expect(buildCards([], [], [], []).some((c) => c.guide)).toBe(false);
  });
  it("shows a Tally card when an admin types Tally", () => {
    const found = searchCards(buildCards([], [], [], ON), "Tally");
    expect(found[0]?.label).toBe("Tally");
    expect(found[0]?.guide).toBe("tally");
    expect(searchCards(buildCards([], [], [], ON), "tallyprime")[0]?.guide).toBe("tally");
  });
  it("shows the Business Central card when an admin types Business Central", () => {
    const found = searchCards(buildCards([], [], [], ON), "Business Central");
    expect(found[0]?.guide).toBe(BC_KIND);
    expect(searchCards(buildCards([], [], [], ON), "navision")[0]?.guide).toBe(BC_KIND);
  });
  it("gives the On-prem pill", () => {
    expect(kindPills(onPremCards(ON)).map((p) => p.label)).toContain("On-prem");
  });
  it("draws Connect, and Connect opens the guide of its kind", () => {
    const opened: string[] = [];
    const actions: CardActions = {
      canConnect: true,
      salesforce: "open",
      books: "open",
      onMcp: noop,
      onApi: noop,
      onGo: noop,
      onGuide: (k) => opened.push(k),
    };
    const card = onPremCards(ON)[0];
    const html = renderToStaticMarkup(createElement(ProviderCard, { card, rows: [], tested: new Set<string>(), actions }));
    expect(html).toContain(`>${ON_PREM_BUTTON}<`);
    expect(html).toContain('data-way="onprem"');
    // No guide callback: no button that opens nothing.
    const none = renderToStaticMarkup(
      createElement(ProviderCard, { card, rows: [], tested: new Set<string>(), actions: { ...actions, onGuide: undefined } }),
    );
    expect(none).not.toContain('data-way="onprem"');
  });
  it("reads Connected from a link row of its kind", () => {
    const [tally, bc] = onPremCards(ON);
    expect(cardState(tally, [link()])).toBe("connected");
    expect(cardState(bc, [link()])).toBeNull();
    expect(cardState(bc, [link({ detail: { connector_kind: BC_KIND } })])).toBe("connected");
    expect(cardState(tally, [link({ status: "disconnected" })])).toBeNull();
  });
});

describe("the On-prem view", () => {
  it("is in the rail only with the gate, after Connections", () => {
    expect(visibleViews(true, false).map((v) => v.id)).not.toContain("onprem");
    const ids = visibleViews(true, true, true).map((v) => v.id);
    expect(ids.indexOf("onprem")).toBe(ids.indexOf("connections") + 1);
    expect(visibleViews(false, true, true).map((v) => v.id)).toEqual(["agents"]);
  });
  it("opens only with the gate, else the home view", () => {
    expect(parseView("onprem", true, true, true)).toBe("onprem");
    expect(parseView("onprem", true, true, false)).toBe("browse");
    expect(viewLine("onprem", false)).toMatch(/Office computers/);
  });
  it("lists only the local connector rows that are not removed", () => {
    const rows = [link(), link({ id: "mcp:gone", status: "disconnected", detail: { name: "gone" } }), { ...link(), detail: { name: "x" } } as Connection];
    expect(onPremRows(rows).map((r) => r.id)).toEqual(["mcp:tally-office"]);
  });
  it("draws the computer and Connect for each kind, and leaves Download to the app bar", () => {
    const html = renderToStaticMarkup(
      createElement(OnPremView, {
        rows: [link()],
        loading: false,
        error: null,
        guides: ON,
        onGuide: noop,
        onReconnect: noop,
        onOpenRow: noop,
      }),
    );
    expect(html).toContain("Connect Tally");
    expect(html).toContain("Connect Business Central (on-premises)");
    expect(html).not.toContain(DOWNLOAD_LABEL);
    expect(html).toContain("tally-office");
    expect(html).toContain("OFFICE-PC");
  });
  it("says what is empty and what to do next", () => {
    const html = renderToStaticMarkup(
      createElement(OnPremView, {
        rows: [],
        loading: false,
        error: null,
        guides: ON,
        onGuide: noop,
        onReconnect: noop,
        onOpenRow: noop,
      }),
    );
    expect(html).toContain(ON_PREM_EMPTY);
  });
  it("says so when the read failed", () => {
    const html = renderToStaticMarkup(
      createElement(OnPremView, {
        rows: undefined,
        loading: false,
        error: "The read failed.",
        guides: ON,
        onGuide: noop,
        onReconnect: noop,
        onOpenRow: noop,
      }),
    );
    expect(html).toContain('role="alert"');
  });
});

describe("the page", () => {
  it("passes one gate to the rail, the address and the title", () => {
    expect(PAGE).toMatch(/const onprem = guides\.length > 0;/);
    expect(PAGE).toMatch(/parseView\(asked, accessLoading \|\| hasFeature, catalog, onprem\)/);
    expect(PAGE).toMatch(/visibleViews\(hasFeature, catalog, onprem\)/);
    expect(PAGE).toMatch(/visibleViews\(true, catalog, onprem\)/);
  });
  it("draws the On-prem view in its own branch, never the Skills fallback", () => {
    expect(PAGE).toMatch(/view === "onprem" \? \(\s*<OnPremView/);
  });
  it("opens the one guide dialog, and mounts no new handler", () => {
    expect(PAGE).toMatch(/<CatalogView[\s\S]*?guides=\{guides\}[\s\S]*?onGuide=/);
    expect(PAGE.match(/<ConnectGuideModal/g)?.length).toBe(1);
    expect(PAGE).not.toMatch(/addEventListener\("keydown"/);
  });
});

describe("the intro of the On-prem view follows the brand", () => {
  it("says An before Aroh and A before Metorite", () => {
    expect(ON_PREM_INTRO("Aroh Connector").startsWith("An Aroh Connector on")).toBe(true);
    expect(ON_PREM_INTRO("Metorite Connector").startsWith("A Metorite Connector on")).toBe(true);
  });
});
