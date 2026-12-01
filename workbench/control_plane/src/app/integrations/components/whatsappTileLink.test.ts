// Task 4575: "Disconnect in API keys" opens the WhatsApp panel, not the first
// tile that is not configured. The runner has no DOM, so a small hook store
// runs a component as a function (as `accessWiring.test.ts` does). The test
// presses the button of the sheet, and it opens the API keys view on the
// address that the button pushed. The fetch is a stub.
import type { ReactElement, ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Connection } from "../lib/connections";
import { row } from "../lib/testRows";
import ApiKeysView from "./ApiKeysView";
import ConnectionList from "./ConnectionList";
import ConnectionSheet, { SheetBody, type SheetBodyProps } from "./ConnectionSheet";
import ConnectionsView from "./ConnectionsView";

const hooks = vi.hoisted(() => ({
  cells: [] as unknown[],
  at: 0,
  dirty: false,
  effects: [] as Array<() => void>,
  rows: [] as unknown,
  pushed: [] as string[],
  address: "/integrations",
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
  // An effect runs after a settled render, and only when its deps moved.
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
  useRouter: () => ({ push: (href: string) => hooks.pushed.push(href), replace: () => undefined }),
  useSearchParams: () => new URL(hooks.address, "http://x.test").searchParams,
}));
vi.mock("@/components/ui/Toast", () => ({ useToast: () => ({ show: () => undefined }) }));
vi.mock("@/components/AccessProvider", () => ({ useAccess: () => ({ access: { email: "dana@x.test" } }) }));
vi.mock("@/components/ViewModeProvider", () => ({ useViewMode: () => ({ isMobile: false }) }));
vi.mock("@/lib/phoneBarTap", () => ({ useCloseOnBarTap: () => undefined }));
vi.mock("@/lib/useCachedResource", () => ({
  useCachedResource: (key: string) => {
    const data = key === "integrations:connections" ? hooks.rows : null;
    return { data, loading: false, error: null, refresh: () => undefined };
  },
}));

/** Run a component until its state settles, effects included. */
function render<P>(component: (props: P) => unknown, props: P): ReactElement {
  for (let pass = 0; pass < 20; pass++) {
    hooks.at = 0;
    hooks.dirty = false;
    hooks.effects = [];
    const tree = component(props) as ReactElement;
    if (hooks.dirty) continue;
    hooks.effects.forEach((run) => run());
    if (!hooks.dirty) return tree;
  }
  throw new Error("The component did not settle.");
}

type Props = Record<string, unknown>;

/** The props of each element that matches, in tree order. */
function findAll(node: unknown, match: (el: ReactElement<Props>) => boolean): Props[] {
  if (Array.isArray(node)) return node.flatMap((child) => findAll(child, match));
  if (!node || typeof node !== "object" || !("props" in node)) return [];
  const el = node as ReactElement<Props>;
  return [...(match(el) ? [el.props] : []), ...findAll(el.props.children as ReactNode, match)];
}

const NUMBER: Connection = row({
  id: "whatsapp:w1",
  kind: "whatsapp",
  provider: "whatsapp",
  label: "Shop",
  owning_app: "whatsapp",
  scope: "member",
  owner: "dana@x.test",
  can_disconnect: false,
  // `_SETUP_HREF["whatsapp"]` of the gateway.
  setup_href: "/integrations?view=keys&service=whatsapp",
});

const service = (id: string, configured: boolean) => ({
  service: id, label: id, configured, category: "communication", description: "", env_vars: [],
});

beforeEach(() => {
  hooks.cells = [];
  hooks.pushed = [];
  hooks.address = "/integrations";
  hooks.rows = [NUMBER];
  vi.unstubAllGlobals();
  vi.stubGlobal("fetch", async (url: string) => {
    if (url === "/api/integrations/status") {
      // Apollo is first and not set up: the view picked it before this task.
      return Response.json([service("apollo", false), service("whatsapp", false)]);
    }
    if (url === "/api/whatsapp/accounts") return Response.json([{ id: "w1" }]);
    if (url === "/api/integrations/connections") return Response.json({ connections: [], unavailable: [] });
    return Response.json([]);
  });
});

/** The owner of the number reads the view, and does not manage integrations. */
const OWNER = { canRead: true, canManage: false };

/** Open the API keys view at `address`, on a screen of `width`. */
async function keysView(address: string, width: number) {
  hooks.cells = [];
  hooks.address = address;
  vi.stubGlobal("window", { innerWidth: width });
  render(ApiKeysView, OWNER);
  let tree = render(ApiKeysView, OWNER);
  await vi.waitFor(() => {
    tree = render(ApiKeysView, OWNER);
    expect(findAll(tree, (el) => el.props.selected !== undefined).length).toBeGreaterThan(0);
  });
  /** The service of each open panel: the sheet of a phone and the side panel. */
  const panels = () =>
    findAll(tree, (el) => el.props.agents !== undefined && el.props.onClose !== undefined).map(
      (p) => (p.api as { service: string }).service,
    );
  const close = () => {
    const panel = findAll(tree, (el) => el.props.agents !== undefined && el.props.onClose !== undefined)[0];
    (panel.onClose as () => void)();
    tree = render(ApiKeysView, OWNER);
  };
  return { panels, close };
}

/** Press "Disconnect in API keys" on the sheet of the number. Return the pushed address. */
function press(): string {
  let view = render(ConnectionsView, { canManage: true });
  (findAll(view, (el) => el.type === ConnectionList)[0].onOpen as (id: string) => void)(NUMBER.id);
  view = render(ConnectionsView, { canManage: true });
  const sheet = findAll(view, (el) => el.type === ConnectionSheet)[0] as unknown as SheetBodyProps;
  const body = SheetBody(sheet);
  expect(findAll(body, (el) => el.props.children === "You manage this connection.")).toHaveLength(1);
  const [button] = findAll(body, (el) => el.props.children === "Disconnect in API keys");
  (button.onClick as () => void)();
  return hooks.pushed[hooks.pushed.length - 1];
}

describe("Disconnect in API keys opens the WhatsApp panel (task 4575)", () => {
  it("at 1440, the button opens the WhatsApp panel", async () => {
    const address = press();
    expect(address).toBe("/integrations?view=keys&service=whatsapp");
    const { panels } = await keysView(address, 1440);
    // The phone sheet and the side panel are two elements of one choice.
    expect(panels()).toEqual(["whatsapp", "whatsapp"]);
  });

  it("at 1440, the named tile opens, and its close opens no other panel", async () => {
    const view = await keysView("/integrations?view=keys&service=whatsapp", 1440);
    expect(view.panels()).toEqual(["whatsapp", "whatsapp"]);
    view.close();
    expect(view.panels()).toEqual([]);
  });

  it("at 390, the named tile opens too, and a closed sheet stays closed", async () => {
    const view = await keysView("/integrations?view=keys&service=whatsapp", 390);
    expect(view.panels()).toEqual(["whatsapp", "whatsapp"]);
    view.close();
    expect(view.panels()).toEqual([]);
  });

  it("with no name, the view selects as before", async () => {
    expect((await keysView("/integrations?view=keys", 1440)).panels()).toEqual(["apollo", "apollo"]);
    expect((await keysView("/integrations?view=keys", 390)).panels()).toEqual([]);
  });

  it("with a name that no tile has, the view selects as before", async () => {
    const bad = "/integrations?view=keys&service=constructor";
    expect((await keysView(bad, 1440)).panels()).toEqual(["apollo", "apollo"]);
    expect((await keysView(bad, 390)).panels()).toEqual([]);
  });
});
