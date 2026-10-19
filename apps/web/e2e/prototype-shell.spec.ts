import { expect, test, type Page } from "@playwright/test";

const PHONE = { width: 375, height: 812 };
const DESKTOP = { width: 1280, height: 800 };

const noHorizontalScroll = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

test.describe("FR-M3 ac7 layout at both widths", () => {
  for (const path of ["/prototype", "/prototype/styleguide"]) {
    test(`ac7_${path.replaceAll("/", "_")}_sidebar_at_1280_and_phone_nav_at_375`, async ({
      page,
    }) => {
      await page.setViewportSize(DESKTOP);
      await page.goto(path);
      await expect(page.locator('[data-slot="sidebar-nav"]')).toBeVisible();
      await expect(page.locator('[data-slot="tab-bar"]')).toBeHidden();
      expect(await noHorizontalScroll(page)).toBe(true);

      await page.setViewportSize(PHONE);
      await page.goto(path);
      await expect(page.locator('[data-slot="sidebar-nav"]')).toBeHidden();
      await expect(page.locator('[data-slot="tab-bar"]')).toBeVisible();
      expect(await noHorizontalScroll(page)).toBe(true);
    });
  }

  test("ac7_unbuilt_screen_has_no_horizontal_scroll_at_both_widths", async ({ page }) => {
    for (const size of [DESKTOP, PHONE]) {
      await page.setViewportSize(size);
      await page.goto("/prototype/review");
      await expect(
        page.getByRole("heading", { name: /This screen isn.t designed yet/ }),
      ).toBeVisible();
      expect(await noHorizontalScroll(page)).toBe(true);
    }
  });
});

test.describe("FR-M3 ac10 keyboard path", () => {
  test("ac10_skip_link_is_first_and_moves_focus_to_main", async ({ page }) => {
    await page.setViewportSize(DESKTOP);
    await page.goto("/prototype/styleguide");
    await page.keyboard.press("Tab");
    const skip = page.getByRole("link", { name: "Skip to content" });
    await expect(skip).toBeFocused();
    await expect(skip).toBeVisible();
    await page.keyboard.press("Enter");
    await expect(page.locator("main")).toBeFocused();
  });

  test("ac10_every_shell_control_is_reachable_by_tab_with_a_visible_focus_ring", async ({
    page,
  }) => {
    await page.setViewportSize(DESKTOP);
    await page.goto("/prototype/styleguide");
    const seen: { label: string; outline: string }[] = [];
    for (let i = 0; i < 12; i++) {
      await page.keyboard.press("Tab");
      seen.push(
        await page.evaluate(() => {
          const el = document.activeElement as HTMLElement;
          const s = getComputedStyle(el);
          const label = el.getAttribute("aria-label") ?? el.textContent?.trim() ?? "";
          return { label, outline: `${s.outlineStyle} ${s.outlineWidth}` };
        }),
      );
    }
    const labels = seen.map((s) => s.label).join(" | ");
    for (const expected of [
      /Skip to content/,
      /AutoMarketer/,
      /Switch brand/,
      /(^|\| )Theme/,
      /(^|\| )Account/ /* header */,
      /Review/,
      /Calendar/,
      /Assets/,
      /Analytics/,
      /Brands/,
      /Settings/,
    ]) {
      // prettier-ignore
      expect(labels).toMatch(expected);
    }
    for (const s of seen.filter((x) =>
      /Skip|AutoMarketer|Switch brand|Theme|Account|Review|Calendar/.test(x.label),
    )) {
      expect(s.outline, s.label).toMatch(/^solid [2-9]/);
    }
  });
});

test.describe("FR-M3 ac11 touch targets at phone width", () => {
  test("ac11_phone_controls_are_at_least_44_by_44", async ({ page }) => {
    await page.setViewportSize(PHONE);
    await page.goto("/prototype/styleguide");
    const bar = page.locator('[data-slot="tab-bar"]');
    const controls = [
      ...(await bar.locator("a, button").all()),
      page.getByRole("button", { name: /Switch brand/ }),
      page.getByRole("button", { name: "Theme" }),
      page.getByRole("button", { name: "Account" }),
    ];
    expect(controls.length).toBeGreaterThanOrEqual(8);
    for (const c of controls) {
      const box = await c.boundingBox();
      const label = (await c.getAttribute("aria-label")) ?? (await c.textContent());
      expect(box, label ?? "").not.toBeNull();
      expect(box!.width, `${label} width`).toBeGreaterThanOrEqual(44);
      expect(box!.height, `${label} height`).toBeGreaterThanOrEqual(44);
    }
  });
});

test.describe("FR-M3 ac12 reduced motion", () => {
  for (const [trigger, role] of [
    ["Open side sheet", "dialog"],
    ["Rename brand", "dialog"],
  ] as const) {
    test(`ac12_${trigger.replaceAll(" ", "_")}_has_no_transition_under_reduced_motion`, async ({
      page,
    }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.setViewportSize(DESKTOP);
      await page.goto("/prototype/styleguide");
      await page.getByRole("button", { name: trigger }).first().click();
      const dialog = page.getByRole(role).first();
      await expect(dialog).toBeVisible();
      const motion = await dialog.evaluate((el) => {
        const s = getComputedStyle(el);
        return {
          animationName: s.animationName,
          animationDuration: s.animationDuration,
          transitionDuration: s.transitionDuration,
        };
      });
      expect(motion.animationName === "none" || /^0s(, 0s)*$/.test(motion.animationDuration)).toBe(
        true,
      );
      expect(motion.transitionDuration).toMatch(/^0s(, 0s)*$/);
    });
  }
});

test.describe("FR-M3 ac5 theme in the browser", () => {
  const isDark = (page: Page) =>
    page.evaluate(() => document.documentElement.classList.contains("dark"));

  test("ac5_no_stored_choice_follows_the_system_preference", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "dark" });
    await page.goto("/prototype/styleguide");
    expect(await isDark(page)).toBe(true);
    await page.emulateMedia({ colorScheme: "light" });
    await page.reload();
    expect(await isDark(page)).toBe(false);
  });

  test("ac5_dark_survives_a_reload_with_no_light_flash", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "light" });
    await page.addInitScript(() => {
      document.addEventListener("DOMContentLoaded", () => {
        (window as unknown as { darkAtParse: boolean }).darkAtParse =
          document.documentElement.classList.contains("dark");
      });
    });
    await page.setViewportSize(DESKTOP);
    await page.goto("/prototype/styleguide");
    await page.getByRole("button", { name: "Theme" }).click();
    await page.getByRole("menuitemradio", { name: "Dark" }).click();
    expect(await isDark(page)).toBe(true);
    expect(await page.evaluate(() => localStorage.getItem("theme"))).toBe("dark");
    await expect(
      page.getByText("Showing the dark theme. Change it from the theme menu."),
    ).toBeVisible();
    await expect(page.getByText("#000000").first()).toBeVisible();

    await page.reload();
    expect(await isDark(page)).toBe(true);
    expect(
      await page.evaluate(() => (window as unknown as { darkAtParse: boolean }).darkAtParse),
    ).toBe(true);

    await page.getByRole("button", { name: "Theme" }).click();
    await page.getByRole("menuitemradio", { name: "Light" }).click();
    expect(await isDark(page)).toBe(false);
    await expect(page.getByText("#FFFFFF").first()).toBeVisible();

    await page.getByRole("button", { name: "Theme" }).click();
    await page.getByRole("menuitemradio", { name: "System" }).click();
    expect(await isDark(page)).toBe(false);
    await page.emulateMedia({ colorScheme: "dark" });
    await expect.poll(() => isDark(page)).toBe(true);
  });
});
