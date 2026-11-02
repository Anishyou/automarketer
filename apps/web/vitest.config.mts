import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": fileURLToPath(new URL("./", import.meta.url)) } },
  test: {
    environment: "jsdom",
    pool: "threads", // forks pool workers time out on cold Windows starts
    testTimeout: 15_000, // page tests render whole screens; under a full parallel run on Windows they can exceed 5 s
    include: ["**/*.test.{ts,tsx}"],
    exclude: ["node_modules", "e2e"],
  },
});
