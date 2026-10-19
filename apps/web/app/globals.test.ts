import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, test } from "vitest";

const css = readFileSync(join(process.cwd(), "app", "globals.css"), "utf8");

function declarations(selector: string): Map<string, string> {
  const out = new Map<string, string>();
  const block = new RegExp(`(?:^|\\n)\\s*${selector}\\s*\\{([^}]*)\\}`, "g");
  for (const m of css.matchAll(block)) {
    for (const d of m[1].matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) out.set(d[1], d[2].trim());
  }
  return out;
}

const light = declarations(":root");
const dark = declarations("\\.dark");

const COLOUR_TOKENS = [
  "background", "foreground", "card", "card-foreground", "popover", "popover-foreground",
  "primary", "primary-foreground", "primary-subtle", "link", "secondary", "secondary-foreground",
  "muted", "muted-foreground", "accent", "accent-foreground", "destructive", "destructive-subtle",
  "success", "success-subtle", "warning", "warning-subtle", "border", "input", "ring", "scrim",
  "chart-1", "chart-2", "chart-3", "chart-4", "chart-5", "sidebar", "sidebar-foreground",
  "sidebar-primary", "sidebar-primary-foreground", "sidebar-accent", "sidebar-accent-foreground",
  "sidebar-border", "sidebar-ring",
]; // prettier-ignore

function channel(v: number): number {
  const c = v / 255;
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

function luminance(hex: string): number {
  const h = hex.replace("#", "");
  const [r, g, b] = [0, 2, 4].map((i) => channel(parseInt(h.slice(i, i + 2), 16)));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function ratio(fg: string, bg: string): number {
  const [a, b] = [luminance(fg), luminance(bg)].sort((x, y) => y - x);
  return (a + 0.05) / (b + 0.05);
}

describe("FR-M3 ac3 design tokens in globals.css", () => {
  test("ac3_colour_tokens_defined_in_root_and_dark_as_hex", () => {
    for (const [name, theme] of [
      ["light", light],
      ["dark", dark],
    ] as const) {
      for (const token of COLOUR_TOKENS) {
        const value = theme.get(`--${token}`);
        expect(value, `--${token} missing in ${name}`).toBeDefined();
        expect(value, `--${token} in ${name}`).toMatch(/^#[0-9a-f]{6}([0-9a-f]{2})?$/i);
      }
    }
  });

  test("ac3_dark_is_a_designed_theme_not_the_light_values", () => {
    expect(dark.get("--background")).toMatch(/^#/);
    for (const token of [
      "background",
      "foreground",
      "card",
      "popover",
      "border",
      "muted-foreground",
    ]) {
      expect(dark.get(`--${token}`)?.toLowerCase()).not.toBe(
        light.get(`--${token}`)?.toLowerCase(),
      );
    }
  });

  test("ac3_font_stack_and_five_type_sizes", () => {
    expect(css).toMatch(/--font-sans:[^;]*-apple-system[^;]*sans-serif/);
    const sizes: Record<string, string> = {
      display: "34",
      title: "24",
      headline: "20",
      body: "16",
      caption: "13",
    };
    for (const [name, px] of Object.entries(sizes)) {
      expect(css, `--text-${name}`).toMatch(new RegExp(`--text-${name}:\\s*${px}px`));
      expect(css, `--text-${name} line height`).toMatch(new RegExp(`--text-${name}--line-height:`));
    }
    expect(css).toMatch(/--text-display--letter-spacing:\s*-/);
  });

  test("ac3_radii_6_10_14_20", () => {
    for (const [name, px] of [
      ["sm", 6],
      ["md", 10],
      ["lg", 14],
      ["xl", 20],
    ] as const) {
      expect(css, `--radius-${name}`).toMatch(new RegExp(`--radius-${name}:\\s*${px}px`));
    }
  });

  test("ac3_soft_shadows_for_floating_layers_in_both_themes", () => {
    for (const theme of [light, dark]) {
      expect(theme.has("--elevation-popover")).toBe(true);
      expect(theme.has("--elevation-overlay")).toBe(true);
    }
    expect(css).toMatch(/--shadow-popover:/);
    expect(css).toMatch(/--shadow-overlay:/);
  });

  test("ac3_motion_durations_within_150_250_ms_and_one_easing", () => {
    const fast = light.get("--duration-fast");
    const base = light.get("--duration-base");
    const slow = light.get("--duration-slow");
    expect([fast, base, slow].map((v) => parseInt(v ?? "0", 10))).toEqual([150, 200, 250]);
    expect(css).toMatch(/--ease-standard:\s*cubic-bezier\(/);
  });

  test("ac3_reduced_motion_disables_transitions_and_animations", () => {
    const m = css.match(/@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{([\s\S]*)/);
    expect(m, "reduced motion media query").not.toBeNull();
    expect(m![1]).toMatch(/animation:\s*none/);
    expect(m![1]).toMatch(/transition:\s*none/);
  });

  test("ac3_color_scheme_matches_theme", () => {
    expect(css).toMatch(/color-scheme:\s*light/);
    expect(css).toMatch(/color-scheme:\s*dark/);
  });
});

// [foreground, background, minimum ratio]; docs/design.md "Contrast" table.
const PAIRS: [string, string, number][] = [
  ["foreground", "background", 4.5], ["foreground", "card", 4.5], ["foreground", "popover", 4.5],
  ["card-foreground", "card", 4.5], ["popover-foreground", "popover", 4.5],
  ["muted-foreground", "background", 4.5], ["muted-foreground", "card", 4.5],
  ["muted-foreground", "muted", 4.5], ["muted-foreground", "popover", 4.5],
  ["muted-foreground", "accent", 4.5],
  ["primary-foreground", "primary", 4.5], ["secondary-foreground", "secondary", 4.5],
  ["accent-foreground", "accent", 4.5],
  ["link", "background", 4.5], ["link", "card", 4.5], ["link", "popover", 4.5],
  ["link", "primary-subtle", 4.5],
  ["destructive", "background", 4.5], ["destructive", "card", 4.5],
  ["destructive", "destructive-subtle", 4.5],
  ["success", "background", 4.5], ["success", "card", 4.5], ["success", "success-subtle", 4.5],
  ["warning", "background", 4.5], ["warning", "card", 4.5], ["warning", "warning-subtle", 4.5],
  ["background", "foreground", 4.5],
  ["ring", "background", 3], ["ring", "card", 3], ["ring", "popover", 3],
  ["input", "background", 3], ["input", "card", 3], ["input", "popover", 3],
]; // prettier-ignore

describe("NFR-U2 FR-M3 ac4 contrast", () => {
  for (const [name, theme] of [
    ["light", light],
    ["dark", dark],
  ] as const) {
    test(`ac4_every_token_pair_meets_wcag_aa_in_${name}`, () => {
      const failures: string[] = [];
      for (const [fg, bg, min] of PAIRS) {
        const a = theme.get(`--${fg}`);
        const b = theme.get(`--${bg}`);
        if (!a || !b) {
          failures.push(`--${fg} on --${bg}: token missing`);
          continue;
        }
        const r = ratio(a, b);
        if (r < min) failures.push(`--${fg} ${a} on --${bg} ${b} is ${r.toFixed(2)}, needs ${min}`);
      }
      expect(failures).toEqual([]);
    });
  }
});
