import { describe, expect, test } from "vitest";
import { contentSecurityPolicy } from "./csp";

const directives = (options: Partial<Parameters<typeof contentSecurityPolicy>[0]> = {}) =>
  Object.fromEntries(
    contentSecurityPolicy({ nonce: "n0nce", apiUrl: "https://api.example.com", ...options })
      .split("; ")
      .map((d) => [d.slice(0, d.indexOf(" ")), d.slice(d.indexOf(" ") + 1).split(" ")]),
  );

describe("NFR-S4 content security policy", () => {
  test("nfr_s4_scripts_need_the_nonce", () => {
    const script = directives()["script-src"];
    expect(script).toContain("'nonce-n0nce'");
    expect(script).not.toContain("'unsafe-inline'");
    expect(script).not.toContain("'unsafe-eval'");
    expect(directives({ dev: true })["script-src"]).toContain("'unsafe-eval'");
  });

  test("nfr_s4_api_calls_and_local_signed_media_are_allowed", () => {
    const d = directives({ apiUrl: "https://api.example.com/base" });
    for (const name of ["connect-src", "img-src", "media-src"]) {
      expect(d[name]).toContain("https://api.example.com");
      expect(d[name]).not.toContain("https:");
      expect(d[name]).not.toContain("*");
    }
    expect(d["img-src"]).toContain("blob:");
  });

  test("nfr_s4_s3_media_origin_is_for_images_and_videos_only", () => {
    const d = directives({ mediaOrigin: "https://media.example.com" });
    expect(d["img-src"]).toContain("https://media.example.com");
    expect(d["media-src"]).toContain("https://media.example.com");
    expect(d["connect-src"]).not.toContain("https://media.example.com");
    expect(d["script-src"]).not.toContain("https://media.example.com");
  });

  test("nfr_s4_framing_plugins_and_base_are_denied", () => {
    const d = directives();
    for (const name of ["frame-ancestors", "object-src", "base-uri"]) {
      expect(d[name]).toEqual(["'none'"]);
    }
    expect(d["form-action"]).toEqual(["'self'"]);
  });

  test.each([
    "https://media.example.com/",
    "https://media.example.com/bucket",
    "media.example.com",
    "https://*.example.com",
    "https://media.example.com; script-src *",
  ])("nfr_s4_a_bad_media_origin_is_refused %s", (mediaOrigin) => {
    expect(() => directives({ mediaOrigin })).toThrow("MEDIA_ORIGIN");
  });
});
