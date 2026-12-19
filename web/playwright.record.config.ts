import { defineConfig } from "@playwright/test";
import base from "./playwright.config";

// Records the README demo: `npx playwright test -c playwright.record.config.ts`, then scripts/make-gif.sh.
const servers = (Array.isArray(base.webServer) ? base.webServer : [base.webServer!]).map((s, i) =>
  i === 0 ? { ...s, env: { ...s.env, AUTH_USERS: "operator:operator-demo:operator" } } : s,
);

export default defineConfig({
  ...base,
  testDir: "./demo",
  timeout: 240_000,
  reporter: "list",
  webServer: servers,
  use: { ...base.use, video: { mode: "on", size: { width: 1440, height: 900 } } },
  outputDir: "./demo/out",
});
