import { expect, test, type Page } from "./fixtures";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:5110";
const pages = [
  "/auth",
  "/onboarding",
  "/p/unknown",
  "/a/unknown",
  "/prototype",
  "/no/such/page",
  "/_next/static/no-such-file.js",
];

// Adds an element to the page and says whether it loaded; the policy decides before any request.
const loads = (page: Page, tag: "img" | "video", src: string) =>
  page.evaluate(
    ([name, url]) =>
      new Promise<string>((resolve) => {
        const el = document.createElement(name) as HTMLImageElement | HTMLVideoElement;
        el.onload = () => resolve("loaded");
        el.addEventListener("loadedmetadata", () => resolve("loaded"));
        el.onerror = () => resolve("failed");
        document.addEventListener("securitypolicyviolation", () => resolve("blocked"));
        el.src = url;
        document.body.append(el);
      }),
    [tag, src],
  );

test.describe("NFR-S4 security headers on the web app", () => {
  for (const path of pages) {
    test(`nfr_s4_headers_and_script_nonces ${path}`, async ({ request }) => {
      const response = await request.get(path);
      const headers = response.headers();
      expect(headers["strict-transport-security"]).toBe("max-age=63072000");
      expect(headers["x-content-type-options"]).toBe("nosniff");
      expect(headers["x-frame-options"]).toBe("DENY");
      const nonce = /script-src [^;]*'nonce-([^']+)'/.exec(headers["content-security-policy"])![1];
      const scripts = (await response.text()).match(/<script\b[^>]*>/g)!;
      expect(scripts.length).toBeGreaterThan(1);
      for (const tag of scripts) expect(tag).toContain(`nonce="${nonce}"`);

      const again = (await request.get(path)).headers()["content-security-policy"];
      expect(again, "a nonce is used once").not.toContain(nonce);
    });
  }

  test("nfr_s4_signed_photos_and_videos_from_the_api_load", async ({ page }) => {
    // A real signed upload is covered by the V0 journey; here the storage route is stubbed.
    await page.route(`${API}/v1/storage/**`, (route) =>
      route.fulfill({
        path: "public/mock/assets/front-door.jpg",
        contentType: "image/jpeg",
      }),
    );
    await page.goto("/auth");
    expect(await loads(page, "img", `${API}/v1/storage/photo.jpg?expires=1&sig=x`)).toBe("loaded");
    // Not a playable file, so "failed" means the policy let the request through.
    expect(await loads(page, "video", `${API}/v1/storage/clip.mp4?expires=1&sig=x`)).toBe("failed");
  });

  test("nfr_s4_injected_scripts_and_other_origins_are_blocked", async ({ page, cspBlocks }) => {
    await page.goto("/auth");
    const ran = await page.evaluate(() => {
      const holder = document.createElement("div");
      holder.innerHTML = `<button onclick="window.injected = true">x</button>`;
      document.body.append(holder);
      holder.querySelector("button")!.click();
      return "injected" in window;
    });
    expect(ran).toBe(false);
    expect(await loads(page, "img", "https://other.example/pixel.png")).toBe("blocked");
    expect(cspBlocks.length).toBeGreaterThan(0);
    cspBlocks.length = 0;
  });
});
