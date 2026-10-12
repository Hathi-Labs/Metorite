/**
 * OrgLinkGate's Suspense fallback is never the page (2026-10-12). R7 fence
 * `org-link-gate-fallback` (MT-1k, org-aware links).
 *
 * The gate calls `useSearchParams`, so it needs a Suspense boundary. Until
 * 2026-10-12 the fallback was the page itself (`children`). On a cold load
 * React drew that copy, then threw it away and drew the real one. The app
 * bar and every page mounted twice, and the first copy's state and requests
 * were lost. The page copy was also drawn before the gate had read `org`.
 *
 * These checks fail on that build:
 *   1. While the search params suspend, the gate draws nothing, and no page.
 *   2. Once they resolve with no `org`, the gate draws the page.
 *   3. The source gives the boundary `fallback={null}`, and no fallback
 *      names `children`.
 * The browser count is `e2e/shell-bar.spec.ts`, "a cold load of /tasks mounts
 * the app bar once". The org-link rule is `lib/orgLink.test.ts`.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { NO_ACCESS } from "@/lib/access";

/** What `useSearchParams` does in this render: suspend, or answer. */
const params: { pending: boolean } = { pending: true };
/** A promise that never settles, so the boundary stays on its fallback. */
const never = new Promise<never>(() => {});

vi.mock("next/navigation", () => ({
  useSearchParams: () => {
    if (params.pending) throw never;
    return new URLSearchParams("");
  },
}));

vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({
    access: {
      ...NO_ACCESS,
      authenticated: true,
      email: "asha@example.com",
      organization: { id: "org1", slug: "acme", display_name: "Acme" },
    },
    loading: false,
    stale: false,
    refresh: async () => {},
  }),
}));

vi.mock("@/components/AccountSwitcher", () => ({
  SwitchingCover: () => createElement("div", { "data-switching-cover": "" }),
}));

const { default: OrgLinkGate } = await import("@/components/OrgLinkGate");

const PAGE = createElement("section", { "data-page": "" }, "The page");
const draw = () => renderToStaticMarkup(createElement(OrgLinkGate, null, PAGE));

describe("OrgLinkGate's Suspense fallback", () => {
  beforeEach(() => {
    params.pending = true;
  });

  it("draws no page while the search params suspend", () => {
    const html = draw();
    expect(html).not.toContain("data-page");
    expect(html).not.toContain("The page");
  });

  it("draws the page once the params resolve with no org", () => {
    params.pending = false;
    expect(draw()).toContain("The page");
  });

  it("gives the boundary a null fallback, never the page", () => {
    const here = fileURLToPath(new URL(".", import.meta.url));
    const src = readFileSync(join(here, "OrgLinkGate.tsx"), "utf-8");
    // Comments out, so the history in the doc comment does not count.
    const code = src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
    expect(code).toMatch(/<Suspense fallback=\{null\}>/);
    expect(code).not.toMatch(/fallback=\{[^}]*children/);
  });
});
