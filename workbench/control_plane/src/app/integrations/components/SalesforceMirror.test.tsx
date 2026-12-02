// MIR-2a: the Salesforce copy on the connection sheet (crm_connectors.md §7.6,
// S1 to S4). The runner has no DOM, so each view is rendered to a string and
// each flow runs as a function over a stubbed fetch. A press is the onClick of
// the element that the view returns.
import { createElement, isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Connection } from "../lib/connections";
import {
  OBJECTS_MAX,
  SYNC_MESSAGES,
  TEXT_MAX,
  actionsLocked,
  deleteConfirmCopy,
  deleteFlow,
  deleteMessage,
  deleteMirror,
  deleteOutcome,
  getMirrorState,
  parseMirrorState,
  startMirrorSync,
  syncFlow,
  syncOutcome,
  type MirrorState,
} from "../lib/salesforceMirror";
import { SheetBody } from "./ConnectionSheet";
import SalesforceMirror, { MirrorPanel, type MirrorPanelProps } from "./SalesforceMirror";

const RAW = {
  active: false,
  run: {
    status: "ok",
    code: null,
    started_at: "2026-12-02T03:00:00+00:00",
    finished_at: "2026-12-02T03:05:00+00:00",
    objects: 2,
    written: 1240,
    failed: 3,
    rows_partial: 0,
    calls: 12,
  },
  objects: [
    { name: "Account", module: "SF_Account", count: 1200, done: true, since: null, read_at: null, skipped: null },
    { name: "Contact", module: "SF_Contact", count: 40, done: false, since: null, read_at: null, skipped: null },
    { name: "Quote", module: "SF_Quote", count: 0, done: false, since: null, read_at: null, skipped: "refused" },
  ],
  skipped: [{ name: "Secret__c", code: "denied" }],
  budget: { spent_24h: 12, allowance: 500, left: 488, daily_limit: null },
};

const STATE: MirrorState = parseMirrorState(RAW);
const NOW = Date.parse("2026-12-02T03:10:00+00:00");
const noop = () => {};

const panel = (over: Partial<MirrorPanelProps> = {}) =>
  renderToStaticMarkup(
    createElement(MirrorPanel, { state: STATE, busy: null, message: null, now: NOW, onSync: noop, onAskDelete: noop, ...over }),
  );

let calls: { url: string; init?: RequestInit }[] = [];
function stubFetch(status: number, body: unknown) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), init });
      return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    }),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

/** Every element of a tree that a pure view returns. */
function elements(node: ReactNode): ReactElement<Record<string, unknown>>[] {
  if (Array.isArray(node)) return node.flatMap(elements);
  if (!isValidElement(node)) return [];
  const el = node as ReactElement<Record<string, unknown>>;
  return [el, ...elements(el.props.children as ReactNode)];
}

function button(view: ReactNode, mark: string) {
  const found = elements(view).find((el) => mark in el.props);
  if (!found) throw new Error(`no element with ${mark}`);
  return found.props as { onClick: () => void; disabled?: boolean; loading?: boolean };
}

const salesforceRow = {
  id: "c-sf",
  provider: "api:salesforce",
  owning_app: "integrations",
  kind: "api",
  status: "connected",
  scope: "org",
  detail: {},
  last_sync_at: null,
  last_error: null,
} as unknown as Connection;

describe("S1: a dark org shows no mirror section", () => {
  it("the state read gives null on a 404 or a 403", async () => {
    stubFetch(404, { detail: "not_available" });
    expect(await getMirrorState()).toBeNull();
    expect(calls[0].url).toBe("/api/integrations/api/salesforce/mirror");
    stubFetch(403, { detail: "Forbidden" });
    expect(await getMirrorState()).toBeNull();
  });

  it("the state read throws a plain error on a 500", async () => {
    stubFetch(500, { detail: "failed" });
    await expect(getMirrorState()).rejects.toThrow("Could not read the Salesforce copy. Try again.");
  });

  it("the section draws nothing before its first read answers", () => {
    expect(renderToStaticMarkup(createElement(SalesforceMirror))).toBe("");
  });

  it("the sheet holds the section only on the Salesforce row of an admin", () => {
    const props = { onNavigate: noop, onDisconnect: noop, onTest: noop };
    const of = (row: Connection, canManage: boolean) =>
      elements(SheetBody({ row, canManage, ...props })).filter((el) => el.type === SalesforceMirror).length;
    expect(of(salesforceRow, true)).toBe(1);
    expect(of(salesforceRow, false)).toBe(0);
    expect(of({ ...salesforceRow, provider: "api:zoho_books" } as Connection, true)).toBe(0);
  });
});

describe("S2: the table, the skips, the run and the budget", () => {
  it("shows each object with its count and state", () => {
    const html = panel();
    expect(html).toContain('data-mirror-object="Account"');
    expect(html).toContain(">1,200<");
    expect(html).toContain('data-mirror-object="Contact"');
    expect(html).toContain(">40<");
    expect(html).toContain("Reading");
    expect(html).toContain("Skipped: refused");
  });

  it("shows each skipped object with its code", () => {
    const html = panel();
    expect(html).toContain('data-mirror-skip="Secret__c"');
    expect(html).toContain(">denied<");
  });

  it("shows the run: status, started, finished, written and failed", () => {
    const html = panel();
    expect(html).toContain('data-run-status="ok"');
    expect(html).toContain(">Done<");
    for (const label of ["Started", "Finished", "Written", "Failed"]) expect(html).toContain(`>${label}<`);
    expect(html).toContain(">1,240<");
    expect(html).toContain(">3<");
    expect(html).toContain('title="2026-12-02T03:00:00+00:00"');
  });

  it("shows the budget: spent, left and allowance", () => {
    expect(panel()).toContain("12 used, 488 left of 500");
  });

  it("shows the stop code of a stopped run", () => {
    const state = parseMirrorState({ ...RAW, run: { ...RAW.run, status: "stopped", code: "budget" } });
    const html = panel({ state });
    expect(html).toContain(">Stopped<");
    expect(html).toContain(">budget<");
  });

  it("says that no sync has run, and that no object is in the copy", () => {
    const state = parseMirrorState({ active: false, run: null, objects: [], skipped: [], budget: {} });
    const html = panel({ state });
    expect(html).toContain("No sync has run yet.");
    expect(html).toContain("No object is in the copy yet. Press Sync to start.");
    expect(html).toContain("0 used, 0 left of 0");
  });

  it("reads every server value as untrusted text", () => {
    const evil = "<img src=x onerror=alert(1)>";
    const state = parseMirrorState({
      ...RAW,
      objects: [{ name: evil, count: "9", done: "yes", skipped: 7 }, { name: 5 }, null],
      skipped: [{ name: evil, code: { x: 1 } }],
      run: { ...RAW.run, written: -4, failed: "lots", code: "x".repeat(400) },
    });
    expect(state.objects).toEqual([{ name: evil, count: 0, done: false, skipped: null }]);
    expect(state.skipped).toEqual([{ name: evil, code: "unknown" }]);
    expect(state.run?.written).toBe(0);
    expect(state.run?.failed).toBe(0);
    expect(state.run?.code?.length).toBe(TEXT_MAX + 1);
    const html = panel({ state });
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;img");
  });

  it("draws at most OBJECTS_MAX objects", () => {
    const many = Array.from({ length: OBJECTS_MAX + 20 }, (_, i) => ({ name: `O${i}`, count: 1 }));
    expect(parseMirrorState({ ...RAW, objects: many }).objects).toHaveLength(OBJECTS_MAX);
  });
});

describe("S3: Sync shows one plain message for each answer", () => {
  it.each([
    [202, { started: true }, "started"],
    [409, { detail: "no_connection" }, "no_connection"],
    [409, { detail: "run_active" }, "run_active"],
    [429, { detail: "too_many_runs" }, "too_many_runs"],
    [404, { detail: "not_available" }, "not_available"],
    [500, { detail: "failed" }, "failed"],
  ] as const)("%s %j reads as %s", async (status, body, outcome) => {
    stubFetch(status, body);
    expect(await startMirrorSync()).toBe(outcome);
    expect(calls[0].url).toBe("/api/integrations/api/salesforce/mirror/sync");
    expect(calls[0].init?.method).toBe("POST");
    expect(calls[0].init?.body).toBeUndefined();
  });

  it("gives each of the four answers its own sentence", () => {
    const four = (["started", "no_connection", "run_active", "too_many_runs"] as const).map((o) => SYNC_MESSAGES[o].text);
    expect(new Set(four).size).toBe(4);
    expect(SYNC_MESSAGES.started.tone).toBe("success");
    for (const t of Object.values(SYNC_MESSAGES)) {
      expect(t.text).not.toContain(";");
      expect(t.text.split(/[.!?]\s/).every((s) => s.split(/\s+/).length <= 20)).toBe(true);
    }
  });

  it("a 409 with an unknown code is a failure, not a guess", () => {
    expect(syncOutcome(409, { detail: "other" })).toBe("failed");
  });

  it("reads the state again after Sync, then shows the sentence", async () => {
    const order: string[] = [];
    const said = await syncFlow({
      start: async () => {
        order.push("start");
        return "run_active";
      },
      reread: async () => {
        order.push("reread");
      },
    });
    expect(order).toEqual(["start", "reread"]);
    expect(said).toEqual(SYNC_MESSAGES.run_active);
  });

  it("shows the message in the status region", () => {
    const html = panel({ message: SYNC_MESSAGES.no_connection });
    expect(html).toContain('role="status"');
    expect(html).toContain('data-mirror-message="warning"');
    expect(html).toContain(SYNC_MESSAGES.no_connection.text);
  });

  it("a press of Sync calls onSync", () => {
    const onSync = vi.fn();
    button(MirrorPanel({ state: STATE, busy: null, message: null, onSync, onAskDelete: noop }), "data-mirror-sync").onClick();
    expect(onSync).toHaveBeenCalledOnce();
  });
});

describe("S4: Delete asks first, shows the counts, and a message on 409", () => {
  it("a press of Delete opens the confirm and sends no request", () => {
    stubFetch(200, {});
    const onAskDelete = vi.fn();
    button(MirrorPanel({ state: STATE, busy: null, message: null, onSync: noop, onAskDelete }), "data-mirror-delete").onClick();
    expect(onAskDelete).toHaveBeenCalledOnce();
    expect(calls).toEqual([]);
  });

  it("the confirm names what goes, what stays, and that it cannot be undone", () => {
    const copy = deleteConfirmCopy(STATE);
    expect(copy.title).toBe("Delete the Salesforce copy?");
    expect(copy.body).toContain("Salesforce keeps all its data.");
    expect(copy.body).toContain("You cannot undo this.");
    expect(copy.note).toContain("1,240 records");
  });

  it("sends the DELETE and shows the counts it removed", async () => {
    stubFetch(200, { removed: { crm_module_records: 1240, crm_field_defs: 1, crm_sync_cursors: 4 } });
    const outcome = await deleteMirror();
    expect(calls[0].url).toBe("/api/integrations/api/salesforce/mirror");
    expect(calls[0].init?.method).toBe("DELETE");
    expect(outcome).toEqual({ kind: "removed", removed: { records: 1240, fields: 1, cursors: 4 } });
    expect(deleteMessage(outcome)).toEqual({
      tone: "success",
      text: "Deleted 1,240 records, 1 field definition and 4 sync points from Metorite.",
    });
  });

  it("shows a message on 409", async () => {
    stubFetch(409, { detail: "run_active" });
    const outcome = await deleteMirror();
    expect(outcome).toEqual({ kind: "run_active" });
    expect(deleteMessage(outcome)).toEqual({
      tone: "warning",
      text: "A sync runs now. Wait for it to finish, then delete the copy.",
    });
  });

  it("a failure says what to do next", () => {
    expect(deleteMessage(deleteOutcome(500, null)).text).toBe("Metorite did not delete the copy. Try again.");
  });

  it("reads the state again after Delete, then shows the sentence", async () => {
    const order: string[] = [];
    await deleteFlow({
      remove: async () => {
        order.push("remove");
        return { kind: "failed" };
      },
      reread: async () => {
        order.push("reread");
      },
    });
    expect(order).toEqual(["remove", "reread"]);
  });
});

describe("Sync and Delete are off while a run is active", () => {
  it("disables both buttons while a run is active, and says why", () => {
    const state = { ...STATE, active: true };
    const view = MirrorPanel({ state, busy: null, message: null, onSync: noop, onAskDelete: noop });
    expect(button(view, "data-mirror-sync").disabled).toBe(true);
    expect(button(view, "data-mirror-delete").disabled).toBe(true);
    expect(panel({ state })).toContain("A sync runs now. Sync and Delete open again when it ends.");
  });

  it("disables both while a request is on its way, and shows the pending one", () => {
    const view = MirrorPanel({ state: STATE, busy: "sync", message: null, onSync: noop, onAskDelete: noop });
    expect(button(view, "data-mirror-sync").loading).toBe(true);
    expect(button(view, "data-mirror-delete").disabled).toBe(true);
  });

  it("opens both at rest", () => {
    expect(actionsLocked(STATE, false)).toBe(false);
    expect(actionsLocked(null, false)).toBe(true);
  });
});
