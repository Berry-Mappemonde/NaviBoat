import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  outputDir: "test-results",
  use: {
    baseURL: process.env.P2_BASE_URL || "http://127.0.0.1:5173",
    browserName: "chromium",
    launchOptions: { executablePath: process.env.P2_CHROMIUM_PATH },
    trace: "retain-on-failure",
  },
});
