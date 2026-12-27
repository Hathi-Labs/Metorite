import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 45_000,
  retries: process.env.CI ? 1 : 0,
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  use: {
    // ── `localhost`, NOT `127.0.0.1`, and this is load-bearing ──────────────
    //
    // Next 16's dev server blocks `/_next/*` dev resources from an origin it
    // does not recognise, and it does NOT treat `127.0.0.1` as the same origin
    // as `localhost`. On the IP the server-rendered HTML still arrives — so the
    // page LOOKS right, shell and all — but the client bundle is refused,
    // hydration never completes, no effect runs, and no fetch is ever issued.
    // Every spec then times out waiting for data nothing requested, and the
    // page snapshot shows a permanent "Loading …".
    //
    // Measured 2026-08-21: identical run, identical stubs, hostname the only
    // variable — `127.0.0.1` renders "Loading projects…" forever, `localhost`
    // renders the tree. The server prints the reason, but it goes to the
    // webServer log where a failing run does not surface it:
    //   ⚠ Blocked cross-origin request to Next.js dev resource
    //     /_next/webpack-hmr from "127.0.0.1".
    //
    // The alternative fix is `allowedDevOrigins: ['127.0.0.1']` in
    // next.config — deliberately NOT taken: it relaxes a dev-server safety
    // default across the whole app to solve a test-only addressing problem.
    baseURL: "http://localhost:3101",
    // A page.goto that waits on a stalled server must fail in one minute with
    // its own message. Without this it waits for the whole test timeout, which
    // is 2 minutes in the assistant specs. A cold compile of one route takes
    // far less than a minute (measured 2026-10-20: 50 s for a test that opens
    // every page).
    navigationTimeout: 60_000,
    headless: true,
    viewport: { width: 1280, height: 800 },
    trace: "on-first-retry",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      // ── What CI gates (H-27) ─────────────────────────────────────────────
      //
      // 🔴 **The whole suite is not green, and pretending otherwise is how a
      // gate gets deleted instead of fixed.** Measured 2026-09-22 on `main`,
      // one full `--project=chromium` run: **62 passed, 33 failed, 18 fixme**,
      // in 8 minutes. Wiring all of it in as a blocking check would have made
      // `main` red on the next push.
      //
      // So this project is the part that holds TODAY, and `testIgnore` below
      // is the quarantine register — dated, named, and owed. Everything left
      // out of it runs and must stay green.
      //
      // ⚠️ **`--project=chromium` still runs EVERYTHING.** That is deliberate.
      // The local run is the honest picture, and the rot has to stay visible
      // to the person who can fix it. A quarantine that hides its contents is
      // the same defect as a suite nothing runs, one level up.
      //
      // ⚠️ **Adding a name below removes a fence.** Take one out when you fix
      // it. Nothing removes an entry automatically, and nothing will notice if
      // this list only ever grows — that is the failure mode to watch.
      name: "ci",
      testIgnore: [
        // 9 of 10 failing — a shared primitive, so worth the most attention.
        "**/modal.spec.ts",
        // 6 of 9 failing. `getByText("Memory (2)")` finds nothing: the chat
        // surface moved and the spec did not follow it.
        "**/chat.spec.ts",
        // 4 of 12 failing.
        "**/theming.spec.ts",
        // 2 of 13 failing.
        "**/email-search.spec.ts",
        // 1 of 1 failing.
        "**/email.spec.ts",
      ],
      use: {
        ...devices["Desktop Chrome"],
        ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH
          ? { launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } }
          : {}),
      },
    },
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        // Escape hatch for environments where the browser build @playwright/test
        // pins is not the one installed — a container image that ships Chromium
        // at a fixed path, for instance. Unset it and Playwright resolves its
        // own bundled browser exactly as before, so this changes nothing by
        // default; it only removes the need to patch this file by hand.
        ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH
          ? { launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } }
          : {}),
      },
    },
    {
      // ── The visual-review rig, deliberately OUT of the default run ────────
      //
      // A capture rig asserts nothing. Left in the `chromium` project it would
      // add minutes to every suite run and report "passed" without testing
      // anything, and a suite full of tests that cannot fail is how people
      // learn to ignore the suite.
      //
      // Playwright's default testMatch only takes `*.spec.ts` and `*.test.ts`,
      // so a `.visual.ts` file is already invisible to `chromium`. This project
      // is the door that reaches it:
      //
      //     npx playwright test --project=visual
      //     npx playwright test e2e/visual/mine.visual.ts --project=visual
      //
      // The `visual-review` skill owns the workflow.
      name: "visual",
      testMatch: /\.visual\.ts$/,
      use: {
        ...devices["Desktop Chrome"],
        ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH
          ? { launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } }
          : {}),
      },
    },
  ],
  webServer: {
    // ── `next dev`, not `next start`, and the reason is CP-0 ────────────────
    //
    // `next start` sets NODE_ENV=production, and `authPosture` grants its dev
    // bypass only when NODE_ENV is NOT production. So under `next start` with
    // no auth environment, the proxy answers every page with 503 (correctly —
    // that is CP-0's fail-closed posture), this readiness probe never goes
    // green, and EVERY spec in e2e/ times out before a single test runs.
    //
    // That was measured on 2026-08-14, and it had been true since `8f6eb79`
    // ("auth fails closed"). Before that commit auth failed OPEN when
    // unconfigured, so a production build with no auth env served pages and
    // the suite booted. Nothing noticed for the same reason the breakage
    // survived: nothing runs e2e/ in CI.
    //
    // Dev mode is not a bypass invented for tests. It is the affordance
    // `authPosture` already defines, deliberately keyed on NODE_ENV rather
    // than on an opt-in flag "that defaults to open", precisely so that the
    // real deployment path (`next build && next start`) cannot reach it.
    //
    // ⚠️ THE TRADE, STATED: these specs now exercise the DEV bundle. Faults
    // that appear only in a production build — minification, RSC boundary
    // differences, dead-code elimination — are not covered by this suite. The
    // `npm run build` in `test:e2e` still fails the run if the production
    // build breaks; it is simply no longer the thing the browser drives.
    // Restoring production coverage needs a real test-auth posture, which is
    // an owner decision (WS-32 spec §7), not a config tweak.
    command: "npx next dev -p 3101",
    // A page that renders for a signed-in member. Under the dev bypass that is
    // any page; the probe stays on an app route rather than a health endpoint
    // so it fails when the SHELL is broken, not merely when the process is up.
    url: "http://127.0.0.1:3101/chat",
    reuseExistingServer: false,
    // Under CI the server's own log goes to the job log. Playwright drops it
    // by default. A stalled server then leaves no trace of its last work
    // (the stall of 2026-10-18 and 2026-10-19 left none).
    stdout: process.env.CI ? "pipe" : "ignore",
    stderr: "pipe",
    // Dev compiles the route on first request, which is slower than serving a
    // prebuilt one — this is a cold Next.js compile, not a hang.
    timeout: 180_000,
    // No gateway runs under this suite, so every server-side gateway call is
    // refused. `gatewayFetch` would retry each one for 25 s (H-194), and a
    // spec that reloads a page then times out. The specs stub what they need
    // and expect a refusal to fail at once, so the retry is off here.
    // Fence: `src/lib/gatewayFetch.test.ts`.
    //
    // E2E_NO_TURBOPACK_CACHE: the dev server writes no Turbopack disk cache
    // here (`next.config.ts`). Each run starts from nothing, so the cache
    // gives no speed. It cost 5.7 GB of disk and a background compaction
    // that ran beside the tests (measured 2026-10-20, 67 tests). It also ran
    // out of disk and failed with a Turbopack FATAL error on a full disk.
    //
    // NEXT_PUBLIC_TEAM_CHATS_SHARE: `team-chats.spec.ts` tests the share sheet
    // of Android, which is dark in a build (TC-L7).
    //
    // SELF_SERVE_SIGNUP_ENABLED: `a11y.spec.ts` opens `/signup`, which sends a
    // person away when the flag is off (QA-1).
    env: { GATEWAY_RETRY_DEADLINE_MS: "0", E2E_NO_TURBOPACK_CACHE: "1", NEXT_PUBLIC_TEAM_CHATS_SHARE: "1", SELF_SERVE_SIGNUP_ENABLED: "true" },
  },
});
