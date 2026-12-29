/* eslint-disable @typescript-eslint/ban-ts-comment */
import { describe, expect, test } from "vitest";
// @ts-ignore module is built by this job
import * as ReviewModule from "./review";

// The edit form's values: what it opened with, and what it holds now. Hashtags are already split
// (no "#"); date and time are the inputs' values in the brand zone.
type EditValues = {
  version: number;
  platform: string;
  text: string;
  hashtags: string[];
  firstComment: string | null;
  altText: string;
  assetId: string | null;
  slideIds: string[];
  date: string;
  time: string;
  startsAt: string;
};
type Body = { base_version: number; starts_at?: string; variants?: Record<string, unknown>[] };
const { toReviewPost, toPostEdit } = ReviewModule as unknown as {
  toReviewPost: (post: unknown, brand: unknown) => unknown;
  toPostEdit: (opened: EditValues, draft: EditValues, tz: string) => Body;
};

const BRAND = {
  id: "b1",
  name: "Nori Kitchen",
  logo: null,
  colour: "#1F3A2E",
  timezone: "Europe/London",
};
const FLAG = {
  level: "block",
  code: "banned_word",
  message: "Uses a banned word.",
  match: "cheapest",
};
const POST = {
  id: "p1",
  brand_id: "b1",
  slot_id: "s1",
  job_id: null,
  status: "needs_review",
  version: 7,
  pending_job_id: "job-77",
  starts_at: "2026-10-23T17:00:00Z",
  pillar: "Behind the counter",
  idea: "Tonkotsu",
  why_now: "First cold week",
  created_at: "2026-10-14T10:00:00Z",
  comments: [{ author: "Ana", body: "Nice.", created_at: "2026-10-15T10:00:00Z" }],
  variants: [
    {
      id: "v1",
      platform: "gbp",
      text: "Tonkotsu tonight.",
      hashtags: ["ramen", "shoreditch"],
      caption: "Tonkotsu tonight.\n\n#ramen #shoreditch",
      alt_text: "A bowl of ramen",
      first_comment: null,
      link: "https://nori.example",
      language: "en",
      visual_source: "generated",
      asset_id: "a1",
      slide_ids: [],
      ai_generated: true,
      visual_reason: "Made for this post.",
      review_flags: [FLAG],
    },
  ],
};

// Every [key, value] pair in a nested value (array elements under ""), so the view's own key
// names don't matter.
const pairs = (v: unknown, out: [string, unknown][] = []): [string, unknown][] => {
  if (Array.isArray(v))
    v.forEach((x) => {
      out.push(["", x]);
      pairs(x, out);
    });
  else if (v && typeof v === "object")
    for (const [k, x] of Object.entries(v)) {
      out.push([k, x]);
      pairs(x, out);
    }
  return out;
};
const values = (v: unknown) => pairs(v).map(([, x]) => x);
const valuesOf = (v: unknown, key: RegExp) =>
  pairs(v)
    .filter(([k]) => key.test(k))
    .map(([, x]) => x);

const OPENED: EditValues = {
  version: 3,
  platform: "instagram",
  text: "Tonkotsu tonight.",
  hashtags: ["ramen", "shoreditch"],
  firstComment: "Ask for chilli oil.",
  altText: "A bowl of ramen",
  assetId: "a1",
  slideIds: [],
  date: "2026-10-30",
  time: "18:00",
  startsAt: "2026-10-30T18:00:30Z",
};

describe("FR-G1 review mapping", () => {
  test("ac3_to_review_post_maps_gbp_and_keeps_the_review_fields", () => {
    const out = toReviewPost(POST, BRAND);
    const all = values(out);
    expect(all).toContain("google_business");
    expect(all).not.toContain("gbp");
    expect(all).toContain("Tonkotsu tonight.\n\n#ramen #shoreditch");
    expect(all).toContain("Tonkotsu tonight.");
    expect(all).toContainEqual(["ramen", "shoreditch"]);
    expect(all).toContainEqual(expect.objectContaining(FLAG));
    expect(valuesOf(out, /version/i)).toContain(7);
    expect(valuesOf(out, /pending/i)).toContain("job-77");
    expect(valuesOf(out, /^status$/i)).toContain("needs_review");
    expect(valuesOf(out, /^ai_?generated$/i)).toContain(true);
    expect(valuesOf(out, /source/i)).toContain("generated");
    expect(all).toContain("Made for this post.");
  });

  test("ac3_to_post_edit_returns_only_changed_fields", () => {
    expect(toPostEdit(OPENED, { ...OPENED, text: "Ramen from 6pm." }, "Europe/London")).toEqual({
      base_version: 3,
      variants: [{ platform: "instagram", text: "Ramen from 6pm." }],
    });
    expect(
      toPostEdit(OPENED, { ...OPENED, hashtags: ["ramen", "tonight"] }, "Europe/London"),
    ).toEqual({
      base_version: 3,
      variants: [{ platform: "instagram", hashtags: ["ramen", "tonight"] }],
    });
  });

  test("ac3_to_post_edit_omits_starts_at_when_the_inputs_are_unchanged", () => {
    // The stored time has seconds; the inputs show 18:00 and were not touched.
    const body = toPostEdit(OPENED, { ...OPENED, text: "Ramen from 6pm." }, "Europe/London");
    expect(body).not.toHaveProperty("starts_at");
  });

  test("ac3_to_post_edit_converts_the_inputs_in_the_brand_zone", () => {
    const at = (date: string, time: string, tz: string) =>
      toPostEdit({ ...OPENED, date: "2026-10-29", time: "12:00" }, { ...OPENED, date, time }, tz)
        .starts_at;
    expect(at("2026-10-30", "18:00", "Europe/London")).toBe("2026-10-30T18:00:00.000Z");
    expect(at("2026-10-30", "18:00", "Pacific/Auckland")).toBe("2026-10-30T05:00:00.000Z");
    expect(at("2027-03-28", "01:30", "Europe/London")).toBe("2027-03-28T00:30:00.000Z");
    expect(at("2026-10-25", "01:30", "Europe/London")).toBe("2026-10-25T01:30:00.000Z");
  });

  test("ac3_to_post_edit_sends_alt_text_with_every_asset_id", () => {
    const body = toPostEdit(OPENED, { ...OPENED, assetId: "a2" }, "Europe/London");
    expect(body.variants).toEqual([
      { platform: "instagram", asset_id: "a2", alt_text: "A bowl of ramen" },
    ]);
  });

  test("fr_e2_to_post_edit_sends_the_slides_only_when_they_changed", () => {
    const opened = { ...OPENED, slideIds: ["s1", "s2"] };
    const body = (slideIds: string[]) =>
      toPostEdit(opened, { ...opened, slideIds }, "Europe/London").variants;
    expect(body(["s1", "s2"])).toBeUndefined();
    expect(body(["s2", "s1"])).toEqual([{ platform: "instagram", slide_ids: ["s2", "s1"] }]);
    expect(body([])).toEqual([{ platform: "instagram", slide_ids: [] }]);
  });

  test("ac3_to_post_edit_sends_a_whitespace_only_first_comment_as_empty", () => {
    const body = toPostEdit(OPENED, { ...OPENED, firstComment: "   " }, "Europe/London");
    expect(body.variants).toEqual([{ platform: "instagram", first_comment: "" }]);
  });

  test("ac3_to_post_edit_maps_google_business_back_to_gbp", () => {
    const gbp = { ...OPENED, platform: "google_business", hashtags: [], firstComment: null };
    const body = toPostEdit(gbp, { ...gbp, text: "Open late." }, "Europe/London");
    expect(body.variants).toEqual([{ platform: "gbp", text: "Open late." }]);
  });
});

describe("FR-G1 video posts in the review queue", () => {
  const variantOf = (extra: Record<string, unknown>) =>
    (
      toReviewPost({ ...POST, variants: [{ ...POST.variants[0], ...extra }] }, BRAND) as {
        variants: Record<string, unknown>[];
      }
    ).variants[0]!;

  test("ac14_toReviewPost_maps_video_and_the_poster_asset_id", () => {
    const v = variantOf({ video: true, poster_asset_id: "pp1" });
    expect(v.video).toBe(true);
    expect(v.posterAssetId).toBe("pp1");
  });

  test("ac14_an_image_variant_is_not_a_video_and_has_no_poster", () => {
    const v = variantOf({ video: false, poster_asset_id: null });
    expect(v.video).toBe(false);
    expect(v.posterAssetId).toBeNull();
  });
});
