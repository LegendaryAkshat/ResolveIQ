import { defineConfig } from "@playwright/test";

const python =
  process.platform === "win32"
    ? ".venv\\Scripts\\python.exe"
    : ".venv/bin/python";

export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:8107",
    channel: process.env.BROWSER_CHANNEL,
    viewport: { width: 1366, height: 880 },
  },
  webServer: {
    cwd: "..",
    command: python + " -m tests.browser_server",
    env: {
      RESOLVEIQ_CATALOG: "tests/fixtures/catalog",
      RESOLVEIQ_DRAFT_MODEL: "",
    },
    url: "http://127.0.0.1:8107/api/health",
    timeout: 60_000,
  },
});
