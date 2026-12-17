/**
 * The acts of the Aroh chooser (task 6341). The same rules as the acts of
 * the default brand (task 6025, review of PR 4315), in `noMembershipActs.test.tsx`.
 *
 * 1. A check that finds no access says what does work. An invitation opens
 *    the app at the next sign-in only, so "still not a member" was false for
 *    an invited person.
 * 2. A check that nobody answered says so, and never "no access".
 * 3. A failed read of the accounts never signs out of every account.
 */
import { readFileSync } from "node:fs";
import { isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({
  signOutAll: vi.fn(async () => {}),
  addAccount: vi.fn(async () => true),
  useState: null as null | ((init: unknown) => unknown),
}));

// The suite has no DOM, so `acts` answers the hook itself. Everything else,
// and every other time, is the real React.
vi.mock("react", async (real) => {
  const actual = await real<typeof import("react")>();
  const useState = (init: unknown) => (h.useState ?? (actual.useState as (i: unknown) => unknown))(init);
  return { ...actual, useState };
});

vi.mock("next-auth/react", () => ({ useSession: () => ({ data: null }), signOut: vi.fn() }));
vi.mock("@/lib/accountSwitch", async (real) => ({
  ...(await real<Record<string, unknown>>()),
  signOutAll: h.signOutAll,
  addAccount: h.addAccount,
}));

import { NoMembershipChooserActs, STILL_NO_ACCESS } from "./NoMembership";

/** The order of the `useState` calls in `NoMembershipChooserActs`. */
const ERROR = 3;
const CHECKED = 4;

/** The tree of the acts, with each `useState` answered and each set recorded. */
function acts(onCheckAgain: () => Promise<void> = async () => {}, state: Record<number, unknown> = {}) {
  const sets: unknown[][] = [];
  h.useState = (init) => {
    const at = sets.push([]) - 1;
    return [at in state ? state[at] : init, (v: unknown) => sets[at].push(v)];
  };
  try {
    return { tree: NoMembershipChooserActs({ email: "someone@example.com", onCheckAgain }), sets };
  } finally {
    h.useState = null;
  }
}

function button(node: ReactNode, label: string): ReactElement<{ onClick: () => void }> | null {
  if (Array.isArray(node)) {
    for (const child of node) {
      const hit = button(child, label);
      if (hit) return hit;
    }
    return null;
  }
  if (!isValidElement(node)) return null;
  const props = node.props as { children?: ReactNode; onClick?: () => void };
  if (props.onClick && props.children === label) return node as ReactElement<{ onClick: () => void }>;
  return button(props.children, label);
}

async function press(tree: ReactNode, label: string): Promise<void> {
  const b = button(tree, label);
  expect(b, label).not.toBeNull();
  b!.props.onClick();
  for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r));
}

const accounts = (status: number, body: unknown) =>
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));

beforeEach(() => {
  vi.unstubAllGlobals();
  h.signOutAll.mockClear();
  h.addAccount.mockClear();
});

describe("I was invited — check again", () => {
  it("with no access, leads to the act that works", async () => {
    const { tree, sets } = acts();
    await press(tree, "I was invited — check again");
    expect(sets[CHECKED]).toEqual([false, true]);
    expect(sets[ERROR]).toEqual([null]);

    const after = acts(undefined, { [CHECKED]: true });
    const html = renderToStaticMarkup(after.tree);
    expect(STILL_NO_ACCESS).toBe("Still no access. If an admin invited you, sign out and sign in again.");
    expect(html).toContain(STILL_NO_ACCESS);
    expect(html).not.toContain("still not a member");
    expect(button(after.tree, "Sign out and sign in again")).not.toBeNull();
    // At rest, none of it shows.
    expect(renderToStaticMarkup(tree)).not.toContain(STILL_NO_ACCESS);
  });

  // Mutation: pass `refresh` itself, which swallows the fault, and this fails.
  it("with no answer, says that it could not check, and never that there is no access", async () => {
    const { tree, sets } = acts(async () => {
      throw new Error("unavailable");
    });
    await press(tree, "I was invited — check again");
    expect(sets[CHECKED]).toEqual([false]);
    expect(sets[ERROR]).toEqual([null, "Could not check. Check your connection, then try again."]);
  });

  it("is wired to the check that throws", () => {
    const gate = readFileSync(new URL("../AccessGate.tsx", import.meta.url), "utf8");
    expect(gate).toContain("onCheckAgain={() => checkAccessAgain(refresh)}");
  });

  it("the sign out and sign in again signs out", async () => {
    accounts(200, { enabled: true, active: { email: "someone@example.com" }, others: [] });
    await press(acts(undefined, { [CHECKED]: true }).tree, "Sign out and sign in again");
    expect(h.signOutAll).toHaveBeenCalledTimes(1);
  });
});

describe("Not you? (sign in with another address)", () => {
  // Mutation: read the accounts with `fetchAccounts`, and this signs out.
  it.each([500, 503])("a %i of the accounts read signs nobody out, and says why", async (status) => {
    accounts(status, {});
    const { tree, sets } = acts();
    await press(tree, "Not you?");
    expect(h.signOutAll).not.toHaveBeenCalled();
    expect(h.addAccount).not.toHaveBeenCalled();
    expect(sets[ERROR]).toEqual([null, "Could not open the sign-in page. Check your connection, then try again."]);
  });

  it("with the switcher on, keeps this account and opens the sign-in", async () => {
    accounts(200, { enabled: true, active: { email: "someone@example.com" }, others: [] });
    await press(acts().tree, "Not you?");
    expect(h.addAccount).toHaveBeenCalledTimes(1);
    expect(h.signOutAll).not.toHaveBeenCalled();
  });

  it("with the switcher off, signs out, because there is no slot", async () => {
    accounts(200, { enabled: false });
    await press(acts().tree, "Not you?");
    expect(h.signOutAll).toHaveBeenCalledTimes(1);
  });
});
