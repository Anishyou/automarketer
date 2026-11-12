import os from "node:os";
import path from "node:path";

import { defineConfig } from "@playwright/test";

const port = Number(process.env.PORT ?? 5111);
// The e2e worker appends each digest here; test workers inherit the runner's value.
process.env.E2E_OUTBOX ??= path.join(os.tmpdir(), `automarketer-e2e-outbox-${process.pid}.jsonl`);
const env = { PROVIDERS: "fake", PUBLIC_WEB_URL: `http://localhost:${port}` };

export default defineConfig({
  testDir: "e2e",
  use: { baseURL: `http://localhost:${port}` },
  webServer: [
    {
      command: `pnpm start --port ${port}`,
      port,
      reuseExistingServer: !process.env.CI,
    },
    // The auth smoke test signs up against the real API (Postgres up and migrated). The web
    // build calls http://localhost:5110 unless NEXT_PUBLIC_API_URL says otherwise.
    {
      command: "uv run uvicorn app.main:app --port 5110",
      cwd: "../api",
      url: "http://localhost:5110/health",
      env: { ...env, CORS_ORIGINS: JSON.stringify([`http://localhost:${port}`]) },
      reuseExistingServer: !process.env.CI,
    },
    // The real worker with its HTTP handlers on the example.com fixture site and a 1 s tick
    // (tests/e2e/worker.py), so jobs, digests and publishing finish during the journey.
    {
      command: `uv run python -m tests.e2e.worker --outbox "${process.env.E2E_OUTBOX}"`,
      cwd: "../api",
      env,
      wait: { stdout: /e2e worker ready/ },
      stdout: "pipe",
    },
  ],
});
