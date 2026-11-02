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

describe("FR-M5 redesign tokens in globals.css", () => {
  test("the_two_on_brand_ink_tokens_exist_in_both_themes_as_white_and_black", () => {
    for (const [name, theme] of [
      ["light", light],
      ["dark", dark],
    ] as const) {
      expect(theme.get("--on-brand-light")?.toUpperCase(), `light ink in ${name}`).toBe("#FFFFFF");
      expect(theme.get("--on-brand-dark")?.toUpperCase(), `dark ink in ${name}`).toBe("#000000");
    }
  });

  test("the_system_font_stacks_name_segoe_ui_variable_and_a_display_stack_exists", () => {
    expect(css).toMatch(/--font-sans:[^;]*"Segoe UI Variable Text"[^;]*"Segoe UI"[^;]*sans-serif/);
    expect(css).toMatch(/--font-display:[^;]*"Segoe UI Variable Display"[^;]*sans-serif/);
    expect(css).toMatch(/--font-display:[^;]*-apple-system[^;]*"SF Pro Display"/);
  });

  test("headings_use_the_display_stack", () => {
    expect(css).toMatch(/h1[^{}]*h2[^{}]*h3[^{}]*\{[^}]*font-family:\s*var\(--font-display\)/);
  });
});
