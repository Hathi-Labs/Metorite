/**
 * The map tests in three browsers (STU-MAPS 11c, task 6242). The config of the spike of task 6235
 * (`maplibre-spike.config.ts` on the branch `stu-maps-spike`), with a new name.
 *
 *   npx playwright test -c e2e/maps-browsers.config.ts
 *
 * No dev server: each spec builds its own page. It takes the files `e2e/maps/*.browsers.ts`, a name
 * that the `ci` project of `playwright.config.ts` does not collect, because pr-check runs Chromium
 * only and has no SwiftShader. So this run is advisory (MAPS-1a done-when 4). MAPS-1a adds the
 * test of a map in a screen frame here.
 */
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./maps",
  testMatch: /\.browsers\.ts$/,
  timeout: 90_000,
  workers: 1,
  reporter: "list",
  use: { headless: true, viewport: { width: 900, height: 700 } },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        launchOptions: {
          args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
          ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } : {}),
        },
      },
    },
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
    { name: "webkit", use: { ...devices["Desktop Safari"] } },
  ],
});
