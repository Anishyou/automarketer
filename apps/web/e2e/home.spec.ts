import { expect, test } from "@playwright/test";

test.describe("FR-M1 root", () => {
  test("ac14_without_a_session_root_ends_at_auth", async ({ page }) => {
    await page.goto("/");
    await expect(page).toHaveURL(/\/auth$/);
    await expect(
      page.getByRole("heading", { level: 1, name: "Your website, turned into a month of posts" }),
    ).toBeVisible();
  });
});
