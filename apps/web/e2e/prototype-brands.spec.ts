import { expect, test, type Page } from "@playwright/test";

const DESKTOP = { width: 1280, height: 800 };
const NOT_DESIGNED = /This screen isn.t designed yet/;
const h1 = (page: Page, name: string | RegExp) =>
  page.getByRole("heading", { level: 1, name }).first();

test.describe("FR-A2 ac6 auth states by clicking", () => {
  test("ac6_wrong_password_then_five_in_a_row_shows_the_limit_and_says_what_to_do", async ({
    page,
  }) => {
    await page.goto("/prototype/auth");
    await page.getByLabel("Email", { exact: true }).fill("maya@example.com");
    await page.getByLabel("Password", { exact: true }).fill("wrong");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByText("That email and password don't match")).toBeVisible();
    await expect(page.getByText("Check them and try again.")).toBeVisible();
    for (let i = 0; i < 4; i++) {
      await page.getByLabel("Password", { exact: true }).fill("wrong");
      await page.getByRole("button", { name: "Sign in" }).click();
      await expect(page.getByLabel("Password", { exact: true })).toHaveValue("");
    }
    await expect(page.getByText("Too many attempts")).toBeVisible();
    await expect(page.getByText(/Try again in \d{1,2}:\d{2}/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Sign in" })).toBeDisabled();
  });

  test("ac6_sign_up_with_a_short_password_shows_an_inline_error", async ({ page }) => {
    await page.goto("/prototype/auth");
    await page.getByRole("tab", { name: "Sign up" }).click();
    await page.getByLabel("Email", { exact: true }).fill("new@example.com");
    await page.getByLabel("Password", { exact: true }).fill("short");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("Use at least 10 characters.")).toBeVisible();
  });
});

test.describe("FR-A5 ac6 J7 invite", () => {
  test("ac6_open_sample_invite_accept_and_join_lands_on_the_brand_list", async ({ page }) => {
    await page.goto("/prototype/auth");
    await page.getByRole("button", { name: "Prototype states" }).click();
    await page.getByRole("button", { name: "Open sample invite" }).click();
    await expect(page.getByRole("heading", { name: "Join Night Owl Group" })).toBeVisible();
    await page.getByLabel("Password", { exact: true }).fill("a-long-password");
    await page.getByRole("button", { name: "Accept and join" }).click();
    await expect(page).toHaveURL(/\/prototype\/brands$/);
    await expect(h1(page, "Brands")).toBeVisible();
  });
});

test.describe("FR-M1 ac12 J4 returning user and the brand list", () => {
  test("ac12_sign_in_lands_on_brands_and_a_card_leads_to_profile_strategy_and_assets", async ({
    page,
  }) => {
    await page.setViewportSize(DESKTOP);
    await page.goto("/prototype/auth");
    await page.getByLabel("Email", { exact: true }).fill("maya@example.com");
    await page.getByLabel("Password", { exact: true }).fill("a-long-password");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/prototype\/brands$/);
    await expect(page.getByText("Token expiring")).toBeVisible();
    await expect(page.getByText(/Next post Sat 24 Oct, 18:30/).first()).toBeVisible();

    await page.getByRole("link", { name: "Nori Kitchen", exact: true }).first().click();
    await expect(page).toHaveURL(/\/brands\/nori-kitchen\/profile$/);
    await expect(h1(page, "Brand profile")).toBeVisible();
    const brandNav = page.getByRole("navigation", { name: "Brand" });
    await brandNav.getByRole("link", { name: "Strategy" }).click();
    await expect(h1(page, "Strategy")).toBeVisible();
    await brandNav.getByRole("link", { name: "Assets" }).click();
    await expect(h1(page, "Assets")).toBeVisible();
    await brandNav.getByRole("link", { name: "Profile" }).click();
    await expect(h1(page, "Brand profile")).toBeVisible();

    await page.locator('[data-slot="sidebar-nav"]').getByRole("link", { name: "Assets" }).click();
    await expect(page).toHaveURL(/\/brands\/[^/]+\/assets$/);
    await page.locator('[data-slot="sidebar-nav"]').getByRole("link", { name: "Brands" }).click();
    await expect(page).toHaveURL(/\/prototype\/brands$/);
  });

  test("ac12_exits_land_on_the_settings_and_calendar_screens", async ({ page }) => {
    await page.goto("/prototype/brands");
    await page.getByRole("link", { name: "Reconnect LinkedIn" }).click();
    await expect(page).toHaveURL(/\/prototype\/settings\/social-accounts(\?brand=[^/]+)?$/);
    await expect(page.getByRole("heading", { level: 1, name: "Social accounts" })).toBeVisible();
    await page.goto("/prototype/brands");
    await page.getByRole("link", { name: /Next post Sat 24 Oct/ }).click();
    await expect(page).toHaveURL(/\/brands\/nori-kitchen\/calendar$/);
    await expect(page.getByRole("heading", { level: 1, name: "Calendar" })).toBeVisible();
    await expect(page.getByRole("heading", { name: NOT_DESIGNED })).toHaveCount(0);
  });

  test("ac12_j5_add_brand_and_the_empty_state_both_lead_to_onboarding", async ({ page }) => {
    await page.goto("/prototype/brands");
    await page.getByRole("link", { name: "Add brand" }).click();
    await expect(page).toHaveURL(/\/prototype\/onboarding$/);

    await page.goto("/prototype/brands");
    await page.getByRole("button", { name: "Prototype states" }).click();
    await page.getByRole("combobox", { name: /Show/ }).click();
    await page.getByRole("option", { name: "No brands" }).click();
    await expect(page.getByText("Add a brand to start planning posts.")).toBeVisible();
    await page.getByRole("link", { name: "Add your first brand" }).click();
    await expect(page).toHaveURL(/\/prototype\/onboarding$/);
  });

  test("ac12_forty_brands_are_a_grouped_list_with_no_horizontal_scroll_at_both_widths", async ({
    page,
  }) => {
    for (const size of [DESKTOP, { width: 375, height: 812 }]) {
      await page.setViewportSize(size);
      await page.goto("/prototype/brands");
      await page.getByRole("button", { name: "Prototype states" }).click();
      await page.getByRole("combobox", { name: /Show/ }).click();
      await page.getByRole("option", { name: "40 brands" }).click();
      await expect(page.getByRole("tab", { name: "List" })).toHaveAttribute(
        "aria-selected",
        "true",
      );
      await expect(page.getByRole("heading", { level: 2, name: "Sato Hospitality" })).toBeVisible();
      await expect(page.getByRole("heading", { level: 2, name: "Night Owl Group" })).toBeVisible();
      await expect(page.getByText("HC", { exact: true }).first()).toBeVisible();
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
      ).toBe(true);
    }
  });

  test("ac12_rows_lead_with_photos_and_what_needs_you_is_blue", async ({ page }) => {
    await page.setViewportSize(DESKTOP);
    await page.goto("/prototype/brands");
    const nori = page.locator('[data-slot="card"]').filter({ hasText: "Nori Kitchen" }).first();
    await expect(nori.locator('img[src*="mock"]').first()).toBeVisible();
    await expect(
      page.locator('[data-slot="card"]').filter({ hasText: "Fresh Start" }).first(),
    ).toContainText("Add photos");
    const colour = (name: RegExp | string) =>
      page
        .getByRole("link", { name })
        .first()
        .evaluate((el) => getComputedStyle(el).color);
    // The feed wall makes what needs you cobalt (problems and the review count), the rest quiet.
    const reconnect = await colour("Reconnect LinkedIn");
    const review = await colour("2 to review");
    const nextPost = await colour(/Next post Sat 24 Oct/);
    expect(review).toBe(reconnect);
    expect(nextPost).not.toBe(reconnect);
  });
});

test.describe("FR-B5 ac13 profile versions", () => {
  test("ac13_nori_versions_can_be_compared_and_pulse_draft_accepted", async ({ page }) => {
    await page.goto("/prototype/brands/nori-kitchen/profile");
    await page.getByRole("button", { name: "Versions" }).click();
    await page.getByRole("button", { name: "Compare with current" }).last().click();
    await expect(page.getByRole("heading", { name: "Compare versions" })).toBeVisible();
    await page.getByRole("button", { name: "Back to profile" }).click();

    await page.goto("/prototype/brands/pulse-club/profile");
    await page.getByRole("button", { name: "Review draft" }).click();
    await page.getByRole("button", { name: "Accept draft" }).click();
    await expect(
      page.getByText("Draft accepted. It's now version 3.", { exact: true }),
    ).toBeVisible();
  });
});

test.describe("FR-B4 ac9 profile editing in place", () => {
  test("ac9_edit_a_section_the_sheet_follows_done_then_save_makes_version_4", async ({ page }) => {
    await page.setViewportSize(DESKTOP);
    await page.goto("/prototype/brands/nori-kitchen/profile");
    await expect(page.getByRole("navigation", { name: "Profile sections" })).toBeVisible();
    await page.getByRole("button", { name: "Edit Basics" }).click();
    await page.getByLabel("Name", { exact: true }).first().fill("Nori Kitchen Soho");
    await expect(page.getByText("Nori Kitchen Soho").first()).toBeVisible(); // the sheet follows live
    await page.getByRole("button", { name: /^Done/ }).click();
    await expect(page.getByRole("button", { name: "Edit Basics" })).toBeFocused();
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Saved as version 4", { exact: true })).toBeVisible();
  });

  test("ac9_the_conflict_state_is_reached_from_the_pill", async ({ page }) => {
    await page.goto("/prototype/brands/nori-kitchen/profile");
    await page.getByRole("button", { name: "Prototype states" }).click();
    await page.getByRole("switch", { name: "Someone else saves first" }).click();
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Edit Basics" }).click();
    await page.getByLabel("Tagline").fill("Slow broth, small plates");
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Ken Ito saved a newer version")).toBeVisible();
  });
});

test.describe("FR-C2 ac14 assets", () => {
  test("ac14_dragging_a_file_over_the_page_shows_the_drop_overlay", async ({ page }) => {
    await page.goto("/prototype/brands/nori-kitchen/assets");
    const dataTransfer = await page.evaluateHandle(() => {
      const dt = new DataTransfer();
      dt.items.add(new File(["x"], "drop.jpg", { type: "image/jpeg" }));
      return dt;
    });
    await page.locator("main h1").dispatchEvent("dragenter", { dataTransfer });
    await expect(page.getByText("Drop to upload")).toBeVisible();
  });

  test("ac14_source_filter_changes_the_grid_and_the_detail_sheet_opens", async ({ page }) => {
    await page.goto("/prototype/brands/nori-kitchen/assets");
    await page
      .getByRole("radio", { name: "AI generated" })
      .or(page.getByRole("button", { name: "AI generated", exact: true }))
      .first()
      .click();
    await expect(page.getByText("AI image").first()).toBeVisible();
    await page.getByRole("button", { name: /, AI generated/ }).click();
    const sheet = page.getByRole("dialog");
    await expect(sheet.getByRole("heading", { name: "Crops" })).toBeVisible();
    await expect(sheet.getByRole("heading", { name: "Versions" })).toBeVisible();
  });
});

test.describe("FR-D1 ac15 strategy", () => {
  test("ac15_fresh_start_strategy_is_proposed_until_saved", async ({ page }) => {
    await page.goto("/prototype/brands/fresh-start/strategy");
    await expect(page.getByText("We proposed this from your brand profile")).toBeVisible();
    await expect(page.getByRole("switch", { name: "Post without asking me" })).not.toBeChecked();
    await page.getByRole("button", { name: "Save strategy" }).click();
    await expect(page.getByText("Strategy saved", { exact: true })).toBeVisible();
    await expect(page.getByText("We proposed this from your brand profile")).toHaveCount(0);
  });
});

test.describe("FR-M6 ac19 nothing leaves the browser", () => {
  test("ac19_walking_every_route_of_this_job_makes_only_local_requests", async ({ page }) => {
    const remote: string[] = [];
    page.on("request", (req) => {
      const url = new URL(req.url());
      if (!["localhost", "127.0.0.1"].includes(url.hostname) && url.protocol.startsWith("http")) {
        remote.push(req.url());
      }
    });
    for (const path of [
      "/prototype/auth",
      "/prototype/onboarding",
      "/prototype/brands",
      "/prototype/brands/nori-kitchen/profile",
      "/prototype/brands/nori-kitchen/assets",
      "/prototype/brands/pulse-club/profile",
      "/prototype/brands/fresh-start/strategy",
      "/prototype/p/nori-kitchen-photos",
    ]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
    }
    expect(remote).toEqual([]);
  });

  test("ac19_every_image_on_the_asset_library_is_a_local_path_or_blob", async ({ page }) => {
    await page.goto("/prototype/brands/nori-kitchen/assets");
    const srcs = await page
      .locator("img")
      .evaluateAll((els) => els.map((e) => e.getAttribute("src")));
    expect(srcs.length).toBeGreaterThan(5);
    for (const s of srcs) expect(s ?? "", String(s)).toMatch(/^(\/|blob:|data:)/);
  });
});
