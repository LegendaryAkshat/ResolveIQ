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
    command: python + " -m uvicorn server.main:app --port 8107",
    env: {
      RESOLVEIQ_DB: "web/test-results/workspace.sqlite3",
      RESOLVEIQ_CATALOG: "tests/fixtures/catalog",
      RESOLVEIQ_DRAFT_MODEL: "",
      RESOLVEIQ_MANAGER_CODE: "playwright-only",
    },
    url: "http://127.0.0.1:8107/api/workspace",
    timeout: 60_000,
  },
});
