import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, test } from "vitest";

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
