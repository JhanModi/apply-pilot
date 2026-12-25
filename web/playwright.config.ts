import { defineConfig } from "@playwright/test";

const url = "http://localhost:8099";

export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: "list",
  // Your own Chrome, so there is no browser to download. GitHub's machines have it too.
  use: { baseURL: url, channel: "chrome", trace: "retain-on-failure" },
  webServer: { command: "node e2e/serve.mjs", url: `${url}/health`, timeout: 60_000 },
});
