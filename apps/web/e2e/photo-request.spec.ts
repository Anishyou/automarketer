import { expect, test } from "./fixtures";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:5110";
const photos = [
  "front-door.jpg",
  "gyoza-close-up.jpg",
  "lunch-set.jpg",
  "omakase-counter.jpg",
  "room-at-night.jpg",
];

test.describe("FR-N1 photo upload at 375 px against the real API", () => {
  test.use({ viewport: { width: 375, height: 800 } });

  test("ac17_owner_sends_five_photos_and_the_library_lists_them", async ({ page }) => {
    const email = `photo-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
    const signup = await page.request.post(`${API}/v1/auth/signup`, {
      data: { email, password: "correct-horse-battery" },
    });
    expect(signup.ok()).toBeTruthy();
    const me = await (await page.request.get(`${API}/v1/me`)).json();
    const ws = me.memberships[0].workspace_id;
    const brand = await page.request.post(`${API}/v1/workspaces/${ws}/brands`, {
      data: { url: "https://example.com/" },
    });
    const brandId = (await brand.json()).brand_id;
    const made = await page.request.post(`${API}/v1/brands/${brandId}/photo-requests`, {
      data: { email: "owner@example.com", brand_name: "Nori Kitchen", vertical: "restaurant" },
    });
    expect(made.status()).toBe(201);
    const { url } = await made.json();

    await page.goto(new URL(url).pathname);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Send photos to Nori Kitchen");
    await page
      .locator('input[type="file"]')
      .setInputFiles(photos.map((f) => `public/mock/assets/${f}`));
    await expect(page.getByText("Sent", { exact: true })).toHaveCount(5, { timeout: 30000 });
    await page.getByRole("button", { name: "Done" }).click();
    await expect(page.getByRole("heading", { name: /has your photos/ })).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);

    const assets = await (await page.request.get(`${API}/v1/brands/${brandId}/assets`)).json();
    const list = Array.isArray(assets) ? assets : assets.items;
    const owner = list.filter((a: { source: string }) => a.source === "owner");
    expect(owner).toHaveLength(5);

    // NFR-S4: the signed storage URLs load under the web app's Content-Security-Policy.
    await page.goto(`/brands/${brandId}/assets`);
    const photo = page.locator(`img[src^="${API}/v1/storage/"]`).first();
    await expect(photo).toBeVisible();
    await expect
      .poll(() => photo.evaluate((img) => (img as HTMLImageElement).naturalWidth))
      .toBeGreaterThan(0);
  });
});
