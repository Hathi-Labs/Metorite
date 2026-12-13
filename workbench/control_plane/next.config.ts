import { existsSync } from "node:fs";
import { join } from "node:path";
import type { NextConfig } from "next";

import { brandKey } from "./src/lib/brand";
import { brandIconRewrites } from "./src/lib/brandIcons";

/**
 * WS-55 EA-4a (`external_agent_access.md` §10.5): the consent page of an
 * outside agent may never sit in a frame. A page that approves an agent with
 * one click is a clickjacking target, so no other site may frame it. CSP
 * `frame-ancestors` is the rule of modern browsers, and `X-Frame-Options` is
 * the same rule for older ones. `/connect/:path*` also matches `/connect`.
 * Fence: `e2e/connect-authorize.spec.ts` reads both headers off the page.
 */
const CONNECT_FRAME_HEADERS = [
  { key: "Content-Security-Policy", value: "frame-ancestors 'none'" },
  { key: "X-Frame-Options", value: "DENY" },
];

/**
 * Task 5202: the package preview may be framed by its own origin only. The
 * layout probe frames it from the same origin (`layoutProbe.ts` `frameUrl`).
 * A hostile page must not frame it with the session of the member, because a
 * framed preview honours `?layout_probe=empty` and shows an app with no rows.
 * No other CSP header is set on this path, so nothing is duplicated.
 * Fence: `src/lib/frameHeaders.test.ts`.
 */
const SAME_ORIGIN_FRAME_HEADERS = [
  { key: "Content-Security-Policy", value: "frame-ancestors 'self'" },
  { key: "X-Frame-Options", value: "SAMEORIGIN" },
];

/**
 * AI Studio A1 + E1 (`ai_studio.md` §14): one library at `/studio`. The old
 * panes redirect there. `/build/apps` is an EXACT source, so the run page
 * (`/build/apps/:slug`) and the Workshop (`/build/apps/:slug/edit`) are not
 * redirected. `/api/workflows/**` is not touched either.
 * Fence: `src/lib/studioRedirects.test.ts`.
 */
export const STUDIO_REDIRECTS = [
  { source: "/workflows", destination: "/studio", permanent: true },
  { source: "/workflows/:id", destination: "/studio/workflows/:id", permanent: true },
  { source: "/build/apps", destination: "/studio", permanent: true },
  { source: "/build/agents", destination: "/studio", permanent: true },
  // STB-1: the old API connector page. It was a client-side redirect.
  { source: "/apis", destination: "/integrations", permanent: true },
];

/**
 * AROH-3d (task 4568): the favicon slot. A brand that is not Metorite serves
 * its own icon from `public/brand/<key>/` for each file that exists there at
 * build time. Metorite, and a brand with no files, get no rewrite.
 * Fence: `src/lib/brandIcons.test.ts`.
 */
const BRAND_ICON_REWRITES = brandIconRewrites(
  brandKey(process.env.BRAND ?? process.env.NEXT_PUBLIC_BRAND),
  (publicPath) => existsSync(join(process.cwd(), "public", publicPath)),
);

const nextConfig: NextConfig = {
  // AROH-3 (task 4240): the brand of this build, from the one setting
  // `BRAND`. Next inlines it at `next build`, into the server and the
  // browser code. Unset means Metorite (`src/lib/brand.ts`).
  env: { NEXT_PUBLIC_BRAND: process.env.BRAND ?? process.env.NEXT_PUBLIC_BRAND ?? "" },
  async redirects() {
    return STUDIO_REDIRECTS;
  },
  // `beforeFiles`, so a brand file wins over the Metorite file of the same
  // path, the app-dir icon routes included.
  async rewrites() {
    return { beforeFiles: BRAND_ICON_REWRITES, afterFiles: [], fallback: [] };
  },
  async headers() {
    return [
      { source: "/connect/:path*", headers: CONNECT_FRAME_HEADERS },
      // WS-55 EA-19d (§10.9 question 3): the page that makes a box token
      // shows a secret once, so no other site may frame it either.
      { source: "/integrations/:path*", headers: CONNECT_FRAME_HEADERS },
      // Task 5202. `:path*` matches the bare path too.
      { source: "/studio/package-preview/:path*", headers: SAME_ORIGIN_FRAME_HEADERS },
    ];
  },
  // 🔴 **The deploy builds BESIDE the running build, never over it.**
  //
  // `scripts/vps_apply.sh` sets `NEXT_DIST_DIR=.next.staging`, builds into it,
  // and renames it onto `.next` only after the build succeeds. Without this
  // override the only way to get a clean build was `rm -rf .next` FIRST, which
  // deletes the directory the running server is serving from.
  //
  // Measured 2026-09-01: `app.metorite.com` answered HTTP 500 on every route
  // while `acb-workbench` restart-looped every 5s — "Could not find a
  // production build in the '.next' directory" — for the whole build. A build
  // that FAILED left it that way permanently.
  distDir: process.env.NEXT_DIST_DIR || ".next",
  // Task 6303 (2026-12-13): the production box skips the type check of
  // `next build`. With the check on, Next starts a second Node process for
  // it, and that process gets the same heap cap as the build. Two such
  // processes on the 8 GB box made the kernel kill the build (SIGKILL).
  // `scripts/vps_apply.sh` sets NEXT_SKIP_TYPECHECK=1 for the box build only.
  // The deploy workflow type-checks the same commit before the box gets it
  // (`.github/workflows/deploy.yml`, job `workbench-types`). Every other build keeps
  // the check. Fence: `tests/unit/test_deploy_next_build_swap.py`.
  typescript: { ignoreBuildErrors: process.env.NEXT_SKIP_TYPECHECK === "1" },
  // esbuild (used by /api/artifacts/compile to bundle React artifacts) ships a
  // native binary. Tracing it into the server bundle fails the build outright —
  // Next tries to parse the executable as source and dies on its non-UTF8 bytes.
  // Keeping it external makes the route `require` it at runtime instead.
  serverExternalPackages: ["esbuild"],
  // The browser suite sets E2E_NO_TURBOPACK_CACHE (`playwright.config.ts`), so
  // its dev server writes no Turbopack disk cache. Plain `next dev` keeps the
  // cache. Fence: `src/lib/e2eGate.test.ts`.
  experimental: {
    // Next buffers each request body for src/proxy.ts (it matches every path)
    // and keeps only the first 10 MB by default, which cut a 14 MB chat upload
    // (task 3811). 100 MB covers the largest single request: Knowledge import
    // total (100 MB), workspace file (50 MB), chat upload (25 MB). The fence is
    // src/lib/proxyBodyLimit.test.ts.
    proxyClientMaxBodySize: "100mb",
    turbopackFileSystemCacheForDev: process.env.E2E_NO_TURBOPACK_CACHE !== "1",
  },
  images: {
    remotePatterns: [
      // Clearbit logo API — high-quality company logos
      { protocol: "https", hostname: "logo.clearbit.com" },
      // Google favicon service — universal fallback, works for every domain
      { protocol: "https", hostname: "www.google.com" },
      // DuckDuckGo favicon service — additional fallback
      { protocol: "https", hostname: "icons.duckduckgo.com" },
    ],
  },
};

export default nextConfig;
