/* eslint-disable @typescript-eslint/ban-ts-comment */
import { describe, expect, test } from "vitest";
// @ts-ignore module is built by this job
import * as BrandsModule from "./brands";

type Item = {
  id: string;
  website_url: string | null;
  timezone: string;
  name: string | null;
  vertical: string | null;
  colour: string | null;
  next_post: { starts_at: string; platform: string } | null;
  needs_review: number;
  accounts: string[];
  covers: string[];
};
type Mapped = {
  id: string;
  workspaceId: string;
  settingUp: boolean;
  name: string;
  vertical: string;
  timezone: string;
  logo: string | null;
  colour: string | null;
  covers: { src: string; alt: string }[];
  nextPost: { at: string; platform: string } | null;
  needsReview: number;
  accounts: { platform: string; status: string }[];
};
const { toBrand } = BrandsModule as unknown as {
  toBrand: (item: Item, workspaceId: string) => Mapped;
};

const ITEM: Item = {
  id: "b1",
  website_url: "https://www.example.com/",
  timezone: "Europe/London",
  name: "Nori Kitchen",
  vertical: "restaurant",
  colour: "#1F3A2E",
  next_post: { starts_at: "2026-10-24T17:30:00Z", platform: "gbp" },
  needs_review: 2,
  accounts: ["instagram", "gbp"],
  covers: ["https://files.example/a.jpg?sig=1", "https://files.example/b.jpg?sig=2"],
};

describe("FR-M1 toBrand", () => {
  test("ac22_maps_a_profiled_item_to_the_card_brand", () => {
    expect(toBrand(ITEM, "w1")).toMatchObject({
      id: "b1",
      workspaceId: "w1",
      settingUp: false,
      name: "Nori Kitchen",
      vertical: "restaurant",
      timezone: "Europe/London",
      colour: "#1F3A2E",
      needsReview: 2,
    });
  });

  test("ac22_maps_gbp_to_google_business", () => {
    const brand = toBrand(ITEM, "w1");
    expect(brand.nextPost).toEqual({ at: "2026-10-24T17:30:00Z", platform: "google_business" });
    expect(brand.accounts.map((a) => a.platform)).toEqual(["instagram", "google_business"]);
  });

  test("ac22_logo_is_null_covers_have_empty_alt_and_accounts_are_connected", () => {
    const brand = toBrand(ITEM, "w1");
    expect(brand.logo).toBeNull();
    expect(brand.covers).toEqual([
      { src: "https://files.example/a.jpg?sig=1", alt: "" },
      { src: "https://files.example/b.jpg?sig=2", alt: "" },
    ]);
    expect(brand.accounts.every((a) => a.status === "connected")).toBe(true);
  });

  test("ac22_a_null_next_post_stays_null", () => {
    expect(toBrand({ ...ITEM, next_post: null }, "w1").nextPost).toBeNull();
  });

  test("ac22_a_brand_without_a_name_is_setting_up_and_shows_its_host", () => {
    const brand = toBrand({ ...ITEM, name: null, vertical: null, colour: null, covers: [] }, "w1");
    expect(brand.settingUp).toBe(true);
    expect(brand.name).toBe("www.example.com");
    expect(brand.vertical).toBe("");
    expect(brand.colour).toBeNull();
  });

  test("ac22_a_manual_brand_without_a_name_or_website_is_called_new_brand", () => {
    const brand = toBrand({ ...ITEM, name: null, vertical: null, website_url: null }, "w1");
    expect(brand.settingUp).toBe(true);
    expect(brand.name).toBe("New brand");
  });
});
