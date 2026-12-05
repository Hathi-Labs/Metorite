// INT-WALK-4 (task 5189): two error paths of the Connections view.
//
// 1. An admin can change a grant while this page is open. Disconnect, Test and
//    a save of "Who can use" then get a 403. The member sees plain words, not
//    "Forbidden: missing permission", and the page reads the access again.
// 2. The remove of an MCP server deletes its rule of who can use it. The
//    confirm says so when the server has a rule.
//
// The runner has no DOM. A small hook store runs a component as a function,
// as `accessWiring.test.ts` does. The fetch is a stub.
import type { ReactElement } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { clearAll, put } from "@/lib/dataCache";

import { ACCESS_KEY } from "../lib/accessSave";
import * as api from "../lib/api";
import {
  GRANT_CHANGED,
  GRANT_CHANGED_CODE,
  GRANT_REFUSED,
  RULE_GOES_TOO,
  RULE_MAY_GO,
  disconnectCopy,
  isGrantRefusal,
} from "../lib/connections";
import { row } from "../lib/testRows";
import type { AccessItem, AccessList } from "../lib/whoCanUse";
import ConnectionList from "./ConnectionList";
import ConnectionSheet from "./ConnectionSheet";
import ConnectionsView from "./ConnectionsView";
import WhoCanUseDialog, { WhoCanUseBody, WhoCanUseRow, type WhoCanUseBodyProps } from "./WhoCanUse";

const hooks = vi.hoisted(() => ({
  cells: [] as unknown[],
  at: 0,
  dirty: false,
  effects: [] as Array<() => void>,
  rules: null as unknown,
  rows: [] as unknown,
  // IN-10a: the answer of the used-by route. null reads as a dark route.
  users: null as unknown,
  toasts: [] as Array<{ variant?: string; title: string }>,
  refreshes: 0,
  invalidated: [] as string[],
}));

vi.mock("react", async (importOriginal) => {
  const real = await importOriginal<typeof import("react")>();
  function useState(initial: unknown) {
    const i = hooks.at++;
    if (!(i in hooks.cells)) hooks.cells[i] = typeof initial === "function" ? (initial as () => unknown)() : initial;
    const set = (next: unknown) => {
      const value = typeof next === "function" ? (next as (v: unknown) => unknown)(hooks.cells[i]) : next;
      if (Object.is(value, hooks.cells[i])) return;
      hooks.cells[i] = value;
      hooks.dirty = true;
    };
    return [hooks.cells[i], set];
  }
  const useRef = (initial: unknown) => useState(() => ({ current: initial }))[0];
  function useEffect(run: () => void, deps?: unknown[]) {
    const i = hooks.at++;
    const before = hooks.cells[i] as unknown[] | undefined;
    if (before && deps && deps.every((d, n) => Object.is(d, before[n]))) return;
    hooks.effects.push(() => {
      hooks.cells[i] = deps;
      run();
    });
  }
  const fake = { useState, useRef, useEffect, useMemo: (make: () => unknown) => make(), useCallback: (f: unknown) => f };
  return { ...real, ...fake, default: { ...real, ...fake } };
});
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => undefined, replace: () => undefined }),
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("@/components/ui/Toast", () => ({
  useToast: () => ({ show: (t: { variant?: string; title: string }) => void hooks.toasts.push(t) }),
}));
vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({
    access: { email: "a@x.test" },
    refresh: async () => {
      hooks.refreshes++;
    },
  }),
}));
vi.mock("@/components/ViewModeProvider", () => ({ useViewMode: () => ({ isMobile: false }) }));
vi.mock("@/lib/useCachedResource", () => ({
  useCachedResource: (key: string | null) => {
    // The teams and the people of the editor read as empty lists.
    const data =
      key === "integrations:access"
        ? hooks.rules
        : key === "integrations:connections"
          ? hooks.rows
          : key?.endsWith(":users")
            ? hooks.users
            : [];
    return { data, loading: data === undefined, error: null, refresh: () => undefined };
  },
}));
vi.mock("@/lib/dataCache", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/lib/dataCache")>();
  return {
    ...real,
    invalidate: (match: string | ((key: string) => boolean)) => {
      hooks.invalidated.push(typeof match === "string" ? match : "<predicate>");
      return real.invalidate(match as never);
    },
  };
});

/** Run a component until its state settles, then run its effects. */
function render<P>(component: (props: P) => unknown, props: P): ReactElement {
  for (let pass = 0; pass < 10; pass++) {
    hooks.at = 0;
    hooks.dirty = false;
    hooks.effects = [];
    const tree = component(props) as ReactElement;
    if (hooks.dirty) continue;
    hooks.effects.forEach((run) => run());
    return tree;
  }
  throw new Error("The component did not settle.");
}

function find<P>(node: unknown, match: (el: ReactElement) => boolean): P | null {
  if (Array.isArray(node)) {
    for (const child of node) {
      const found = find<P>(child, match);
      if (found) return found;
    }
    return null;
  }
  if (!node || typeof node !== "object" || !("props" in node)) return null;
  const el = node as ReactElement<{ children?: unknown }>;
  return match(el) ? (el.props as P) : find<P>(el.props.children, match);
}

const ofType = <P,>(tree: unknown, type: unknown): P => {
  const props = find<P>(tree, (el) => el.type === type);
  if (!props) throw new Error("The element is not on screen.");
  return props;
};

const item = (over: Partial<AccessItem> = {}): AccessItem => ({
  service: "mcp-tally",
  kind: "mcp",
  mode: "everyone",
  groups: [],
  people: [],
  set_by: "",
  set_at: "",
  listed: true,
  readable: true,
  ...over,
});

const MCP = row({
  id: "mcp:tally",
  kind: "mcp",
  provider: "mcp",
  label: "Tally",
  owning_app: "integrations",
  setup_href: "/integrations",
  detail: { name: "tally", transport: "http-sse" },
});

/** The words of the gateway's permission check. */
const FORBIDDEN = { detail: "Forbidden: missing permission(s) ['integrations:manage']." };

/** A gateway that refuses each request with the 403 of a permission check. */
function refusingGateway(): string[] {
  const sent: string[] = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    sent.push(`${init?.method ?? "GET"} ${url}`);
    return Response.json(FORBIDDEN, { status: 403 });
  });
  return sent;
}

type Sheet = { onTest: () => Promise<void>; onDisconnect: () => void };
type Confirm = { title: string; body: string; open?: boolean; onConfirm: () => Promise<void> | void };

const view = () => render(ConnectionsView, { canManage: true });

/** The view with the MCP row open in its side panel. */
function openRow() {
  ofType<{ onOpen: (id: string) => void }>(view(), ConnectionList).onOpen(MCP.id);
  return ofType<Sheet>(view(), ConnectionSheet);
}

const removeConfirm = (tree: unknown) =>
  find<Confirm>(tree, (el) => el.type === ConfirmDialog && (el.props as Confirm).title === "Remove this MCP server?");

beforeEach(() => {
  hooks.cells = [];
  hooks.rules = null;
  hooks.rows = [MCP];
  hooks.users = null;
  hooks.toasts = [];
  hooks.refreshes = 0;
  hooks.invalidated = [];
  clearAll();
  vi.unstubAllGlobals();
});

describe("a 403 of a permission check reads as plain words", () => {
  it("is a grant refusal only for a permission check, or a 403 with no words", () => {
    expect(isGrantRefusal(FORBIDDEN, 403)).toBe(true);
    expect(isGrantRefusal({ detail: "Forbidden: missing permission 'admin:access:manage'." }, 403)).toBe(true);
    expect(isGrantRefusal({}, 403)).toBe(true);
    // A 403 with its own sentence keeps it. The BFF's own refusal keeps its code.
    expect(isGrantRefusal({ detail: "An operator sets these keys." }, 403)).toBe(false);
    expect(isGrantRefusal({ detail: { code: "access_manage_needed" } }, 403)).toBe(false);
    expect(isGrantRefusal({ error: "cross_origin" }, 403)).toBe(false);
    expect(isGrantRefusal(FORBIDDEN, 409)).toBe(false);
  });

  it("gives Disconnect and Test the words and the code", async () => {
    refusingGateway();
    for (const call of [() => api.disconnect(MCP.id), () => api.testMcp("tally")]) {
      // The client makes no promise. Only a path that reads the access again does.
      await expect(call()).rejects.toMatchObject({ status: 403, code: GRANT_CHANGED_CODE, message: GRANT_REFUSED });
    }
    for (const words of [GRANT_CHANGED, GRANT_REFUSED]) expect(words).not.toMatch(/Forbidden|permission\(s\)|403/);
    expect(GRANT_REFUSED).not.toContain("now shows");
  });
});

describe("Disconnect and Test after a grant changed", () => {
  it("Disconnect says the plain words and reads the access again", async () => {
    const sent = refusingGateway();
    openRow().onDisconnect();
    await removeConfirm(view())!.onConfirm();
    view();
    expect(sent).toEqual(["POST /api/integrations/connections/mcp%3Atally/disconnect"]);
    expect(hooks.toasts).toEqual([expect.objectContaining({ variant: "error", title: GRANT_CHANGED })]);
    expect(hooks.refreshes).toBe(1);
    expect(hooks.invalidated).toContain("integrations:");
  });

  it("Test says the plain words and reads the access again", async () => {
    refusingGateway();
    await openRow().onTest();
    expect(hooks.toasts).toEqual([expect.objectContaining({ variant: "error", title: GRANT_CHANGED })]);
    expect(hooks.refreshes).toBe(1);
  });

  it("another refusal keeps its words and reads nothing again", async () => {
    vi.stubGlobal("fetch", async () => Response.json({ detail: "The server did not answer." }, { status: 502 }));
    await openRow().onTest();
    expect(hooks.toasts).toEqual([expect.objectContaining({ title: "The server did not answer." })]);
    expect(hooks.refreshes).toBe(0);
  });
});

describe("the switches and the description after a grant changed", () => {
  type Panel = { onSwitches: (p: object) => Promise<void>; onDescription: (t: string) => Promise<void> };

  it("say the plain words and read the access again", async () => {
    refusingGateway();
    const sheet = openRow() as unknown as Panel;
    await sheet.onSwitches({ always_confirm: true, read_only_key: false });
    await sheet.onDescription("Docs.");
    expect(hooks.toasts.map((t) => t.title)).toEqual([GRANT_CHANGED, GRANT_CHANGED]);
    expect(hooks.refreshes).toBe(2);
  });
});

describe("a save of Who can use after a grant changed", () => {
  it("the editor hands the words to the view, and writes nothing", async () => {
    const sent = refusingGateway();
    put(ACCESS_KEY, { services: [item()], readable: true } satisfies AccessList);
    const denied: string[] = [];
    const props = {
      item: item(),
      label: "Tally",
      onClose: () => undefined,
      onSaved: () => undefined,
      onDenied: (text: string) => void denied.push(text),
    };
    ofType<WhoCanUseBodyProps>(render(WhoCanUseDialog, props), WhoCanUseBody).onMode("admins");
    await (ofType<WhoCanUseBodyProps>(render(WhoCanUseDialog, props), WhoCanUseBody).onSave as () => Promise<void>)();
    expect(sent).toEqual(["GET /api/admin/integration-access"]);
    expect(denied).toEqual([GRANT_REFUSED]);
    expect(ofType<WhoCanUseBodyProps>(render(WhoCanUseDialog, props), WhoCanUseBody).saving).toBe(false);
  });

  it("the view closes the editor, says the words and reads the access again", () => {
    hooks.rules = { services: [item({ mode: "admins" })], readable: true } satisfies AccessList;
    const extra = ofType<{ rowExtra: (r: unknown) => ReactElement }>(view(), ConnectionList).rowExtra(MCP);
    ofType<{ onOpen: () => void }>(extra, WhoCanUseRow).onOpen();
    const dialog = ofType<{ onDenied: (text: string, err: unknown) => void }>(view(), WhoCanUseDialog);
    dialog.onDenied(GRANT_REFUSED, api.grantChanged());
    expect(find(view(), (el) => el.type === WhoCanUseDialog)).toBeNull();
    expect(hooks.toasts).toEqual([expect.objectContaining({ variant: "error", title: GRANT_CHANGED })]);
    expect(hooks.refreshes).toBe(1);
  });
});

describe("the remove confirm of an MCP server names its rule", () => {
  it("says the rule goes too when the server has one", () => {
    hooks.rules = { services: [item({ mode: "chosen", people: ["b@x.test"] })], readable: true } satisfies AccessList;
    openRow().onDisconnect();
    expect(removeConfirm(view())!.body).toBe(`Agents stop using it. ${RULE_GOES_TOO}`);
  });

  it("says nothing of a rule when the rules are read and hold none for it", () => {
    const none: AccessList[] = [
      { services: [item()], readable: true },
      { services: [], readable: true },
    ];
    for (const rules of none) {
      hooks.cells = [];
      hooks.rules = rules;
      openRow().onDisconnect();
      expect(removeConfirm(view())!.body).toBe("Agents stop using it.");
    }
  });

  it("says a rule may go when this member cannot read the rules, or its rule is unreadable", () => {
    // null: no admin:access:manage (403), or an org off INTEGRATION_ACCESS_ORGS (404).
    const unknown: Array<AccessList | null | undefined> = [
      null,
      undefined,
      { services: [item({ mode: "admins", readable: false })], readable: true },
      // A list that does not read. The gateway still deletes the key from an object.
      { services: [item({ mode: "admins", readable: false })], readable: false },
    ];
    for (const rules of unknown) {
      hooks.cells = [];
      hooks.rules = rules;
      openRow().onDisconnect();
      expect(removeConfirm(view())!.body).toBe(`Agents stop using it. ${RULE_MAY_GO}`);
    }
  });

  it("says a rule may go for a stored object with one bad key, as the gateway answers it", async () => {
    // `parse_rules` reads `{"mcp-tally": ..., "bad key!": ...}` as not readable, so
    // the GET answers each service as "admins" and the list as not readable.
    vi.stubGlobal("fetch", async () =>
      Response.json({
        services: [item({ mode: "admins", readable: false }), item({ service: "bad key!", kind: "", listed: false })],
        readable: false,
      }),
    );
    hooks.rules = await api.getIntegrationAccess();
    openRow().onDisconnect();
    expect(removeConfirm(view())!.body).toBe(`Agents stop using it. ${RULE_MAY_GO}`);
  });

  it("one confirm carries the rule line and the users text together (IN-10a)", () => {
    hooks.rules = { services: [item({ mode: "chosen", people: ["b@x.test"] })], readable: true };
    hooks.users = {
      available: true,
      listable: true,
      items: [{ kind: "app", id: "a1", name: "Board" }],
      total: { app: 1, workflow: 0, skill: 0 },
      hidden: { app: 0, workflow: 0, skill: 0 },
    };
    openRow().onDisconnect();
    const body = removeConfirm(view())!.body;
    expect(body).toContain(`Agents stop using it. ${RULE_GOES_TOO}`);
    expect(body).toContain("1 app stops working.");
    expect(body).toContain("These stop: Board.");
  });

  it("names the rule of a local connector too, and never of another kind", () => {
    const link = { ...MCP, detail: { name: "tally", transport: "link" } };
    expect(disconnectCopy(link, null, undefined, { rule: "ruled" }).body).toContain(RULE_GOES_TOO);
    expect(disconnectCopy(link, null, undefined, { rule: "unknown" }).body).toContain(RULE_MAY_GO);
    for (const rule of ["ruled", "unknown"] as const) {
      expect(disconnectCopy(row(), null, undefined, { rule }).body).not.toMatch(/rule/);
    }
  });
});
