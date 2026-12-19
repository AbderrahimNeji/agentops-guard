import { defineConfig, devices } from "@playwright/test";

// End-to-end: the real API (offline LLM mode, throwaway database) + the production build of the console.
const API_PORT = 8010;
const WEB_PORT = 3010;
const DB = `sqlite:///${process.env.E2E_DB ?? "/tmp/agentops-e2e.db"}`;

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  workers: 1,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
  webServer: [
    {
      command: `rm -f ${DB.replace("sqlite:///", "")} && cd .. && PYTHONPATH=src ${process.env.PYTHON ?? ".venv/bin/python"} -m uvicorn agentops_guard.api.main:app --port ${API_PORT}`,
      url: `http://localhost:${API_PORT}/health`,
      env: {
        GEMINI_API_KEY: "",
        CONSOLE_DB_URL: DB,
        CORS_ORIGINS: `http://localhost:${WEB_PORT}`,
        AUTH_SECRET: "e2e-secret-not-for-production",
        AUTH_USERS: "e2e-operator:e2e-operator-pass:operator,e2e-viewer:e2e-viewer-pass:viewer,e2e-admin:e2e-admin-pass:admin",
      },
      timeout: 120_000,
      reuseExistingServer: false,
    },
    {
      command: `npx next build && cp -r .next/static .next/standalone/.next/ && cp -r public .next/standalone/ && node .next/standalone/server.js`,
      url: `http://localhost:${WEB_PORT}`,
      env: { NEXT_PUBLIC_API_URL: `http://localhost:${API_PORT}`, PORT: String(WEB_PORT), HOSTNAME: "localhost" },
      timeout: 240_000,
      reuseExistingServer: false,
    },
  ],
});
