/* eslint-disable @typescript-eslint/ban-ts-comment */
import { describe, expect, test } from "vitest";
// @ts-ignore module is built by this job
import { inkOn } from "./brand-ink";

function channel(v: number): number {
  const c = v / 255;
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}
function luminance(hex: string): number {
  const h = hex.replace("#", "");
  const [r, g, b] = [0, 2, 4].map((i) => channel(parseInt(h.slice(i, i + 2), 16)));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function ratio(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const WHITE = "#FFFFFF"; // --on-brand-light
const BLACK = "#000000"; // --on-brand-dark

// inkOn may return a hex, a token name or a CSS variable; resolve it to the colour it stands for.
function resolve(ink: unknown): string {
  const v = String(ink).toLowerCase();
  if (/^#[0-9a-f]{6}$/.test(v)) return v.toUpperCase();
  if (v.includes("light") || v.includes("white")) return WHITE;
  if (v.includes("dark") || v.includes("black")) return BLACK;
  throw new Error(`cannot tell which ink "${v}" is`);
}

const fixtureColours = [
  "#1F3A2E", "#E9E2D0", "#C8553D", "#111111", "#F2F2F2", "#2F5D50", "#F4EFE6", "#7B61FF",
  "#8A3B12", "#1E4D6B", "#5B3A8C", "#2E6B3A", "#B8862B", "#9C2E4B", "#4A4A6A",
]; // prettier-ignore
const greyRamp = Array.from({ length: 18 }, (_, i) => {
  const h = Math.min(255, i * 15)
    .toString(16)
    .padStart(2, "0");
  return `#${h}${h}${h}`.toUpperCase();
});

describe("FR-M5 brand ink rule", () => {
  test("inkOn_passes_AA_on_a_grey_ramp_and_every_fixture_brand_colour", () => {
    for (const colour of [...greyRamp, ...fixtureColours, "#FFFFFF", "#000000", "#767676"]) {
      const ink = resolve(inkOn(colour));
      expect([WHITE, BLACK], colour).toContain(ink);
      expect(ratio(ink, colour), `${ink} on ${colour}`).toBeGreaterThanOrEqual(4.5);
    }
  });

  test("inkOn_picks_whichever_ink_has_the_higher_contrast", () => {
    for (const colour of [...greyRamp, ...fixtureColours]) {
      const ink = resolve(inkOn(colour));
      const other = ink === WHITE ? BLACK : WHITE;
      expect(ratio(ink, colour), colour).toBeGreaterThanOrEqual(ratio(other, colour));
    }
  });

  test("inkOn_puts_dark_ink_on_the_gold_agency_colour_and_light_ink_on_the_rest", () => {
    expect(resolve(inkOn("#B8862B"))).toBe(BLACK);
    for (const colour of ["#8A3B12", "#1E4D6B", "#5B3A8C", "#2E6B3A", "#9C2E4B", "#4A4A6A"]) {
      expect(resolve(inkOn(colour)), colour).toBe(WHITE);
    }
    expect(resolve(inkOn("#E9E2D0"))).toBe(BLACK);
    expect(resolve(inkOn("#1F3A2E"))).toBe(WHITE);
  });
});
