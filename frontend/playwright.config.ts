import { defineConfig, devices } from "@playwright/test";

const baseURL = process.env.PLAYWRIGHT_BASE_URL || "http://localhost:3000";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  use: {
    baseURL,
    trace: "on-first-retry",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: process.env.PLAYWRIGHT_BASE_URL
    ? undefined
    : [
        {
          command:
            "..\\backend\\.venv\\Scripts\\python -m uvicorn verbatim.api.main:app --app-dir ..\\backend --port 8000",
          url: "http://localhost:8000/api/health",
          reuseExistingServer: !process.env.CI,
          env: {
            VERBATIM_MODE: "hosted",
            VERBATIM_DEMO_SEED_PATH: "../data/demo_seed.db",
            VERBATIM_SANDBOXES_DIR: "../data/sandboxes",
            VERBATIM_CHECKPOINT_DB_PATH: "../data/checkpoints.db",
            VERBATIM_EXTRAS_DIR: "../data/fournil/extra",
          },
        },
        {
          command: "npm run dev",
          url: "http://localhost:3000",
          reuseExistingServer: !process.env.CI,
          env: {
            NEXT_PUBLIC_API_URL: "http://localhost:8000",
          },
        },
      ],
});
