import { existsSync, rmSync } from "node:fs"
import path from "node:path"
import { defineConfig } from "@playwright/test"

// Each run gets its own throwaway database, seeded by the application itself.
const dataDir = path.resolve(import.meta.dirname, "../.tools/e2e-data")
// Workers load this file too, and must not delete the database of the running server.
if (process.env.TEST_WORKER_INDEX === undefined && existsSync(dataDir)) rmSync(dataDir, { recursive: true, force: true })

const python = path.resolve(import.meta.dirname, "../backend/.venv/bin/python")
const backend = path.resolve(import.meta.dirname, "../backend")

export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  workers: 1,
  fullyParallel: false,
  retries: 0,
  reporter: [["list"]],
  outputDir: "test-results",
  use: {
    baseURL: "http://127.0.0.1:8100",
    viewport: { width: 1440, height: 900 },
    trace: "retain-on-failure",
    // Headless tests need no GPU, and its helper process is unreliable in some sandboxes.
    launchOptions: { args: ["--disable-gpu", "--in-process-gpu"] },
  },
  webServer: {
    command: `"${python}" -W ignore -m uvicorn app.main:app --app-dir "${backend}" --port 8100 --log-level warning`,
    url: "http://127.0.0.1:8100/api/health/ready",
    reuseExistingServer: false,
    timeout: 90_000,
    env: {
      DATA_DIR: dataDir,
      DATABASE_URL: "",
      GEMINI_API_KEY: "",
      APP_ACCESS_PASSWORD: "",
      AUTO_SEED: "true",
      UPLOADS_PER_MINUTE: "1000",
      UPLOADS_PER_DAY: "10000",
    },
  },
})
