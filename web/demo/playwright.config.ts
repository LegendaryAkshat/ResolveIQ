import { defineConfig } from "@playwright/test";

const live = process.env.DEMO_SITE_URL;
const local = "http://127.0.0.1:8118/ResolveIQ/";
const python = process.platform === "win32" ? "python" : "python3";

export default defineConfig({
  use: { baseURL: live || local, channel: process.env.BROWSER_CHANNEL },
  webServer: live
    ? undefined
    : {
        command:
          python + " -m http.server 8118 --bind 127.0.0.1 --directory out",
        url: local,
        stderr: "ignore",
      },
});
