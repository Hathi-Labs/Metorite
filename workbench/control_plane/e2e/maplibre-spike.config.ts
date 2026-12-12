/**
 * Dedicated config for the STU-MAPS spike (task 6235). No dev server: the spec
 * builds its own pages with `page.setContent`. Run:
 *   npx playwright test -c e2e/maplibre-spike.config.ts
 */
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  testMatch: /maplibre-frame-spike\.spec\.ts$/,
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
        },
      },
    },
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
    { name: "webkit", use: { ...devices["Desktop Safari"] } },
  ],
});
