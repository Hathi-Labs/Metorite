// WS-20 WA-C4b (spec `whatsapp_message_manager.md` §12.4.2, B5): the Numbers
// page draws the notice of a refused number, and it drops the bell row of a
// number that leaves.
//
// The runner has no DOM. A small hook store runs the page as a function.
import type { ReactElement } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { needsKey } from "@/lib/shell/needs";

import type { WaAccount } from "../lib/types";
import { ReconnectNotice, SyncBadge } from "./NumberState";
import NumbersPage from "./page";

const hooks = vi.hoisted(() => ({
  cells: [] as unknown[],
  at: 0,
  effects: [] as Array<() => void>,
  accounts: [] as unknown[],
  invalidated: [] as string[],
}));
vi.mock("react", async (importOriginal) => {
  const real = await importOriginal<typeof import("react")>();
  function useState(initial: unknown) {
    const i = hooks.at++;
    if (!(i in hooks.cells)) hooks.cells[i] = initial;
    return [hooks.cells[i], (next: unknown) => void (hooks.cells[i] = next)];
  }
  const fake = { useState, useCallback: (f: unknown) => f, useEffect: (run: () => void) => void hooks.effects.push(run) };
  return { ...real, ...fake, default: { ...real, ...fake } };
});
vi.mock("../lib/api", () => ({
  fetchAccounts: async () => hooks.accounts,
  disconnectAccount: async () => ({ ok: true }),
  startHistoryImport: async () => ({ ok: true }),
}));
vi.mock("@/lib/dataCache", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/dataCache")>()),
  invalidate: (match: unknown) => void hooks.invalidated.push(String(match)),
}));

const draw = () => {
  hooks.at = 0;
  hooks.effects = [];
  return NumbersPage() as ReactElement;
};
/** Each element of the tree that passes. */
function all(node: unknown, match: (el: ReactElement) => boolean): Array<Record<string, unknown>> {
  if (Array.isArray(node)) return node.flatMap((n) => all(n, match));
  if (!node || typeof node !== "object" || !("props" in node)) return [];
  const el = node as ReactElement<{ children?: unknown }>;
  return [...(match(el) ? [el.props as Record<string, unknown>] : []), ...all(el.props.children, match)];
}
async function page() {
  draw();
  hooks.effects.forEach((run) => run());
  await Promise.resolve();
  await Promise.resolve();
  return draw();
}
const account = (id: string, marked: boolean) =>
  ({ id, phone_number: "+91 1", display_name: id, sync_status: marked ? "reauth_needed" : "live",
     needs_reconnect: marked }) as WaAccount;

beforeEach(() => {
  Object.assign(hooks, { cells: [], accounts: [account("marked", true), account("healthy", false)], invalidated: [] });
  vi.stubGlobal("confirm", () => true);
});

describe("the Numbers page (wa-reauth-numbers-page)", () => {
  it("gives each number to the badge and to the notice", async () => {
    const tree = await page();
    for (const part of [SyncBadge, ReconnectNotice]) {
      expect(all(tree, (el) => el.type === part).map((p) => (p.account as WaAccount).id)).toEqual(["marked", "healthy"]);
    }
  });

  it.each([[0, [needsKey()]], [1, []]])("drops the bell row with the refused number only (%i)", async (at, dropped) => {
    const buttons = all(await page(), (el) => el.props !== null && (el.props as { title?: string }).title === "Disconnect this number");
    expect(buttons).toHaveLength(2);
    (buttons[at].onClick as () => void)();
    await new Promise((done) => setTimeout(done, 0));
    expect(hooks.invalidated).toEqual(dropped);
  });
});
