import { defineConfig } from "@playwright/test";

const port = Number(process.env.PORT ?? 5111);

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
      env: { CORS_ORIGINS: JSON.stringify([`http://localhost:${port}`]) },
      reuseExistingServer: !process.env.CI,
    },
  ],
});
