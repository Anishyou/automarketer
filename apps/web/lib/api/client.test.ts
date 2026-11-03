/* eslint-disable @typescript-eslint/ban-ts-comment */
// @vitest-environment node
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, test, vi } from "vitest";

const dir = (f: string) => join(process.cwd(), "lib", "api", f);

describe("FR-M4 generated client", () => {
  afterEach(() => vi.unstubAllGlobals());

  test("ac3_committed_schema_matches_generator_output", () => {
    const tmp = mkdtempSync(join(tmpdir(), "schema-"));
    try {
      const out = join(tmp, "schema.d.ts");
      const bin = join(process.cwd(), "node_modules", "openapi-typescript", "bin", "cli.js");
      execFileSync(process.execPath, [bin, dir("openapi.json"), "-o", out], { stdio: "pipe" });
      const norm = (s: string) => s.replace(/\r\n/g, "\n");
      expect(norm(readFileSync(dir("schema.d.ts"), "utf8"))).toBe(norm(readFileSync(out, "utf8")));
    } finally {
      rmSync(tmp, { recursive: true, force: true });
    }
  });

  test("ac1_openapi_json_lists_the_auth_paths", () => {
    const spec = JSON.parse(readFileSync(dir("openapi.json"), "utf8"));
    for (const p of ["/v1/auth/login", "/v1/auth/signup", "/v1/auth/logout", "/v1/me"]) {
      expect(Object.keys(spec.paths)).toContain(p);
    }
  });

  test("ac4_client_sends_credentials_include_to_the_default_api_url", async () => {
    delete process.env.NEXT_PUBLIC_API_URL;
    const seen: { url: string; credentials: string }[] = [];
    vi.stubGlobal("fetch", async (input: Request | string, init?: RequestInit) => {
      const req = input instanceof Request ? input : new Request(input, init);
      seen.push({ url: req.url, credentials: init?.credentials ?? req.credentials });
      return new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
    });
    // @ts-ignore module is built by this job
    const mod = await import("./client");
    const client = (mod.client ?? mod.api ?? mod.default) as {
      GET: (p: string) => Promise<unknown>;
    };
    await client.GET("/v1/me");
    expect(seen).toHaveLength(1);
    expect(seen[0].url).toBe("http://localhost:5110/v1/me");
    expect(seen[0].credentials).toBe("include");
  });
});
