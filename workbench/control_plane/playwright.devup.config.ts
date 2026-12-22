import { defineConfig, devices } from "@playwright/test";

/**
 * The browser tests that need the WHOLE local stack (scripts/dev_up.sh): the real gateway, the real database and,
 * with `--files`, the local object store. They stub nothing. STU-FILE slice 10 (task 5778) is the first.
 *
 * `playwright.config.ts` starts its own `next dev` with no gateway, so these tests cannot run there. This config
 * starts no server. It reads the app of a running stack from E2E_APP_URL, and each test skips when it is not set.
 *
 *   bash scripts/dev_up.sh --profile studio --files
 *   cd workbench/control_plane
 *   E2E_APP_URL=http://localhost:<web port> npx playwright test -c playwright.devup.config.ts
 *
 * `bash scripts/dev_up.sh --env` prints the web port (DEV_UP_APP_URL). Use `localhost`, never `127.0.0.1`: the dev
 * server refuses its `/_next` bundle to the IP, and the page never hydrates (the note in `playwright.config.ts`).
 *
 * Advisory (R7): CI runs no stack, so no CI job runs this config.
 */
const app = (process.env.E2E_APP_URL ?? "").replace("://127.0.0.1", "://localhost").replace(/\/+$/, "");

export default defineConfig({
  testDir: "./e2e",
  testMatch: /studio-file-upload\.spec\.ts$/,
  timeout: 300_000,
  retries: 0,
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: app || undefined,
    // The first open of a page compiles it in `next dev`, and that can take minutes on a cold stack.
    navigationTimeout: 240_000,
    headless: true,
    viewport: { width: 1280, height: 900 },
    acceptDownloads: true,
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "devup",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1280, height: 900 },
        ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH
          ? { launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } }
          : {}),
      },
    },
  ],
});
