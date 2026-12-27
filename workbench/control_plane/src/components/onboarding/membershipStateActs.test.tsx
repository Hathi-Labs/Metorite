/**
 * SGN-2 (task 6615): each press of the paused, removed and invited screens does
 * what its label says, with and without another account in this browser.
 */
import { isValidElement, type ReactElement, type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({
  signOutAll: vi.fn(async () => {}),
  signOutThis: vi.fn(async () => "one"),
  addAccount: vi.fn(async () => true),
  useState: null as null | ((init: unknown) => unknown),
}));

// The suite has no DOM, so the test answers the hook (`noMembershipActs.test.tsx`).
vi.mock("react", async (real) => {
  const actual = await real<typeof import("react")>();
  const useState = (init: unknown) => (h.useState ?? (actual.useState as (i: unknown) => unknown))(init);
  return { ...actual, useState };
});
vi.mock("next-auth/react", () => ({ useSession: () => ({ data: null }), signOut: vi.fn() }));
vi.mock("@/lib/accountSwitch", async (real) => ({
  ...(await real<Record<string, unknown>>()),
  signOutAll: h.signOutAll,
  signOutThis: h.signOutThis,
  addAccount: h.addAccount,
}));

import type { ClosedState } from "@/lib/access";
import { MembershipStateActs } from "./MembershipStateScreen";

/** The order of the `useState` calls in `MembershipStateActs`. */
const SHOW_HELD = 1;
const ERROR = 2;
const ME = "someone@example.com";
const OTHER = { slot: 0, email: "b@other.example" };

function button(node: ReactNode, label: string): ReactElement<{ onClick: () => void }> | null {
  if (Array.isArray(node)) return node.reduce((hit, child) => hit ?? button(child, label), null);
  if (!isValidElement(node)) return null;
  const props = node.props as { children?: ReactNode; onClick?: () => void };
  if (props.onClick && props.children === label) return node as ReactElement<{ onClick: () => void }>;
  return button(props.children, label);
}

async function press(state: ClosedState, label: string): Promise<unknown[][]> {
  const sets: unknown[][] = [];
  h.useState = (init) => {
    const at = sets.push([]) - 1;
    return [init, (v: unknown) => sets[at].push(v)];
  };
  let tree: ReactNode;
  try {
    tree = MembershipStateActs({ state, email: ME });
  } finally {
    h.useState = null;
  }
  const b = button(tree, label);
  expect(b, label).not.toBeNull();
  b!.props.onClick();
  for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r));
  return sets;
}

const accounts = (status: number, body: unknown) =>
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));
const holding = (...others: unknown[]) => accounts(200, { enabled: true, active: { email: ME }, others });

beforeEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("Sign in again, for an invited person", () => {
  // Mutation: use `signOutOf`, and this lands in the company of the other account.
  it("opens the sign-in page and keeps the other account", async () => {
    holding(OTHER);
    await press("invited", "Sign in again");
    expect(h.addAccount).toHaveBeenCalledTimes(1);
    expect(h.signOutThis).not.toHaveBeenCalled();
    expect(h.signOutAll).not.toHaveBeenCalled();
  });

  it.each([
    ["the switcher off", { enabled: false }],
    ["no other account", { enabled: true, active: { email: ME }, others: [] }],
  ])("with %s, signs out, which opens the sign-in page", async (_name, body) => {
    accounts(200, body);
    await press("invited", "Sign in again");
    expect(h.signOutAll).toHaveBeenCalledTimes(1);
    expect(h.addAccount).not.toHaveBeenCalled();
  });

  it("with no answer, signs nobody out and says so", async () => {
    accounts(503, {});
    const sets = await press("invited", "Sign in again");
    expect(h.signOutAll).not.toHaveBeenCalled();
    expect(sets[ERROR]).toEqual([null, "Could not open the sign-in page. Check your connection, then try again."]);
  });
});

describe.each(["suspended", "removed"] as const)("a %s person", (state) => {
  it("signs out of this address alone when the browser holds another", async () => {
    holding(OTHER);
    await press(state, "Sign out");
    expect(h.signOutThis).toHaveBeenCalledWith(ME, OTHER);
    expect(h.signOutAll).not.toHaveBeenCalled();
  });

  it("reads the accounts that the browser holds, on Use another address", async () => {
    holding(OTHER);
    const sets = await press(state, "Use another address");
    expect(sets[SHOW_HELD]).toEqual([true]);
    expect(h.addAccount).not.toHaveBeenCalled();
  });

  it("opens the sign-in page when the browser holds no other", async () => {
    holding();
    await press(state, "Use another address");
    expect(h.addAccount).toHaveBeenCalledTimes(1);
    expect(h.signOutThis).not.toHaveBeenCalled();
  });
});
