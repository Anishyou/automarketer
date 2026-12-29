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
  slideIds: [],
  video: false,
  posterAssetId: null,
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
  autoApproveAt: null,
  startsAt: "2026-10-23T17:00:00Z",
  pillar: "Behind the counter",
  whyNow: "Friday night.",
  comments: [],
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

describe("FR-E2 a carousel in the platform preview", () => {
  const carousel = (slides: (string | undefined)[]) => (
    <PlatformPreview
      id="instagram"
      brand={brand}
      handle="Nori Kitchen"
      at="2026-10-23T17:00:00Z"
      photo={{ src: "/a.jpg", alt: "Ramen" }}
      slides={slides}
      text="Tonkotsu tonight."
    />
  );

  test("fr_e2_the_photos_are_stepped_through_and_wrap_around", () => {
    render(carousel(["/b.jpg", "/c.jpg"]));
    const group = screen.getByRole("group", { name: "Carousel of 3 photos" });
    const shown = () => within(group).getByRole("img").getAttribute("src");
    expect(shown()).toBe("/a.jpg");
    expect(within(group).getByRole("img", { name: "Ramen" })).toBeInTheDocument();
    fireEvent.click(within(group).getByRole("button", { name: "Next photo" }));
    expect(shown()).toBe("/b.jpg");
    expect(within(group).getByRole("status")).toHaveTextContent("2 of 3");
    fireEvent.click(within(group).getByRole("button", { name: "Next photo" }));
    fireEvent.click(within(group).getByRole("button", { name: "Next photo" }));
    expect(shown()).toBe("/a.jpg");
    fireEvent.click(within(group).getByRole("button", { name: "Previous photo" }));
    expect(shown()).toBe("/c.jpg");
  });

  test("fr_e2_a_photo_taken_out_while_it_shows_leaves_the_last_one", () => {
    const { rerender } = render(carousel(["/b.jpg", "/c.jpg"]));
    fireEvent.click(screen.getByRole("button", { name: "Previous photo" }));
    rerender(carousel(["/b.jpg"]));
    expect(screen.getByRole("img")).toHaveAttribute("src", "/b.jpg");
    rerender(carousel([]));
    expect(screen.queryByRole("group")).toBeNull();
    expect(screen.getByRole("img", { name: "Ramen" })).toHaveAttribute("src", "/a.jpg");
  });
});

// `video` is not on PlatformPreview's props yet: it goes in through a spread.
type Clip = { src?: string; poster?: string };
const clipped = (
  id: "instagram" | "facebook" | "linkedin" | "google_business",
  photo: { src?: string; alt: string } | null,
  video: Clip,
) =>
  render(
    <PlatformPreview
      id={id}
      brand={brand}
      handle="Nori Kitchen"
      at="2026-10-23T17:00:00Z"
      photo={photo}
      text="Tonkotsu tonight."
      {...({ video } as object)}
    />,
  );
const theVideo = () => document.querySelector("video");

describe("FR-F1 video in the platform preview", () => {
  test("ac13_a_video_plays_muted_with_controls_poster_and_the_alt_as_its_label", () => {
    clipped("instagram", { alt: "A bowl" }, { src: "/v.mp4", poster: "/p.jpg" });
    const fig = screen.getByRole("figure", { name: "Instagram preview" });
    expect(fig.querySelectorAll("video")).toHaveLength(1);
    const video = within(fig).getByLabelText("A bowl") as HTMLVideoElement;
    expect(video.tagName).toBe("VIDEO");
    expect(video).toHaveAttribute("src", "/v.mp4");
    expect(video).toHaveAttribute("poster", "/p.jpg");
    expect(video.muted).toBe(true);
    expect(video.controls).toBe(true);
    expect(video.playsInline).toBe(true);
    expect(video).toHaveAttribute("preload", "metadata");
    expect(video).toHaveClass("max-h-[60svh]", "object-contain", "w-full", "bg-muted");
    expect(fig.querySelector('img[src="/v.mp4"]')).toBeNull();
  });

  test("ac13_the_box_has_the_rendered_aspect_of_the_platform", () => {
    const aspects = {
      instagram: "aspect-[9/16]",
      facebook: "aspect-square",
      linkedin: "aspect-square",
      google_business: "aspect-video",
    } as const;
    for (const [id, aspect] of Object.entries(aspects)) {
      clipped(id as keyof typeof aspects, { alt: "A bowl" }, { src: "/v.mp4" });
      expect(theVideo()).toHaveClass(aspect);
      cleanup();
    }
  });

  test("ac13_an_empty_alt_labels_the_video_Video", () => {
    clipped("facebook", { alt: "" }, { src: "/v.mp4" });
    expect(screen.getByLabelText("Video").tagName).toBe("VIDEO");
  });

  test("ac13_the_photo_src_never_reaches_an_img_in_video_mode", () => {
    clipped("instagram", { src: "/v.mp4", alt: "A bowl" }, { src: "/v.mp4" });
    expect(theVideo()).not.toBeNull();
    expect(screen.queryByRole("img")).toBeNull();
    expect(document.querySelector("img")).toBeNull();
  });

  test("ac13_no_poster_means_no_poster_attribute", () => {
    clipped("instagram", { alt: "A bowl" }, { src: "/v.mp4" });
    expect(theVideo()).not.toHaveAttribute("poster");
  });

  test("ac13_loading_is_an_empty_box_with_the_video_aspect_and_no_video", () => {
    const box = (aspect: string) =>
      Array.from(document.querySelectorAll("figure div")).find(
        (d) => d.classList.contains("bg-muted") && d.classList.contains(aspect),
      );
    clipped("instagram", { alt: "A bowl" }, {});
    expect(theVideo()).toBeNull();
    expect(box("aspect-[9/16]")?.childElementCount).toBe(0);
    cleanup();
    clipped("google_business", { alt: "A bowl" }, {});
    expect(theVideo()).toBeNull();
    expect(box("aspect-video")?.childElementCount).toBe(0);
  });

  test("ac13_no_photo_wins_over_video", () => {
    clipped("facebook", null, { src: "/v.mp4", poster: "/p.jpg" });
    expect(screen.getByText("No photo")).toBeVisible();
    expect(theVideo()).toBeNull();
  });

  test("ac13_an_error_event_shows_the_could_not_load_block_and_a_new_src_resets_it", () => {
    const view = clipped("instagram", { alt: "A bowl" }, { src: "/v.mp4" });
    fireEvent.error(theVideo()!);
    expect(theVideo()).toBeNull();
    const message = screen.getByText("Couldn't load the video");
    expect(message).toHaveClass("text-caption");
    const box = message.parentElement!;
    expect(box).toHaveClass(
      "flex",
      "flex-col",
      "items-center",
      "justify-center",
      "gap-2",
      "bg-muted",
      "text-muted-foreground",
      "aspect-[9/16]",
    );
    expect(box.querySelector("svg.lucide-film")).toHaveAttribute("aria-hidden", "true");
    view.rerender(
      <PlatformPreview
        id="instagram"
        brand={brand}
        handle="Nori Kitchen"
        at="2026-10-23T17:00:00Z"
        photo={{ alt: "A bowl" }}
        text="Tonkotsu tonight."
        {...({ video: { src: "/w.mp4" } } as object)}
      />,
    );
    expect(theVideo()).toHaveAttribute("src", "/w.mp4");
    expect(screen.queryByText("Couldn't load the video")).toBeNull();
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
