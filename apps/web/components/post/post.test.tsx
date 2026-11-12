import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";
import { checkEdit, openEdit, parseTags } from "./edit-form";
import { PlatformPreview } from "./platform-preview";
import type { ReviewPost, ReviewVariant } from "./types";

afterEach(cleanup);

const brand = { name: "Nori Kitchen", logo: null, colour: null, timezone: "Europe/London" };
const preview = (id: "instagram" | "facebook", photo: { src: string; alt: string } | null) =>
  render(
    <PlatformPreview
      id={id}
      brand={brand}
      handle="Nori Kitchen"
      at="2026-10-23T17:00:00Z"
      photo={photo}
      text={"x".repeat(300)}
    />,
  );

const variant: ReviewVariant = {
  platform: "instagram",
  text: "Tonkotsu tonight.",
  hashtags: ["ramen"],
  caption: "Tonkotsu tonight.\n\n#ramen",
  altText: "A bowl of ramen",
  firstComment: null,
  assetId: "a1",
  visualSource: "uploaded",
  aiGenerated: false,
  visualReason: "Your own photo.",
  flags: [],
};
const post: ReviewPost = {
  id: "p1",
  brand: { id: "b1", ...brand },
  status: "needs_review",
  version: 1,
  pendingJobId: null,
  startsAt: "2026-10-23T17:00:00Z",
  pillar: "Behind the counter",
  whyNow: "Friday night.",
  variants: [variant],
};
const now = Date.parse("2026-10-20T12:00:00Z");

describe("PlatformPreview", () => {
  test("ac5_instagram_crops_4_5_and_facebook_square_as_they_post", () => {
    preview("instagram", { src: "/a.jpg", alt: "Ramen" });
    expect(screen.getByRole("img", { name: "Ramen" })).toHaveClass("aspect-[4/5]");
    cleanup();
    preview("facebook", { src: "/a.jpg", alt: "Ramen" });
    expect(screen.getByRole("img", { name: "Ramen" })).toHaveClass("aspect-square");
    cleanup();
    preview("facebook", null);
    expect(screen.getByText("No photo").parentElement).toHaveClass("aspect-square");
  });

  test("ac5_more_stays_as_less_with_aria_expanded_so_focus_is_kept", () => {
    preview("instagram", null);
    const fig = screen.getByRole("figure", { name: "Instagram preview" });
    const more = within(fig).getByRole("button", { name: "more" });
    more.focus();
    fireEvent.click(more);
    const less = within(fig).getByRole("button", { name: "less" });
    expect(less).toBe(more);
    expect(less).toHaveAttribute("aria-expanded", "true");
    expect(document.activeElement).toBe(less);
    expect(fig.textContent).toContain("x".repeat(300));
    fireEvent.click(less);
    expect(within(fig).getByRole("button", { name: "more" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
  });
});

describe("edit checks mirror the API", () => {
  test("ac17_hashtags_are_nfkc_normalised_before_they_split", () => {
    expect(parseTags("＃ラーメン，＃寿司")).toEqual(["ラーメン", "寿司"]);
  });

  test("ac17_hashtag_repeats_are_compared_casefolded", () => {
    const e = { ...openEdit(post, variant), tags: "#straße #strasse" };
    expect(checkEdit(e, brand.timezone, now).hashtags).toBe("Use each hashtag once.");
    const ok = { ...openEdit(post, variant), tags: "#ramen #tonkotsu" };
    expect(checkEdit(ok, brand.timezone, now).hashtags).toBeUndefined();
  });
});
