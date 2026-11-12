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
    const dirs = ["app/(public)/onboarding", "app/(app)/brands", "app/(app)/review", "components"];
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
