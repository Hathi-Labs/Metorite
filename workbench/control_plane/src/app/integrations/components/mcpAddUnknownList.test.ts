// INT-WALK-4 (task 5189): an MCP add asks before it replaces, also when the
// console does not know the names of the org's servers.
//
// Two cases, for both add flows (AddMcpModal and McpConnectPanel):
//
// 1. The list is null (not read). The form blocks the add, so no request goes.
// 2. The "mcp" source of the list failed. The gateway then sends the other
//    rows and `unavailable: ["mcp"]`, so the console knows no MCP name. Each
//    add still sends `create_only: true` (task 5186). The gateway answers 409
//    `name_taken` for a name that the org has, and the form shows the replace ask.
//
// The runner has no DOM. A small hook store runs a component as a function,
// as `accessWiring.test.ts` does. The fetch is a stub.
import type { ReactElement } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { mcpCatalog } from "@/lib/connectors";

import * as api from "../lib/api";
import ConfirmDialog from "@/components/ui/ConfirmDialog";

import { removeCopy } from "../lib/catalog";
import { GRANT_CHANGED, RULE_GOES_TOO, RULE_MAY_GO, mcpName } from "../lib/connections";
import { NAMES_UNKNOWN } from "../lib/honest";
import { row } from "../lib/testRows";
import AddMcpModal, { McpFormFields, ReplaceServerNotice } from "./AddMcpModal";
import McpConnectPanel, { McpConnectForm } from "./McpConnectPanel";

const hooks = vi.hoisted(() => ({
  cells: [] as unknown[],
  at: 0,
  dirty: false,
  effects: [] as Array<() => void>,
  refreshes: 0,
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
  // `useId` takes no cell, so the form can run inside the panel's store.
  const fake = {
    useState,
    useRef,
    useEffect,
    useId: () => "id",
    useMemo: (make: () => unknown) => make(),
    useCallback: (f: unknown) => f,
  };
  return { ...real, ...fake, default: { ...real, ...fake } };
});
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => undefined, replace: () => undefined }),
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("@/components/ViewModeProvider", () => ({ useViewMode: () => ({ isMobile: false }) }));
vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({
    access: { email: "a@x.test" },
    refresh: async () => {
      hooks.refreshes++;
    },
  }),
}));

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

type ButtonProps = { disabled?: boolean; onClick?: () => Promise<void>; children?: unknown; type?: string };

/** The button whose label is one of `labels`. */
const button = (tree: unknown, labels: string[]) =>
  find<ButtonProps>(tree, (el) => labels.includes(String((el.props as ButtonProps).children)));

/** The text nodes of a tree, joined. */
function text(node: unknown): string {
  if (Array.isArray(node)) return node.map(text).join(" ");
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (!node || typeof node !== "object" || !("props" in node)) return "";
  return text((node as ReactElement<{ children?: unknown }>).props.children);
}

const settle = () => new Promise((done) => setTimeout(done, 0));

const TAKEN = {
  detail: {
    code: "name_taken",
    message: "A server with this name is already connected. Choose another name, or replace it.",
  },
};

/** A gateway that answers each add with 409 `name_taken`. It records each body. */
function takenGateway(): Array<Record<string, unknown>> {
  const bodies: Array<Record<string, unknown>> = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url === "/api/integrations/mcp" && init?.method === "POST") {
      bodies.push(JSON.parse(String(init.body)));
      return Response.json(TAKEN, { status: 409 });
    }
    return Response.json({}, { status: 500 });
  });
  return bodies;
}

/** A gateway that refuses each add with the 403 of a permission check (task 5189). */
function refusingGateway(): number[] {
  const adds: number[] = [];
  vi.stubGlobal("fetch", async () => {
    adds.push(1);
    return Response.json({ detail: "Forbidden: missing permission(s) ['integrations:manage']." }, { status: 403 });
  });
  return adds;
}

beforeEach(() => {
  hooks.cells = [];
  hooks.refreshes = 0;
  vi.unstubAllGlobals();
});

describe("the names of a list whose mcp source failed", () => {
  it("are known and empty, never null, so an add can go out", async () => {
    vi.stubGlobal("fetch", async () =>
      Response.json({ connections: [row({ id: "zoho:1" })], unavailable: ["mcp"] }),
    );
    const rows = await api.getConnections();
    const names = rows!.flatMap((r) => (r.kind === "mcp" ? (mcpName(r) ?? []) : []));
    expect(names).toEqual([]);
  });
});

describe("AddMcpModal", () => {
  const props = (existingNames: readonly string[] | null) => ({
    onClose: () => undefined,
    onAdded: () => undefined,
    existingNames,
  });

  function fill(existingNames: readonly string[] | null) {
    const tree = render(AddMcpModal, props(existingNames));
    const fields = ofType<{ form: object; onChange: (f: object) => void }>(tree, McpFormFields);
    fields.onChange({ ...fields.form, name: "brave", url: "https://mcp.example.com/sse" });
    return render(AddMcpModal, props(existingNames));
  }

  it("with a null list, blocks the add and says why", () => {
    const bodies = takenGateway();
    const tree = fill(null);
    expect(button(tree, ["Add server"])?.disabled).toBe(true);
    expect(text(tree)).toContain(NAMES_UNKNOWN);
    expect(bodies).toEqual([]);
  });

  it("with no known name, sends create_only, and the 409 opens the replace ask", async () => {
    const bodies = takenGateway();
    const tree = fill([]);
    const add = button(tree, ["Add server"])!;
    expect(add.disabled).toBe(false);
    await add.onClick!();
    expect(bodies).toHaveLength(1);
    expect(bodies[0]).toMatchObject({ name: "brave", create_only: true });
    const after = render(AddMcpModal, props([]));
    expect(ofType<{ name: string; agreed: boolean }>(after, ReplaceServerNotice)).toMatchObject({
      name: "brave",
      agreed: false,
    });
    // The Replace stays off until the member ticks the ask.
    expect(button(after, ["Replace server"])?.disabled).toBe(true);
  });

  it("after a grant changed, says so and reads the access again", async () => {
    refusingGateway();
    await button(fill([]), ["Add server"])!.onClick!();
    expect(text(render(AddMcpModal, props([])))).toContain(GRANT_CHANGED);
    expect(hooks.refreshes).toBe(1);
  });
});

describe("McpConnectPanel", () => {
  const entry = mcpCatalog().find((e) => e.signin === "key" && e.header && e.variants.length === 1)!;
  const props = (existingNames: readonly string[] | null) => ({
    entry,
    existingNames,
    onClose: () => undefined,
    onSignin: () => undefined,
    onChanged: () => undefined,
    onTested: () => undefined,
  });
  type FormProps = Parameters<typeof McpConnectForm>[0];
  const form = (tree: unknown) => ofType<FormProps>(tree, McpConnectForm);

  function withToken(existingNames: readonly string[] | null) {
    form(render(McpConnectPanel, props(existingNames))).onToken("secret-token");
    return render(McpConnectPanel, props(existingNames));
  }

  it("has a catalog entry with a key to test", () => {
    expect(entry).toBeDefined();
  });

  it("with a null list, blocks the add and says why", () => {
    const bodies = takenGateway();
    const f = form(withToken(null));
    expect(f.existingNames).toBeNull();
    const drawn = McpConnectForm(f) as ReactElement;
    expect(button(drawn, ["Add and connect"])?.disabled).toBe(true);
    expect(text(drawn)).toContain(NAMES_UNKNOWN);
    // A press of Enter in the form goes nowhere.
    let submitted = false;
    const blocked = { ...f, onSubmit: () => void (submitted = true) };
    (McpConnectForm(blocked) as ReactElement<{ onSubmit: (e: { preventDefault: () => void }) => void }>).props.onSubmit({
      preventDefault: () => undefined,
    });
    expect(submitted).toBe(false);
    expect(bodies).toEqual([]);
  });

  it("with no known name, sends create_only, and the 409 opens the replace ask", async () => {
    const bodies = takenGateway();
    const f = form(withToken([]));
    expect(button(McpConnectForm(f), ["Add and connect"])?.disabled).toBe(false);
    f.onSubmit();
    await settle();
    expect(bodies).toHaveLength(1);
    expect(bodies[0]).toMatchObject({ name: entry.id, create_only: true });
    const after = form(render(McpConnectPanel, props([])));
    expect(after.existingNames).toEqual([entry.id]);
    const drawn = McpConnectForm(after) as ReactElement;
    expect(ofType<{ name: string; agreed: boolean }>(drawn, ReplaceServerNotice)).toMatchObject({
      name: entry.id,
      agreed: false,
    });
    expect(button(drawn, ["Replace and connect"])?.disabled).toBe(true);
  });

  it("its remove confirm says that a rule may go, because the remove deletes it (task 5189)", async () => {
    // The add passes, the list holds the new row, and its Test fails, so the panel offers Remove.
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (url === "/api/integrations/mcp" && init?.method === "POST") return Response.json({ ok: true }, { status: 201 });
      if (url.startsWith("/api/integrations/connections")) {
        return Response.json({
          connections: [row({ id: `mcp:${entry.id}`, kind: "mcp", provider: "mcp", detail: { name: entry.id } })],
        });
      }
      return Response.json({ ok: false, tools: null, error: "unauthorized" });
    });
    form(withToken([])).onSubmit();
    await settle();
    await settle();
    const confirm = ofType<{ body: string; title: string }>(render(McpConnectPanel, props([])), ConfirmDialog);
    expect(confirm.title).toBe(`Remove the server ${entry.id}?`);
    expect(confirm.body).toContain(RULE_MAY_GO);
    // A panel that knew a rule would say it for sure, and one that knew none says nothing.
    expect(removeCopy("x", "ruled").body).toContain(RULE_GOES_TOO);
    expect(removeCopy("x", "none").body).not.toMatch(/rule/);
  });

  it("after a grant changed, says so and reads the access again", async () => {
    refusingGateway();
    form(withToken([])).onSubmit();
    await settle();
    expect(form(render(McpConnectPanel, props([]))).error).toBe(GRANT_CHANGED);
    expect(hooks.refreshes).toBe(1);
  });
});
