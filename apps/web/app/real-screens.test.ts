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
    const dirs = ["app/(public)/onboarding", "app/(app)/brands", "components"];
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
    const bad = files.filter(
      (f) =>
        !f.includes(join("components", "prototype")) &&
        /from\s+["'](@\/mocks|@\/app\/prototype|(@\/)?components\/prototype)/.test(
          readFileSync(f, "utf8"),
        ),
    );
    expect(bad).toEqual([]);
  });
});
