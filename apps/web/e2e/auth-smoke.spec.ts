import { expect, test } from "@playwright/test";

const email = `smoke-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
const password = "correct-horse-battery";

test.describe("FR-M1 auth smoke against the real API", () => {
  test.use({ viewport: { width: 1280, height: 800 } });

  test("ac16_sign_up_reload_sign_out_gate_sign_in_wrong_password", async ({ page }) => {
    await page.goto("/auth");
    await page.getByRole("tab", { name: "Sign up" }).click();
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password", { exact: true }).fill(password);
    await page.getByRole("button", { name: "Create account" }).click();

    // Onboarding is the shell-less wizard (docs/DESIGN.md); the shell checks run on /brands.
    await expect(page).toHaveURL(/\/onboarding$/);
    const wizard = page.getByRole("heading", { level: 1, name: "What's your website?" });
    await expect(wizard).toBeVisible();
    await page.reload();
    await expect(page).toHaveURL(/\/onboarding$/);
    await expect(wizard).toBeVisible();

    await page.goto("/brands");
    await expect(page).toHaveURL(/\/brands$/);
    const nav = page.locator('[data-slot="sidebar-nav"]');
    await expect(nav).toBeVisible();
    await page.getByRole("button", { name: "Account" }).click();
    await expect(page.getByRole("menu").getByText(email)).toBeVisible();
    await page.keyboard.press("Escape");

    await page.reload();
    await expect(nav).toBeVisible();

    await page.getByRole("button", { name: "Account" }).click();
    await page.getByRole("menuitem", { name: /Sign out/ }).click();
    await expect(page).toHaveURL(/\/auth$/);

    await page.goto("/brands");
    await expect(page).toHaveURL(/\/auth$/);

    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password", { exact: true }).fill(password);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page).toHaveURL(/\/brands$/);
    await expect(nav).toBeVisible();

    await page.getByRole("button", { name: "Account" }).click();
    await page.getByRole("menuitem", { name: /Sign out/ }).click();
    await expect(page).toHaveURL(/\/auth$/);
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password", { exact: true }).fill("wrong-password-123");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page.getByText("That email and password don't match")).toBeVisible();
  });
});
