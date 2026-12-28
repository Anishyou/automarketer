import { expect, test, type Page } from "./fixtures";

const PHONE = { width: 375, height: 812 };
const DESKTOP = { width: 1280, height: 800 };

const noHorizontalScroll = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

const NOT_DESIGNED = /This screen isn.t designed yet/;
const BRAND_ROUTES = (id: string) => [
  `/prototype/brands/${id}/profile`,
  `/prototype/brands/${id}/assets`,
  `/prototype/brands/${id}/strategy`,
];
const PUBLIC_ROUTES = [
  "/prototype/auth",
  "/prototype/onboarding",
  "/prototype/p/nori-kitchen-photos",
];
const ALL_ROUTES = [
  ...PUBLIC_ROUTES,
  "/prototype/brands",
  ...BRAND_ROUTES("nori-kitchen"),
  ...BRAND_ROUTES("pulse-club"),
  ...BRAND_ROUTES("fresh-start"),
];

// Hidden states live in the floating "Prototype states" pill: a popover on desktop, a sheet on a phone.
async function scenario(page: Page, name: string) {
  await page.getByRole("button", { name: "Prototype states" }).click();
  await page.getByRole("button", { name, exact: true }).click();
}

test.describe("FR-M1 ac3 every route of this job renders its screen", () => {
  for (const path of ALL_ROUTES) {
    test(`ac3_${path.replaceAll("/", "_")}_has_an_h1_that_is_not_the_placeholder`, async ({
      page,
    }) => {
      await page.goto(path);
      const h1 = page.getByRole("heading", { level: 1 }).first();
      await expect(h1).toBeVisible();
      await expect(h1).not.toHaveText(NOT_DESIGNED);
    });
  }
});

test.describe("FR-M3 ac4 layout at both widths", () => {
  for (const path of ALL_ROUTES) {
    test(`ac4_${path.replaceAll("/", "_")}_has_no_horizontal_scroll_at_375_and_1280`, async ({
      page,
    }) => {
      for (const size of [DESKTOP, PHONE]) {
        await page.setViewportSize(size);
        await page.goto(path);
        await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
        expect(await noHorizontalScroll(page), `${path} at ${size.width}`).toBe(true);
      }
    });
  }

  for (const path of ["/prototype/brands", ...BRAND_ROUTES("nori-kitchen")]) {
    test(`ac4_${path.replaceAll("/", "_")}_shows_the_sidebar_at_1280_and_the_tab_bar_at_375`, async ({
      page,
    }) => {
      await page.setViewportSize(DESKTOP);
      await page.goto(path);
      await expect(page.locator('[data-slot="sidebar-nav"]')).toBeVisible();
      await expect(page.locator('[data-slot="tab-bar"]')).toBeHidden();
      await page.setViewportSize(PHONE);
      await page.goto(path);
      await expect(page.locator('[data-slot="tab-bar"]')).toBeVisible();
      await expect(page.locator('[data-slot="sidebar-nav"]')).toBeHidden();
    });
  }

  for (const path of PUBLIC_ROUTES) {
    test(`ac4_${path.replaceAll("/", "_")}_renders_without_the_shell`, async ({ page }) => {
      for (const size of [DESKTOP, PHONE]) {
        await page.setViewportSize(size);
        await page.goto(path);
        await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
        await expect(page.locator('[data-slot="sidebar-nav"]')).toHaveCount(0);
        await expect(page.locator('[data-slot="tab-bar"]')).toHaveCount(0);
      }
    });
  }

  test("ac4_the_step_rail_shows_at_1280_and_the_step_count_and_progress_at_375", async ({
    page,
  }) => {
    await page.setViewportSize(DESKTOP);
    await page.goto("/prototype/onboarding");
    const rail = page.getByRole("navigation", { name: "Setup steps" });
    await expect(rail).toBeVisible();
    await expect(rail.locator("li")).toHaveCount(6);
    await expect(rail.locator('[aria-current="step"]')).toContainText("Website");
    await page.setViewportSize(PHONE);
    await page.goto("/prototype/onboarding");
    await expect(rail).toBeHidden();
    await expect(page.getByText(/Step 1 of 7/)).toBeVisible();
    await expect(page.getByRole("progressbar").first()).toBeVisible();
  });

  test("ac4_the_prototype_states_pill_never_covers_the_primary_action", async ({ page }) => {
    const overlap = async (a: string, b: string) => {
      const [x, y] = await Promise.all([
        page.getByRole("button", { name: a }).boundingBox(),
        page.getByRole("button", { name: b }).boundingBox(),
      ]);
      expect(x && y).toBeTruthy();
      return !(
        x!.x + x!.width <= y!.x ||
        y!.x + y!.width <= x!.x ||
        x!.y + x!.height <= y!.y ||
        y!.y + y!.height <= x!.y
      );
    };
    for (const size of [DESKTOP, PHONE]) {
      await page.setViewportSize(size);
      await page.goto("/prototype/onboarding");
      expect(await overlap("Prototype states", "Read my website"), `website at ${size.width}`).toBe(
        false,
      );
      await scenario(page, "Works");
      await page.getByRole("button", { name: "Read my website" }).click();
      await expect(page.getByRole("button", { name: "Review profile" })).toBeEnabled({
        timeout: 20000,
      });
      expect(await overlap("Prototype states", "Review profile"), `review at ${size.width}`).toBe(
        false,
      );
      await page.getByRole("button", { name: "Review profile" }).click();
      expect(await overlap("Prototype states", "Continue"), `continue at ${size.width}`).toBe(
        false,
      );
    }
  });
});

test.describe("FR-M5 redesign tokens reach the screen", () => {
  test("ac4_buttons_are_capsules_fields_have_10px_corners_and_headings_use_the_display_font", async ({
    page,
  }) => {
    await page.setViewportSize(DESKTOP);
    await page.goto("/prototype/onboarding");
    const radius = (name: RegExp | string, role: "button" | "textbox") =>
      page
        .getByRole(role, { name })
        .first()
        .evaluate((el) => parseFloat(getComputedStyle(el).borderTopLeftRadius));
    expect(await radius("Read my website", "button")).toBeGreaterThan(100);
    expect(await radius("Website", "textbox")).toBeCloseTo(10, 0);
    const fonts = await page.evaluate(() => ({
      h1: getComputedStyle(document.querySelector("h1")!).fontFamily,
      body: getComputedStyle(document.body).fontFamily,
    }));
    expect(fonts.h1).toMatch(/Segoe UI Variable Display/);
    expect(fonts.body).toMatch(/Segoe UI Variable Text/);
    expect(fonts.body).not.toMatch(/Segoe UI Variable Display/);
  });

  test("ac4_panels_have_20px_corners_and_the_current_rail_item_is_tinted", async ({ page }) => {
    await page.setViewportSize(DESKTOP);
    // The brand list is a flat feed wall; the review post card is a panel.
    await page.goto("/prototype/review");
    const panel = page.getByRole("article");
    expect(await panel.evaluate((el) => parseFloat(getComputedStyle(el).borderTopLeftRadius))).toBe(
      20,
    );
    const current = page.locator('[data-slot="sidebar-nav"]').getByRole("link", { name: "Review" });
    await expect(current).toHaveAttribute("aria-current", "page");
    // The rail tints the current item's icon tile.
    const bg = await current
      .locator("span")
      .first()
      .evaluate((el) => getComputedStyle(el).backgroundColor);
    expect(bg).not.toBe("rgba(0, 0, 0, 0)");
  });
});

test.describe("FR-M6 ac5 routes with no design yet show not designed yet", () => {
  for (const path of ["/prototype/help", "/prototype/brands/nori-kitchen/not-a-screen"]) {
    test(`ac5_${path.replaceAll("/", "_")}_shows_the_placeholder`, async ({ page }) => {
      await page.goto(path);
      await expect(page.getByRole("heading", { name: NOT_DESIGNED })).toBeVisible();
    });
  }
});

async function finishCrawl(page: Page) {
  const review = page.getByRole("button", { name: "Review profile" });
  await expect(review).toBeEnabled({ timeout: 20000 });
  await review.click();
}

test.describe("FR-B1 ac7 J1 sign up to the first calendar by mouse", () => {
  test("ac7_sign_up_then_every_step_in_order_lands_on_the_nori_kitchen_calendar", async ({
    page,
  }) => {
    await page.setViewportSize(DESKTOP);
    await page.goto("/prototype/auth");
    await page.getByRole("tab", { name: "Sign up" }).click();
    await page.getByLabel("Email", { exact: true }).fill("new@example.com");
    await page.getByLabel("Password", { exact: true }).fill("a-long-password");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page).toHaveURL(/\/prototype\/onboarding$/);

    await expect(
      page.getByRole("heading", { level: 1, name: "What's your website?" }),
    ).toBeVisible();
    await scenario(page, "Works");
    await expect(page.getByLabel("Website")).toHaveValue("norikitchen.example");
    await page.getByRole("button", { name: "Read my website" }).click();
    await expect(
      page.getByRole("heading", { level: 1, name: /Reading norikitchen\.example/ }),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: "Review profile" })).toBeDisabled();
    // The brand sheet assembles while pages are read: the colours land before the end.
    await expect(page.getByRole("list", { name: "Brand colours" })).toBeVisible({ timeout: 15000 });
    await expect(
      page.getByRole("heading", { level: 1, name: /We've read norikitchen\.example/ }),
    ).toBeVisible({ timeout: 20000 });
    await finishCrawl(page);

    await expect(
      page.getByRole("heading", { level: 1, name: "Check your brand profile" }),
    ).toBeVisible();
    await expect(page.getByText("3 fields need a look")).toBeVisible();
    await page.getByRole("button", { name: "Show me" }).click();
    await expect(page.getByRole("button", { name: "Edit Audiences" })).toHaveCount(0);
    await page
      .getByRole("button", { name: /^Evidence for / })
      .first()
      .click();
    await expect(
      page.getByRole("dialog").getByText(/https:\/\/norikitchen\.example\//),
    ).toBeVisible();
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Edit Basics" }).click();
    await page.getByLabel("Tagline").fill("Broth worth the walk");
    await page.getByRole("button", { name: "Continue" }).click();

    await expect(
      page.getByRole("heading", { level: 1, name: /Choose how you'll post/ }),
    ).toBeVisible();
    await expect(page.getByText(/^16 posts every 4 weeks on /)).toBeVisible();
    await page.getByRole("button", { name: "Continue" }).click();

    await expect(
      page.getByRole("heading", { level: 1, name: "Which sounds most like you?" }),
    ).toBeVisible();
    await page.getByRole("radio", { name: /^Playful/ }).click();
    await expect(page.getByLabel("Your version")).toHaveValue(/^Our broth got up at 5am/);
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(
      page.getByRole("heading", { level: 1, name: "Connect your accounts" }),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: "Skip for now" })).toBeVisible();
    await page
      .getByRole("button", { name: /^Connect/ })
      .first()
      .click();
    await page.getByRole("dialog").getByRole("button", { name: "Allow" }).click();
    await expect(page.getByText("Instagram connected", { exact: true })).toBeVisible();

    // The rail goes back with every value kept.
    await page.getByRole("button", { name: "Profile, done, go back" }).click();
    await expect(page.getByText("Broth worth the walk").first()).toBeVisible();
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByText("Connected", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Continue" }).click();

    await expect(
      page.getByRole("heading", { level: 1, name: "Ask for real photos" }),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: "Skip for now" })).toBeVisible();
    await page.getByRole("button", { name: "Send link" }).click();
    await expect(page.getByText("Link sent to owner@norikitchen.example")).toBeVisible();
    await expect(page.getByRole("button", { name: "Skip for now" })).toHaveCount(0);
    await page.getByRole("button", { name: "Continue" }).click();

    await expect(page.getByRole("heading", { level: 1, name: "Your first 4 weeks" })).toBeVisible();
    await expect(page.getByRole("heading", { level: 2, name: "Week of 26 Oct" })).toBeVisible();
    await page.getByRole("link", { name: "Go to calendar" }).click();
    await expect(page).toHaveURL(/\/prototype\/brands\/nori-kitchen\/calendar$/);
    await expect(page.getByRole("heading", { level: 1, name: "Calendar" })).toBeVisible();
  });

  test("ac7_accounts_and_photos_can_each_be_skipped", async ({ page }) => {
    await page.goto("/prototype/onboarding");
    await scenario(page, "Works");
    await page.getByRole("button", { name: "Read my website" }).click();
    await finishCrawl(page);
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Your first 4 weeks" })).toBeVisible();
    await page.getByRole("link", { name: "Go to calendar" }).click();
    await expect(page).toHaveURL(/\/prototype\/brands\/nori-kitchen\/calendar$/);
  });
});

test.describe("FR-B1 ac8 crawl failures", () => {
  const cases = [
    ["Typo in address", /We couldn't find norikitchen\.exmaple/, "Edit address"],
    ["Site blocks us", /members-only\.example doesn't let us read it/, "Try another address"],
    ["Site too slow", /slow-site\.example took too long to answer/, "Try again"],
  ] as const;
  for (const [chip, title, retry] of cases) {
    test(`ac8_${chip.replaceAll(" ", "_")}_offers_${retry.replaceAll(" ", "_")}_and_continue_without_a_website`, async ({
      page,
    }) => {
      await page.goto("/prototype/onboarding");
      await scenario(page, chip);
      await expect(page.getByLabel("Website")).toBeFocused();
      await page.getByRole("button", { name: "Read my website" }).click();
      await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible({
        timeout: 20000,
      });
      await expect(page.getByRole("button", { name: retry })).toBeVisible();
      await page.getByRole("button", { name: "Continue without a website" }).click();
      await expect(
        page.getByRole("heading", { level: 1, name: "Tell us about your business" }),
      ).toBeVisible();
    });
  }

  test("ac8_try_again_on_the_slow_site_succeeds_the_second_time", async ({ page }) => {
    await page.goto("/prototype/onboarding");
    await scenario(page, "Site too slow");
    await page.getByRole("button", { name: "Read my website" }).click();
    await page.getByRole("button", { name: "Try again" }).click({ timeout: 20000 });
    await expect(page.getByRole("button", { name: "Review profile" })).toBeEnabled({
      timeout: 20000,
    });
  });
});

test.describe("FR-B7 ac10 no-website path", () => {
  test("ac10_j2_lands_on_the_fresh_start_calendar_and_fresh_start_has_no_evidence_or_re_crawl", async ({
    page,
  }) => {
    await page.setViewportSize(DESKTOP);
    await page.goto("/prototype/onboarding");
    await page.getByRole("button", { name: "I don't have a website" }).click();
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByText("Enter your business name.")).toBeVisible();
    await page.getByLabel("Business name").fill("Fresh Start");
    await page.getByLabel("What you do").fill("A neighbourhood salon in Ancoats.");
    await page.getByRole("combobox", { name: /Industry/ }).click();
    await page.getByRole("option", { name: "Salon or spa" }).click();
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByRole("navigation", { name: "Setup steps" }).locator("li")).toHaveCount(
      6,
    );
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Your first 4 weeks" })).toBeVisible();
    await page.getByRole("link", { name: "Go to calendar" }).click();
    await expect(page).toHaveURL(/\/prototype\/brands\/fresh-start\/calendar$/);

    await page.goto("/prototype/brands/fresh-start/profile");
    await expect(page.getByRole("button", { name: /^Evidence for / })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Re-crawl website" })).toHaveCount(0);
  });
});

// Keyboard helpers: the focused element's name and whether it shows a focus ring.
const focused = (page: Page) =>
  page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    if (!el) return { name: "", ring: false };
    const s = getComputedStyle(el);
    const name =
      el.getAttribute("aria-label") ??
      (el as HTMLInputElement).labels?.[0]?.textContent ??
      el.textContent ??
      "";
    const outline = s.outlineStyle === "solid" && parseFloat(s.outlineWidth) >= 2;
    return { name: name.trim(), ring: outline || s.boxShadow !== "none" };
  });

async function tabTo(page: Page, name: RegExp, max = 300) {
  for (let i = 0; i < max; i++) {
    await page.keyboard.press("Tab");
    const f = await focused(page);
    expect(f.ring, `focus ring on "${f.name}"`).toBe(true);
    if (name.test(f.name)) return;
  }
  throw new Error(`Tab never reached ${name}`);
}

test.describe("FR-M3 ac11 keyboard only", () => {
  test("ac11_j1_completes_from_onboarding_to_the_calendar_hop_with_a_visible_focus_ring", async ({
    page,
  }) => {
    await page.setViewportSize(DESKTOP);
    await page.goto("/prototype/onboarding");

    await tabTo(page, /^Website$/);
    await page.keyboard.type("norikitchen.example");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("heading", { level: 1, name: /Reading/ })).toBeVisible();
    await expect(page.getByRole("button", { name: "Review profile" })).toBeEnabled({
      timeout: 20000,
    });
    await tabTo(page, /^Review profile$/);
    await page.keyboard.press("Enter");

    const heading = page.getByRole("heading", { level: 1, name: "Check your brand profile" });
    await expect(heading).toBeFocused();
    await tabTo(page, /^Continue$/);
    await page.keyboard.press("Enter");
    await expect(
      page.getByRole("heading", { level: 1, name: /Choose how you'll post/ }),
    ).toBeFocused();
    await tabTo(page, /^Continue$/);
    await page.keyboard.press("Enter");

    await expect(
      page.getByRole("heading", { level: 1, name: "Which sounds most like you?" }),
    ).toBeFocused();
    await tabTo(page, /^Skip for now$/);
    await page.keyboard.press("Enter");
    await expect(
      page.getByRole("heading", { level: 1, name: "Connect your accounts" }),
    ).toBeFocused();
    await tabTo(page, /^Connect/);
    await page.keyboard.press("Enter");
    await expect(page.getByRole("dialog")).toBeVisible();
    await tabTo(page, /^Allow$/);
    await page.keyboard.press("Space");
    await expect(page.getByText("Instagram connected", { exact: true })).toBeVisible();
    await tabTo(page, /^Continue$/);
    await page.keyboard.press("Enter");

    await expect(
      page.getByRole("heading", { level: 1, name: "Ask for real photos" }),
    ).toBeFocused();
    await tabTo(page, /^Skip for now$/);
    await page.keyboard.press("Space");

    await expect(page.getByRole("heading", { level: 1, name: "Your first 4 weeks" })).toBeFocused();
    await tabTo(page, /^Go to calendar$/);
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/prototype\/brands\/nori-kitchen\/calendar$/);
  });

  test("ac11_selects_and_tabs_work_with_the_arrow_keys", async ({ page }) => {
    await page.goto("/prototype/auth");
    await page.getByRole("tab", { name: "Sign in" }).focus();
    await page.keyboard.press("ArrowRight");
    await expect(page.getByRole("tab", { name: "Sign up" })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    await page.goto("/prototype/onboarding");
    await page.getByRole("button", { name: "I don't have a website" }).focus();
    await page.keyboard.press("Enter");
    await tabTo(page, /industry/i);
    await page.keyboard.press("Enter");
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("combobox", { name: /Industry/ })).not.toHaveText(/Choose|Select/i);
  });

  test("ac11_goal_cards_and_day_chips_move_with_the_arrow_keys_and_show_a_focus_ring", async ({
    page,
  }) => {
    await page.setViewportSize(DESKTOP);
    await page.goto("/prototype/brands/pulse-club/strategy");
    await tabTo(page, /^Awareness/);
    const awareness = page.getByRole("radio", { name: /^Awareness/ });
    await expect(awareness).toBeFocused();
    await page.keyboard.press("ArrowRight");
    const traffic = page.getByRole("radio", { name: /^Traffic/ });
    await expect(traffic).toBeFocused();
    await expect(traffic).toBeChecked();

    // Day chips: arrows move, Space toggles, and the focus ring shows on the chip.
    await tabTo(page, /^Thursday$/);
    const thursday = page
      .getByRole("button", { name: "Thursday" })
      .or(page.getByRole("radio", { name: "Thursday" }));
    await expect(thursday.first()).toBeFocused();
    await page.keyboard.press("ArrowRight");
    await expect(
      page
        .getByRole("button", { name: "Friday" })
        .or(page.getByRole("radio", { name: "Friday" }))
        .first(),
    ).toBeFocused();
    await page.keyboard.press("Space");
    expect((await focused(page)).ring).toBe(true);
  });

  test("ac11_the_prototype_states_pill_is_the_last_tab_stop_and_escape_returns_to_it", async ({
    page,
  }) => {
    await page.setViewportSize(DESKTOP);
    await page.goto("/prototype/auth");
    await tabTo(page, /^Prototype states$/);
    await page.keyboard.press("Enter");
    await expect(page.getByRole("button", { name: "Open sample invite" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("button", { name: "Prototype states" })).toBeFocused();
  });
});
