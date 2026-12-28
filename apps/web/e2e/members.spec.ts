import { execFileSync } from "node:child_process";
import path from "node:path";
import { expect, test } from "./fixtures";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:5110";
const run = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
const PASSWORD = "correct-horse-battery";

// The emailed link is stored only as a hash, so the test asks for a new one (tests/e2e/ctl.py).
const inviteToken = (email: string) =>
  execFileSync("uv", ["run", "python", "-m", "tests.e2e.ctl", "invite-link", email], {
    cwd: path.resolve(__dirname, "../../api"),
    env: { ...process.env, PROVIDERS: "fake" },
    encoding: "utf8",
  }).trim();

test("fr_a5_an_invited_person_joins_and_loses_access_when_removed", async ({ page, browser }) => {
  const guest = `guest-${run}@example.com`;
  await page.goto("/auth");
  await page.getByRole("tab", { name: "Sign up" }).click();
  await page.getByLabel("Email").fill(`owner-${run}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/onboarding$/);

  await page.goto("/settings/members");
  await page.getByRole("button", { name: "Invite member" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Email").fill(guest);
  await dialog.getByRole("button", { name: "Send invite" }).click();
  // In main: the toast names them too.
  const row = page.getByRole("main").getByRole("listitem").filter({ hasText: guest });
  await expect(row).toContainText("Invite sent, not accepted yet");

  const context = await browser.newContext();
  const theirs = await context.newPage();
  await theirs.goto(`/invite/${inviteToken(guest)}`);
  await expect(theirs.getByRole("heading", { name: "Join My workspace" })).toBeVisible();
  await theirs.getByLabel("Choose a password").fill(PASSWORD);
  await theirs.getByRole("button", { name: "Accept and join" }).click();
  await expect(theirs).toHaveURL(/\/brands$/);
  const me = await (await theirs.request.get(`${API}/v1/me`)).json();
  expect(me.memberships).toHaveLength(1);
  expect(me.memberships[0].role).toBe("editor");
  const workspace = `${API}/v1/workspaces/${me.memberships[0].workspace_id}`;

  await page.reload();
  await page.getByRole("button", { name: `Remove ${guest}` }).click();
  await page.getByRole("button", { name: "Remove member" }).click();
  await expect(row).toHaveCount(0);
  expect((await theirs.request.get(workspace)).status()).toBe(404);
  await theirs.goto("/settings/members");
  await expect(theirs.getByText(/You're not in a workspace/)).toBeVisible();
  await context.close();

  const audit = await (await page.request.get(`${workspace}/audit`)).json();
  expect(audit.items.map((e: { action: string }) => e.action)).toEqual([
    "member.removed",
    "login",
    "member.joined",
    "member.invited",
  ]);
});
