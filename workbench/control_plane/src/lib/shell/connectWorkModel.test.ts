/**
 * "Connect your work" (`onboarding.md` §12.4, OB-15a): the words, the rank for
 * each preset, and what a member may press.
 */
import fs from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import {
  SURFACE_COPY,
  SURFACE_RANK,
  offeredRows,
  parseSurfaces,
  rankSurfaces,
  rowAct,
  stateBadge,
  whoLine,
  type SurfaceId,
  type SurfaceRow,
} from "./connectWorkModel";
import { STEP_COPY, STEP_ORDER } from "./getStartedModel";
import { PRESET_IDS } from "./presets";

const IDS = Object.keys(SURFACE_COPY) as SurfaceId[];
const row = (over: Partial<SurfaceRow> = {}): SurfaceRow => ({
  id: "calendar",
  who: "you",
  state: "not_connected",
  href: "/calendar?settings=1",
  ...over,
});

describe("the rank of each preset", () => {
  const FIRST: Record<string, SurfaceId[]> = {
    founder: ["mail", "calendar", "crm"],
    "sales-manager": ["mail", "crm", "calendar"],
    "marketing-lead": ["mail", "documents", "calendar"],
    "finance-manager": ["mail", "documents", "calendar"],
    "operations-manager": ["calendar", "mail", "documents"],
    engineer: ["calendar", "documents", "mail"],
    "accounts-assistant": ["mail", "documents", "calendar"],
    "new-hire": ["mail", "calendar", "documents"],
  };

  it.each(PRESET_IDS)("%s: its first three rows, every surface once, and the import last", (preset) => {
    const rows = [...IDS].reverse().map((id) => row({ id }));
    const ids = rankSurfaces(rows, preset).map((r) => r.id);
    expect(ids.slice(0, 3)).toEqual(FIRST[preset]);
    expect([...SURFACE_RANK[preset]].sort()).toEqual([...IDS].sort());
    expect(ids.at(-1)).toBe("import");
  });

  it("does not change the rows that it gets", () => {
    const rows = [row({ id: "import" }), row({ id: "mail" })];
    rankSurfaces(rows, "founder");
    expect(rows.map((r) => r.id)).toEqual(["import", "mail"]);
  });
});

describe("the answer of the server", () => {
  it("a wrong shape is null, so the panel says that the list did not load", () => {
    for (const raw of [null, undefined, "x", [], {}, { surfaces: "x" }]) expect(parseSurfaces(raw)).toBeNull();
    expect(parseSurfaces({ surfaces: [] })).toEqual([]);
  });

  it("the import row needs the import page of this build", () => {
    const rows = [row({ id: "mail" }), row({ id: "import", state: null })];
    expect(offeredRows(rows, false)?.map((r) => r.id)).toEqual(["mail"]);
    expect(offeredRows(rows, true)).toEqual(rows);
    expect(offeredRows(null, false)).toBeNull();
  });

  it("an unknown row, state or person drops", () => {
    const ok = { id: "mail", who: "you", state: "connected", href: "/email" };
    const bad = [null, { ...ok, id: "fax" }, { ...ok, id: "constructor" }, { ...ok, who: "x" }, { ...ok, state: "x" }];
    expect(parseSurfaces({ surfaces: [...bad, ok] })).toEqual([ok]);
  });

  it("a page outside this site, or on an admin's row, is no page", () => {
    for (const href of ["https://x.test", "//x.test", "/\\x.test", "javascript:alert(1)", 7, undefined]) {
      expect(parseSurfaces({ surfaces: [{ id: "mail", who: "you", state: "unknown", href }] })?.[0].href).toBeNull();
    }
    expect(parseSurfaces({ surfaces: [{ id: "crm", who: "admin", state: "unknown", href: "/crm" }] })?.[0].href).toBeNull();
  });
});

describe("what a row shows", () => {
  it("each state has its badge and its act", () => {
    expect([stateBadge(row()), rowAct(row())]).toEqual([null, "Connect"]);
    expect([stateBadge(row({ state: "connected" }))?.label, rowAct(row({ state: "connected" }))]).toEqual(["Connected", null]);
    expect([stateBadge(row({ state: "attention" }))?.label, rowAct(row({ state: "attention" }))]).toEqual(["Needs a fix", "Fix"]);
    expect([stateBadge(row({ state: "unknown" }))?.label, rowAct(row({ state: "unknown" }))]).toEqual(["State not known", "Open"]);
    expect([stateBadge(row({ state: null })), rowAct(row({ state: null }))]).toEqual([null, "Open"]);
  });

  it("an admin's row has no button in any state, and says who connects it", () => {
    for (const state of ["connected", "attention", "not_connected", "unknown"] as const) {
      const r = row({ id: "crm", who: "admin", state, href: null });
      expect(rowAct(r)).toBeNull();
      expect(stateBadge(r)).not.toBeNull();
      expect(whoLine(r)).toBe("Your admin connects this.");
    }
  });
});

describe("the step in the Get started card", () => {
  it("has its words and its place, second in the founder's order after the mail", () => {
    expect(STEP_COPY.connect_surfaces.title).toBe("Connect your work");
    expect(STEP_ORDER.indexOf("connect_surfaces")).toBe(STEP_ORDER.indexOf("connect_email") + 1);
  });

  it("the panel and its model hold no connect flow and no path of an app", () => {
    for (const file of ["ConnectWorkPanel.tsx", "connectWorkModel.ts"]) {
      const code = fs.readFileSync(path.join(__dirname, file), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
      expect(code).not.toMatch(/oauth|consent|\/integrations|"\/(email|calendar|crm|knowledge|projects)/i);
    }
  });
});
