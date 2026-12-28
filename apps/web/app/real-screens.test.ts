/* eslint-disable @typescript-eslint/ban-ts-comment */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { cleanup, render, screen, within } from "@testing-library/react";
import { createElement, type ComponentType } from "react";
import { describe, expect, test, vi } from "vitest";

vi.mock("next/navigation", () => ({
  usePathname: () => "/settings",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

const root = join(__dirname, "..");
const walk = (dir: string): string[] =>
  readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) return walk(p);
    return /\.(tsx?|jsx?)$/.test(n) && !/\.test\.tsx?$/.test(n) ? [p] : [];
  });

describe("FR-M5 real screens use no fixtures", () => {
  test("ac22_real_routes_and_components_import_no_mocks_or_prototype_code", () => {
    const dirs = [
      "app/(public)/onboarding",
      "app/(app)/brands",
      "app/(app)/review",
      "app/(app)/posts",
      "app/(app)/settings",
      "components",
    ];
    const files = dirs.flatMap((d) => {
      try {
        return walk(join(root, d));
      } catch {
        return [];
      }
    });
    // the onboarding and brand routes must exist (this fails before the build)
    expect(files.some((f) => f.includes("onboarding"))).toBe(true);
    expect(files.some((f) => f.includes(join("app", "(app)", "brands")))).toBe(true);
    expect(files.some((f) => f.includes(join("app", "(app)", "review")))).toBe(true);
    expect(files.some((f) => f.includes(join("app", "(app)", "posts")))).toBe(true);
    expect(files.some((f) => f.includes(join("app", "(app)", "settings")))).toBe(true);
    const bad = files.filter(
      (f) =>
        !f.includes(join("components", "prototype")) &&
        /from\s+["'](@\/mocks|@\/app\/prototype|(@\/)?components\/prototype)/.test(
          readFileSync(f, "utf8"),
        ),
    );
    expect(bad).toEqual([]);
  });

  test("ac20_review_queue_is_one_shared_screen_for_the_prototype_and_the_real_route", () => {
    const shared = readFileSync(join(root, "components/post/review-queue.tsx"), "utf8");
    expect(shared).toMatch(/export\s+(function|const)\s+ReviewQueue\b/);
    const uses = (f: string) => /from\s+["']@\/components\/post\/review-queue["']/.test(f);
    expect(uses(readFileSync(join(root, "app/prototype/(app)/review/page.tsx"), "utf8"))).toBe(
      true,
    );
    const real = walk(join(root, "app/(app)/review"));
    expect(real.some((f) => uses(readFileSync(f, "utf8")))).toBe(true);
  });
});

describe("FR-M1 shared post, settings and analytics screens", () => {
  const screens = [
    {
      name: "PostDetail",
      shared: "components/post/post-detail",
      prototype: "app/prototype/(app)/posts/[id]",
      real: "app/(app)/posts",
    },
    {
      name: "SocialAccountsSettings",
      shared: "components/settings/social-accounts-settings",
      prototype: "app/prototype/(app)/settings/social-accounts",
      real: "app/(app)/settings",
    },
    {
      name: "AnalyticsScreen",
      shared: "components/insights/analytics-screen",
      prototype: "app/prototype/(app)/brands/[id]/analytics",
      real: "app/(app)/brands/[id]/analytics",
    },
  ];
  const filesIn = (dir: string) => {
    try {
      return walk(join(root, dir));
    } catch {
      return [];
    }
  };

  test.each(screens)(
    "ac26_$name is one shared screen for the prototype and the real route",
    ({ name, shared, prototype, real }) => {
      const source = readFileSync(join(root, `${shared}.tsx`), "utf8");
      expect(source).toMatch(new RegExp(String.raw`export\s+(function|const)\s+${name}`));
      const uses = (f: string) =>
        readFileSync(f, "utf8").includes(`from "@/${shared}"`) ||
        readFileSync(f, "utf8").includes(`from '@/${shared}'`);
      expect(filesIn(prototype).some(uses)).toBe(true);
      expect(filesIn(real).some(uses)).toBe(true);
    },
  );
});

describe("FR-M5 real screens use no fixtures (brand list)", () => {
  test("ac23_the_brand_list_is_one_shared_screen_for_the_prototype_and_the_real_route", () => {
    const shared = readFileSync(join(root, "components/brand/brand-list.tsx"), "utf8");
    expect(shared).toMatch(/export\s+(function|const)\s+BrandList\b/);
    const uses = (f: string) => /from\s+["']@\/components\/brand\/brand-list["']/.test(f);
    const dirOf = (d: string) => {
      try {
        return walk(join(root, d));
      } catch {
        return [];
      }
    };
    const prototype = dirOf("app/prototype/(app)/brands").filter((f) => !f.includes("[id]"));
    const real = dirOf("app/(app)/brands").filter((f) => !f.includes("[id]"));
    expect(prototype.some((f) => uses(readFileSync(f, "utf8")))).toBe(true);
    expect(real.some((f) => uses(readFileSync(f, "utf8")))).toBe(true);
  });
});

describe("FR-M1 shared post, settings and analytics screens (section list)", () => {
  const read = (f: string) => readFileSync(join(root, f), "utf8");
  const sharedImport =
    /import\s*\{[^}]*\bSectionList\b[^}]*\}\s*from\s*["']@\/components\/settings\/section["']/;

  test("ac13_the_section_list_is_shared_by_the_prototype_frame_and_the_real_index", () => {
    expect(read("components/settings/section.tsx")).toMatch(
      /export\s+(function|const)\s+SectionList\b/,
    );
    const frame = read("app/prototype/(app)/settings/settings-frame.tsx");
    expect(frame).toMatch(sharedImport);
    expect(frame).not.toContain('aria-label="Settings"');
    expect(read("app/(app)/settings/settings-index.tsx")).toMatch(sharedImport);
  });

  test("ac13_the_real_index_nav_has_no_lg_classes", async () => {
    window.matchMedia = ((q: string) => ({
      matches: false,
      media: q,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    })) as unknown as typeof window.matchMedia;
    globalThis.ResizeObserver ??= class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
    const { AppShell } = (await import("@/components/shell/app-shell")) as unknown as {
      AppShell: ComponentType<Record<string, unknown>>;
    };
    // A glob, so the import is only resolved once the module this job builds exists.
    // @ts-ignore import.meta.glob is vite's
    const pages = import.meta.glob("./(app)/settings/page.tsx") as Record<
      string,
      () => Promise<{ default: ComponentType }>
    >;
    const page = await pages["./(app)/settings/page.tsx"]();
    render(
      createElement(
        AppShell,
        {
          user: { email: "ada@example.com", role: "owner" },
          workspaces: [{ id: "w1", name: "Ada workspace" }],
          brands: [{ id: "a1", workspaceId: "w1", name: "Nori Kitchen", vertical: "restaurant" }],
          basePath: "",
        },
        createElement(page.default),
      ),
    );
    const nav = screen.getByRole("navigation", { name: "Settings" });
    expect(within(nav).getAllByRole("link")).not.toHaveLength(0);
    const tokens = [nav, ...nav.querySelectorAll("*")].flatMap((e) => [...e.classList]);
    expect(tokens.length).toBeGreaterThan(0);
    expect(tokens.filter((t) => t.startsWith("lg:"))).toEqual([]);
    cleanup();
  });
});

describe("FR-M1 docs name the real Accounts step and the settings index", () => {
  const squash = (f: string) => readFileSync(join(root, "../..", f), "utf8").replace(/\s+/g, " ");

  test("ac16_design_md_describes_the_accounts_step_and_the_settings_index", () => {
    const design = squash("docs/DESIGN.md");
    expect(design).not.toContain("Accounts is not available yet");
    const start = design.indexOf("`/onboarding` (`app/(public)/onboarding/`");
    expect(start).toBeGreaterThan(-1);
    const end = design.indexOf(" - `/", start + 1);
    const paragraph = design.slice(start, end > start ? end : undefined);
    for (const text of [
      "partner",
      "Couldn't open our partner's window",
      "{Platform} connected",
      "{Platform} isn't connected",
      "Couldn't load social accounts",
      "Reconnect",
      "Disconnected",
      "no Disconnect",
      "Continue",
      "Skip for now",
    ])
      expect(paragraph, text).toContain(text);
    expect(design).toContain("Real app (`/settings`)");
    expect(design).not.toContain("no section list");
  });

  test("ac16_claude_md_lists_the_index_the_client_and_the_accounts_step", () => {
    const claude = squash("CLAUDE.md");
    expect(claude).toContain("`lib/api/social-accounts.ts`");
    expect(claude).toMatch(/`(apps\/web\/)?app\/\(app\)\/settings\/`/);
    expect(claude).toMatch(/Accounts step.{0,300}\bconnect\b.{0,200}\bsync\b/);
  });
});
