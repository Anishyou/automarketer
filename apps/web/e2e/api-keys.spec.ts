import { expect, test } from "./fixtures";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:5110";
const email = `keys-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;

test("fr_a4_a_key_made_in_settings_works_until_it_is_revoked", async ({ page, playwright }) => {
  await page.goto("/auth");
  await page.getByRole("tab", { name: "Sign up" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/onboarding$/);
  const me = await (await page.request.get(`${API}/v1/me`)).json();

  await page.goto("/settings");
  await page.getByRole("link", { name: /API keys/ }).click();
  await page.getByRole("button", { name: "Create key" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("Booking system");
  await dialog.getByRole("button", { name: "Create key" }).click();
  const secret = await dialog.getByRole("textbox", { name: "API key" }).inputValue();
  await dialog.getByRole("button", { name: "Done" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "Booking system" })).toBeVisible();

  // A client of its own, so no session cookie helps.
  const script = await playwright.request.newContext({
    extraHTTPHeaders: { Authorization: `Bearer ${secret}` },
  });
  const url = `${API}/v1/workspaces/${me.memberships[0].workspace_id}`;
  expect((await script.get(url)).status()).toBe(200);

  await page.getByRole("button", { name: "Revoke Booking system" }).click();
  await page.getByRole("button", { name: "Revoke key" }).click();
  await expect(page.getByText("No API keys yet.")).toBeVisible();
  expect((await script.get(url)).status()).toBe(401);
  await script.dispose();
});
