import { expect, test, type Page } from "./fixtures";

const PHONE = { width: 375, height: 812 };
const h1 = (page: Page, name: string | RegExp) =>
  page.getByRole("heading", { level: 1, name }).first();
const noHorizontalScroll = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
const photos = (...names: string[]) =>
  names.map((name) => ({ name, mimeType: "image/jpeg", buffer: Buffer.from("x") }));

test.use({ viewport: PHONE });

// The photo page's hidden states live in the Prototype states pill (a sheet on a phone).
const pill = (page: Page) => page.getByRole("button", { name: "Prototype states" });
async function failNextFile(page: Page) {
  await pill(page).click();
  await page.getByRole("switch", { name: "Fail the next file" }).click();
  await page.keyboard.press("Escape");
}
const box = async (loc: ReturnType<Page["locator"]>) => (await loc.boundingBox())!;

test.describe("FR-N1 ac16 photo request page at 375 px", () => {
  test("ac16_shot_list_multi_select_progress_and_the_done_screen", async ({ page }) => {
    await page.goto("/prototype/p/nori-kitchen-photos");
    await expect(h1(page, "Send photos to Nori Kitchen")).toBeVisible();
    await expect(page.getByText("3 dishes you're proud of")).toBeVisible();
    expect(await noHorizontalScroll(page)).toBe(true);
    await expect(page.getByRole("heading", { level: 2, name: "What to send" })).toBeVisible();

    // One primary action in a fixed bottom bar, and the pill floats above it, not over it.
    const choose = page.getByRole("button", { name: "Choose photos" });
    const bar = await box(choose);
    expect(bar.width).toBeGreaterThan(300); // full width of the phone
    expect(bar.y + bar.height).toBeGreaterThan(PHONE.height - 40);
    const floating = await box(pill(page));
    expect(floating.y + floating.height).toBeLessThanOrEqual(bar.y);

    const input = page.locator('input[type="file"]');
    await expect(input).toHaveAttribute("multiple", "");
    await input.setInputFiles(photos("a.jpg", "b.jpg", "c.jpg"));
    await expect(page.getByText("a.jpg")).toBeVisible();
    await expect(page.getByRole("progressbar").first()).toBeVisible();
    await expect(page.getByText("Sent", { exact: true })).toHaveCount(3, { timeout: 15000 });
    expect(await noHorizontalScroll(page)).toBe(true);
    await expect(page.getByRole("button", { name: "Add more photos" })).toBeVisible();

    // Thumbnails sit two to a row at 375 px.
    const thumbs = page.locator('img[src^="blob:"]');
    await expect(thumbs).toHaveCount(3);
    const [t1, t2, t3] = [
      await box(thumbs.nth(0)),
      await box(thumbs.nth(1)),
      await box(thumbs.nth(2)),
    ];
    expect(Math.abs(t1.y - t2.y)).toBeLessThan(2);
    expect(t2.x).toBeGreaterThan(t1.x);
    expect(t3.y).toBeGreaterThan(t1.y);

    await page.getByRole("button", { name: "Done" }).click();
    await expect(h1(page, "Thanks, Nori Kitchen has your photos")).toBeVisible();
    await expect(page.getByText("3 photos sent. You can close this page.")).toBeVisible();
  });

  test("ac16_upload_error_and_the_30_file_cap", async ({ page }) => {
    await page.goto("/prototype/p/nori-kitchen-photos");
    await failNextFile(page);
    await page.locator('input[type="file"]').setInputFiles(photos("bad.jpg"));
    await expect(page.getByText("Couldn't send this photo.")).toBeVisible({ timeout: 10000 });
    await page.getByRole("button", { name: "Retry bad.jpg" }).click();
    await expect(page.getByText("Sent", { exact: true })).toBeVisible({ timeout: 10000 });

    await pill(page).click();
    await page.getByRole("button", { name: "Add 29 sample photos" }).click();
    await page.locator('input[type="file"]').setInputFiles(photos("x1.jpg", "x2.jpg"));
    await expect(page.getByText("You can send up to 30 photos")).toBeVisible();
    await expect(page.getByText("30 of 30 photos")).toBeVisible();
    await expect(page.getByRole("button", { name: "Add more photos" })).toBeDisabled();
    expect(await noHorizontalScroll(page)).toBe(true);
  });

  test("ac16_expired_unknown_and_pin_states", async ({ page }) => {
    await page.goto("/prototype/p/nori-kitchen-sept");
    await expect(h1(page, "This link has expired")).toBeVisible();
    await expect(page.getByRole("link", { name: "Email Maya Sato" })).toHaveAttribute(
      "href",
      /^mailto:maya@example\.com/,
    );

    await page.goto("/prototype/p/nori-kitchen-pin");
    await expect(h1(page, "Enter your PIN")).toBeVisible();
    await page.getByLabel("PIN").fill("1111");
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByText(/That PIN isn.t right/)).toBeVisible();
    await page.getByLabel("PIN").fill("4821");
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByText("3 dishes you're proud of")).toBeVisible();
  });
});

test.describe("FR-N1 ac17 J6 request photos leads to the photo page", () => {
  test("ac17_the_wizard_photos_step_send_link_then_open_link_reaches_the_page", async ({
    page,
    context,
  }) => {
    await page.goto("/prototype/onboarding");
    await pill(page).click();
    await page.getByRole("button", { name: "Works", exact: true }).click();
    await page.getByRole("button", { name: "Read my website" }).click();
    await page.getByRole("button", { name: "Review profile" }).click({ timeout: 20000 });
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Skip for now" }).click(); // accounts
    await page.getByRole("button", { name: "Skip for now" }).click(); // voice
    await expect(h1(page, "Ask for real photos")).toBeVisible();
    await page.getByRole("button", { name: "Send link" }).click();
    const [popup] = await Promise.all([
      context.waitForEvent("page"),
      page.getByRole("link", { name: "Open link" }).click(),
    ]);
    await expect(popup).toHaveURL(/\/prototype\/p\/nori-kitchen-photos$/);
    await expect(h1(popup, "Send photos to Nori Kitchen")).toBeVisible();
  });

  test("ac17_asset_library_request_photos_then_open_link_reaches_the_page", async ({
    page,
    context,
  }) => {
    await page.goto("/prototype/brands/nori-kitchen/assets");
    await page.getByRole("button", { name: "Request photos" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Send link" }).click();
    const [popup] = await Promise.all([
      context.waitForEvent("page"),
      page.getByRole("dialog").getByRole("link", { name: "Open link" }).click(),
    ]);
    await expect(popup).toHaveURL(/\/prototype\/p\/nori-kitchen-photos$/);
  });

  test("ac16_the_pin_and_expired_requests_are_reachable_from_the_library_status_rows", async ({
    page,
  }) => {
    await page.goto("/prototype/brands/nori-kitchen/assets");
    await expect(page.getByText(/PIN 4821/)).toBeVisible();
    for (const [token, heading] of [
      ["nori-kitchen-pin", "Enter your PIN"],
      ["nori-kitchen-sept", "This link has expired"],
    ] as const) {
      const link = page.locator(`a[href="/prototype/p/${token}"]`).first();
      await link.evaluate((a) => a.removeAttribute("target"));
      await link.click();
      await expect(h1(page, heading)).toBeVisible();
      await page.goBack();
    }
  });
});
