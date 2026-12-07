import { defineConfig, devices } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: /studio-kit-patterns\.spec\.ts$/,
  timeout: 120000,
  reporter: "list",
  use: { ...devices["Desktop Chrome"], ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH ? { launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } } : {}) },
});
