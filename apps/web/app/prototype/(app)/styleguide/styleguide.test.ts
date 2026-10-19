import { expect, test } from "vitest";
import { fullHex } from "./styleguide";

test("ac6_swatch_values_show_the_full_hex_the_minifier_shortened", () => {
  expect(fullHex(" #000")).toBe("#000000");
  expect(fullHex("#0009")).toBe("#00000099");
  expect(fullHex("#f5f5f7")).toBe("#F5F5F7");
  expect(fullHex("")).toBe("");
});
