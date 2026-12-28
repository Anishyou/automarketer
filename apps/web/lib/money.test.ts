import { expect, test } from "vitest";
import { usd } from "./money";

test("fr_l6_a_cost_under_a_cent_is_not_shown_as_nothing", () => {
  expect([0, 0.0042, 0.01, 0.125, 12].map(usd)).toEqual([
    "$0.00",
    "under $0.01",
    "$0.01",
    "$0.13",
    "$12.00",
  ]);
});
