/**
 * The last route of each app with a Home, per account (AH-1,
 * `navigation_shell.md` §4.6.5, "Where I left off").
 *
 * - The routes are per account: one email in one organization.
 * - A sign-out clears them, through the two functions that clear the chat
 *   caches and the shell layout.
 * - The Home itself is never kept, so "Where I left off" never opens it.
 *
 * Mutations, seen to fail first: drop `clearLastRoutes` from
 * `clearSignedOutAccount`, and "clearSignedOutAccount clears the last
 * account's routes" fails. Let `routeToKeep` keep the Home, and "never keeps
 * the Home" fails.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { NavPane } from "@/lib/nav";
import {
  __newPageForTests,
  bindChatScope,
  chatScope,
  clearAccountNamespaces,
  clearSignedOutAccount,
  tidyChatStorage,
} from "@/lib/sessions";

import { clearLastRoutes, lastRouteKey, readLastRoutes, routeToKeep, writeLastRoute } from "./lastRoute";

class MemoryStorage {
  private map = new Map<string, string>();
  get length(): number {
    return this.map.size;
  }
  key(i: number): string | null {
    return [...this.map.keys()][i] ?? null;
  }
  getItem(k: string): string | null {
    return this.map.has(k) ? (this.map.get(k) as string) : null;
  }
  setItem(k: string, v: string): void {
    this.map.set(k, String(v));
  }
  removeItem(k: string): void {
    this.map.delete(k);
  }
}

const A = chatScope("Priya@Acme.example", "org-acme") as string;
const A_ELSEWHERE = chatScope("priya@acme.example", "org-beta") as string;
const B = chatScope("ben@beta.example", "org-beta") as string;

/** Fixture panes: AH-1 sets `home` on no real pane. */
const PANES: Pick<NavPane, "href" | "home">[] = [
  { href: "/projects", home: { href: "/projects/home", regions: {} } },
  { href: "/projects/agents" },
  { href: "/tasks" },
];

let storage: MemoryStorage;

beforeEach(() => {
  storage = new MemoryStorage();
  vi.stubGlobal("window", { localStorage: storage });
  vi.stubGlobal("localStorage", storage);
  __newPageForTests();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the routes are per account", () => {
  it("keys the routes by email and organization, case-folded", () => {
    expect(lastRouteKey(A)).toBe("cc-app-last-route:priya@acme.example|org-acme");
    expect(lastRouteKey(null)).toBeNull();
    expect(lastRouteKey("no-scope")).toBeNull();
  });

  it("reads back what it wrote, and nothing for another account", () => {
    writeLastRoute(A, "/projects", "/projects/list");
    expect(readLastRoutes(A)).toEqual({ "/projects": "/projects/list" });
    expect(readLastRoutes(A_ELSEWHERE)).toEqual({});
    expect(readLastRoutes(B)).toEqual({});
    writeLastRoute(null, "/projects", "/projects/x");
    expect(readLastRoutes(null)).toEqual({});
  });

  it("reads nothing from a value that is not a route map", () => {
    storage.setItem(lastRouteKey(A)!, "{not json");
    expect(readLastRoutes(A)).toEqual({});
    storage.setItem(lastRouteKey(A)!, JSON.stringify(["/projects"]));
    expect(readLastRoutes(A)).toEqual({});
    storage.setItem(lastRouteKey(A)!, JSON.stringify({ "/projects": 7, "/crm": "/crm/deals" }));
    expect(readLastRoutes(A)).toEqual({ "/crm": "/crm/deals" });
  });
});

describe("which route is kept", () => {
  it("keeps a route of a pane with a Home", () => {
    expect(routeToKeep("/projects/list", PANES)).toEqual({ pane: "/projects", route: "/projects/list" });
    expect(routeToKeep("/projects", PANES)).toEqual({ pane: "/projects", route: "/projects" });
  });

  it("never keeps the Home, a pane with no Home, or no path", () => {
    expect(routeToKeep("/projects/home", PANES)).toBeNull();
    expect(routeToKeep("/projects/home/x", PANES)).toBeNull();
    expect(routeToKeep("/tasks/x", PANES)).toBeNull();
    expect(routeToKeep(null, PANES)).toBeNull();
    expect(routeToKeep("/projectsx", PANES)).toBeNull();
  });

  it("the longest pane wins, so a child pane with no Home keeps nothing", () => {
    expect(routeToKeep("/projects/agents/map", PANES)).toBeNull();
  });
});

describe("a sign-out clears the account's routes", () => {
  it("clears every organization of one email, and keeps another account's", () => {
    writeLastRoute(A, "/projects", "/projects/a");
    writeLastRoute(A_ELSEWHERE, "/projects", "/projects/b");
    writeLastRoute(B, "/projects", "/projects/c");
    clearLastRoutes(["Priya@Acme.example"]);
    expect(readLastRoutes(A)).toEqual({});
    expect(readLastRoutes(A_ELSEWHERE)).toEqual({});
    expect(readLastRoutes(B)).toEqual({ "/projects": "/projects/c" });
  });

  it("clearSignedOutAccount clears the last account's routes", () => {
    bindChatScope(A);
    tidyChatStorage(A);
    writeLastRoute(A, "/projects", "/projects/a");
    writeLastRoute(B, "/projects", "/projects/c");
    clearSignedOutAccount();
    expect(readLastRoutes(A)).toEqual({});
    expect(readLastRoutes(B)).toEqual({ "/projects": "/projects/c" });
  });

  it("clearAccountNamespaces clears the routes of every account it names", () => {
    writeLastRoute(A, "/projects", "/projects/a");
    writeLastRoute(B, "/projects", "/projects/c");
    clearAccountNamespaces(["priya@acme.example", "ben@beta.example"]);
    expect(readLastRoutes(A)).toEqual({});
    expect(readLastRoutes(B)).toEqual({});
  });
});
