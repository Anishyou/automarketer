import { defineConfig } from "@playwright/test";

const port = Number(process.env.PORT ?? 5111);

export default defineConfig({
  testDir: "e2e",
  use: { baseURL: `http://localhost:${port}` },
  webServer: {
    command: `pnpm start --port ${port}`,
    port,
    reuseExistingServer: !process.env.CI,
  },
});
