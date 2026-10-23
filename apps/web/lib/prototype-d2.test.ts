import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, test } from "vitest";

const web = process.cwd(); // vitest runs from apps/web
const root = join(web, "..", "..");

function files(dir: string, includeTests = false): string[] {
  if (!existsSync(dir)) return [];
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return name === "node_modules" ? [] : files(p, includeTests);
    const isTest = /\.test\./.test(name);
    return /\.(tsx?|css|md)$/.test(name) && (includeTests || !isTest) ? [p] : [];
  });
}

function section(doc: string, heading: string): string {
  const lines = doc.split("\n");
  const start = lines.findIndex((l) => new RegExp(`^##\\s+${heading}`, "i").test(l));
  if (start < 0) return "";
  const end = lines.findIndex((l, i) => i > start && /^##\s/.test(l));
  return lines.slice(start, end < 0 ? undefined : end).join("\n");
}

describe("FR-M5 ac20 components take data as props", () => {
  test("ac20_no_file_under_components_mentions_mocks", () => {
    const all = files(join(web, "components"), true);
    expect(existsSync(join(web, "components", "brand")), "components/brand is built").toBe(true);
    for (const f of all) expect(readFileSync(f, "utf8"), f).not.toMatch(/mocks/);
  });

  test("ac20_the_screen_components_exist_under_components_brand_and_assets", () => {
    for (const f of [
      "prototype/prototype-states",
      "brand/brand-nav",
      "brand/brand-card",
      "brand/profile-form",
      "brand/evidence-popover",
      "brand/profile-diff",
      "brand/strategy-form",
      "brand/photo-request-form",
      "brand/calendar-preview",
      "assets/upload-queue",
      "assets/asset-tile",
      "assets/asset-sheet",
      // The redesign (rework 2): the brand sheet, the new base components, the segmented chips.
      "brand/brand-mark",
      "brand/brand-sheet",
      "ui/toggle-group",
      "ui/radio-group",
    ]) {
      expect(existsSync(join(web, "components", `${f}.tsx`)), f).toBe(true);
    }
  });

  test("ac20_the_brand_ink_helper_lives_in_lib", () => {
    expect(existsSync(join(web, "lib", "brand-ink.ts"))).toBe(true);
  });
});

describe("FR-M6 ac19 no network in the prototype", () => {
  const sources = ["app/prototype", "mocks", "components"].flatMap((d) => files(join(web, d)));

  test("ac19_no_fetch_or_xhr_in_prototype_mocks_or_components", () => {
    // Guard against passing before the screens exist.
    expect(existsSync(join(web, "app", "prototype", "(public)", "auth", "page.tsx"))).toBe(true);
    for (const f of sources) {
      const code = readFileSync(f, "utf8");
      expect(code, f).not.toMatch(/\bfetch\s*\(/);
      expect(code, f).not.toMatch(/XMLHttpRequest|navigator\.sendBeacon|new\s+WebSocket/);
    }
  });

  test("ac19_no_src_or_poster_points_at_a_remote_url", () => {
    expect(existsSync(join(web, "mocks", "assets.ts"))).toBe(true);
    for (const f of sources) {
      const code = readFileSync(f, "utf8");
      expect(code, f).not.toMatch(/\b(src|poster)\s*=\s*\{?\s*["'`]https?:/);
      expect(code, f).not.toMatch(/\b(src|image|poster|thumb\w*)\s*:\s*["'`]https?:/);
    }
  });
});

describe("FR-M5 ac22 DESIGN.md documents the screens", () => {
  const doc = readFileSync(join(root, "docs", "DESIGN.md"), "utf8");
  const screens = section(doc, "Screens");

  test("ac22_screens_has_an_entry_with_its_route_for_each_of_the_seven_screens", () => {
    const headings = [...screens.matchAll(/^###\s+(.+)$/gm)].map((m) => m[1]);
    for (const route of [
      "/prototype/auth",
      "/prototype/onboarding",
      "/prototype/brands",
      "/prototype/brands/[id]/profile",
      "/prototype/brands/[id]/assets",
      "/prototype/brands/[id]/strategy",
      "/prototype/p/[token]",
    ]) {
      expect(
        headings.some((h) => h.includes(`\`${route}\``)),
        route,
      ).toBe(true);
    }
  });

  test("ac22_design_md_describes_the_redesigned_system", () => {
    const lower = doc.toLowerCase();
    for (const word of [
      "segoe ui variable",
      "--font-display",
      "--on-brand-light",
      "--on-brand-dark",
      "ink rule",
      "togglegroup",
      "radiogroup",
      "brandmark",
      "brandsheet",
      "prototype states",
      "step rail",
      "rounded-full",
      "rounded-xl",
    ]) {
      expect(lower, word).toContain(word);
    }
    // The old inline strip is gone from the conventions.
    expect(doc).not.toContain("one labelled `PrototypeStates` strip per screen");
  });

  test("ac22_screens_documents_the_journeys_j1_to_j7", () => {
    for (let n = 1; n <= 7; n++) expect(screens, `J${n}`).toMatch(new RegExp(`\\bJ${n}\\b`));
  });

  test("ac22_prototype_index_entry_lists_the_new_screens", () => {
    const entry = screens.split(/^###\s+/m).find((s) => s.startsWith("Prototype index")) ?? "";
    expect(entry).not.toMatch(/Today: Styleguide and Not designed yet\./);
    for (const word of ["Auth", "Onboarding", "Brands", "Brand profile", "Assets", "Strategy"]) {
      expect(entry, word).toContain(word);
    }
    expect(entry).toMatch(/Photo request/);
  });

  test("ac22_prototype_conventions_names_the_mock_files_that_exist", () => {
    const conventions = section(doc, "Prototype conventions");
    const mocks = readdirSync(join(web, "mocks")).filter(
      (f) => f.endsWith(".ts") && !f.endsWith(".test.ts"),
    );
    for (const f of [
      "agency-brands.ts",
      "profiles.ts",
      "crawl.ts",
      "strategies.ts",
      "calendar.ts",
      "social-accounts.ts",
      "assets.ts",
      "photo-requests.ts",
      "invites.ts",
    ]) {
      expect(mocks, f).toContain(f);
    }
    for (const f of mocks) expect(conventions, f).toContain(f);
  });
});
