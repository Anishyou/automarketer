import { afterEach, describe, expect, test, vi } from "vitest";
import type { components } from "./schema";
import * as detail from "./post-detail";
import { isSafeUrl, toPublish, toResults, type ClicksOut, type MetricsOut } from "./post-detail";

type AttemptsOut = components["schemas"]["AttemptsOut"];
// `unpublished_at` and `unpublishable` come with the regenerated schema (FR-H6).
type Item = AttemptsOut["items"][number] & {
  unpublished_at?: string | null;
  unpublishable?: boolean;
};
// What this job adds to the module and to what `toPublish` returns.
const lib = detail as unknown as {
  allRemoved: (a: AttemptsOut) => boolean;
  unpublish: (postId: string, platform: string) => Promise<{ ok: boolean }>;
};
type Removal = { removable: string[]; removed: { platform: string; at: string }[] };
const publish = (a: AttemptsOut) => toPublish(a, "b1") as ReturnType<typeof toPublish> & Removal;
type Snapshot = NonNullable<MetricsOut["variants"][number]["latest"]>;

const item = (platform: Item["platform"], extra: Partial<Item> = {}): Item => ({
  id: `a-${platform}-${extra.round ?? 1}`,
  platform,
  attempt_no: 1,
  round: 1,
  status: "succeeded",
  idempotency_key: "k",
  remote_id: "r",
  url: `https://${platform}.example/p`,
  export_url: null,
  error: null,
  started_at: "2026-10-22T20:00:00Z",
  finished_at: "2026-10-22T20:01:00Z",
  unpublished_at: null,
  unpublishable: false,
  ...extra,
});
const attempts = (items: Item[], extra: Partial<AttemptsOut> = {}): AttemptsOut => ({
  status: "published",
  scheduled_for: "2026-10-22T20:00:00Z",
  publish_at: "2026-10-22T20:00:00Z",
  published_at: "2026-10-22T20:01:00Z",
  failure_reason: null,
  items,
  ...extra,
});
const snap = (reach: number | null, likes: number | null) =>
  ({
    impressions: null,
    reach,
    likes,
    comments: null,
    shares: null,
    saves: null,
    clicks: null,
    engagements: null,
    engagement_rate: null,
  }) as unknown as Snapshot;
const mv = (platform: string, latest: Snapshot | null, measured = true) => ({
  post_variant_id: `v-${platform}`,
  platform,
  measured,
  published_at: null,
  latest,
  snapshots: latest ? [latest] : [],
});
const metrics = (...variants: ReturnType<typeof mv>[]) =>
  ({ post_id: "p1", variants }) as unknown as MetricsOut;
const clicks = (platforms: { platform: string; links: number; clicks: number }[]) =>
  ({
    post_id: "p1",
    total: platforms.reduce((n, p) => n + p.clicks, 0),
    platforms,
  }) as unknown as ClicksOut;

describe("FR-H6 post detail mapping", () => {
  test("the_when_label_follows_the_post_status", () => {
    const when = (status: AttemptsOut["status"]) => toPublish(attempts([], { status }), "b1").when;
    expect(when("published")).toEqual({ label: "Went out", at: "2026-10-22T20:01:00Z" });
    expect(when("exported").label).toBe("Exported");
    expect(when("failed")).toEqual({ label: "Was due", at: "2026-10-22T20:00:00Z" });
    expect(when("scheduled").label).toBe("Goes out");
    // Round 2: a skipped post (main's new status) was due and never goes out.
    expect(when("skipped" as AttemptsOut["status"])).toEqual({
      label: "Was due",
      at: "2026-10-22T20:00:00Z",
    });
  });

  test("live_and_export_links_are_keyed_on_attempts_and_only_http_urls_pass", () => {
    expect(isSafeUrl("javascript:alert(1)")).toBe(false);
    expect(isSafeUrl("data:text/html,x")).toBe(false);
    expect(isSafeUrl("not a url")).toBe(false);
    expect(isSafeUrl("http://a.example/x")).toBe(true);
    const p = toPublish(
      attempts(
        [
          item("instagram"),
          item("facebook", { url: "javascript:x" }),
          item("gbp", { url: null, remote_id: null, export_url: "https://files.example/x.zip" }),
          item("linkedin", { status: "failed", url: null, error: { code: "x", message: "No." } }),
        ],
        { status: "failed" },
      ),
      "b1",
    );
    expect(p.live).toEqual([{ platform: "instagram", url: "https://instagram.example/p" }]);
    expect(p.unlinked).toEqual(["facebook"]);
    expect(p.takeDown).toEqual(["instagram", "facebook"]);
    expect(p.exports).toEqual([
      { platform: "google_business", url: "https://files.example/x.zip" },
    ]);
    expect(p.failure?.title).toBe("Couldn't publish to LinkedIn");
    expect(p.attempts.map((a) => a.outcome)).toEqual([
      "published",
      "published",
      "exported",
      "failed",
    ]);
  });

  test("badges_rounds_and_the_reconnect_action", () => {
    const p = toPublish(
      attempts(
        [
          item("facebook", { status: "publishing", url: null }),
          item("instagram", { status: "unknown", round: 2, url: null }),
          item("instagram", {
            id: "a-ig-3",
            status: "failed",
            round: 2,
            error: { code: "account_disconnected", message: "Reconnect." },
          }),
        ],
        { status: "failed", failure_reason: "Reconnect." },
      ),
      "b 1",
    );
    expect(p.attempts.map((a) => [a.outcome, a.round])).toEqual([
      ["sending", 1],
      ["unknown", 2],
      ["failed", 2],
    ]);
    expect(p.failure).toEqual({
      title: "Couldn't publish to Instagram",
      description: "Reconnect.",
      reconnect: "/settings/social-accounts?brand=b%201",
    });
  });

  test("results_sum_measured_variants_skip_nulls_and_count_tracked_clicks", () => {
    const r = toResults(
      metrics(mv("instagram", snap(1200, null)), mv("facebook", snap(300, 20)), mv("gbp", null)),
      clicks([
        { platform: "instagram", links: 1, clicks: 3 },
        { platform: "facebook", links: 1, clicks: 2 },
      ]),
    );
    expect(r.tiles).toEqual([
      { label: "Reach", value: 1500 },
      { label: "Likes", value: 20 },
      { label: "Clicks", value: 5 },
    ]);
    expect(r.notes).toEqual([
      "Numbers so far for Instagram and Facebook.",
      "Clicks: Instagram 3, Facebook 2",
    ]);
    const none = toResults(
      metrics(mv("instagram", null), mv("facebook", snap(1, 1), false)),
      clicks([{ platform: "instagram", links: 0, clicks: 0 }]),
    );
    expect(none.tiles).toEqual([]);
    const allNull = toResults(metrics(mv("instagram", snap(null, null))), clicks([]));
    expect(allNull.tiles).toEqual([
      { label: "Reach", value: null },
      { label: "Likes", value: null },
    ]);
  });

  // AC 24
  const REMOVED_AT = "2026-10-23T09:30:00Z";

  test("ac24_removable_removed_and_take_down_are_split_by_what_the_partner_can_remove", () => {
    const p = publish(
      attempts([
        item("facebook", { unpublishable: true }),
        item("instagram"),
        item("gbp", { unpublished_at: REMOVED_AT }),
      ]),
    );
    expect(p.removable).toEqual(["facebook"]);
    expect(p.takeDown).toEqual(["instagram"]);
    expect(p.removed).toEqual([{ platform: "google_business", at: REMOVED_AT }]);
    expect(p.live.map((l) => l.platform)).toEqual(["facebook", "instagram"]); // no link for GBP
    expect(p.unlinked).toEqual([]);
    expect(p.attempts.map((a) => [a.platform, a.outcome])).toEqual([
      ["facebook", "published"],
      ["instagram", "published"],
      ["google_business", "unpublished"],
    ]);
  });

  test("ac24_a_live_facebook_attempt_that_is_not_unpublishable_lands_in_take_down", () => {
    const p = publish(attempts([item("facebook", { unpublishable: false })]));
    expect(p.takeDown).toEqual(["facebook"]);
    expect(p.removable).toEqual([]);
  });

  test("ac24_a_removable_gbp_attempt_is_removable_in_view_ids", () => {
    const p = publish(attempts([item("gbp", { unpublishable: true })]));
    expect(p.removable).toEqual(["google_business"]);
    expect(p.takeDown).toEqual([]);
  });

  test("ac24_an_unpublished_attempt_has_no_link_no_sentence_and_no_take_down_line", () => {
    const p = publish(attempts([item("facebook", { unpublished_at: REMOVED_AT, url: null })]));
    expect(p.live).toEqual([]);
    expect(p.unlinked).toEqual([]);
    expect(p.takeDown).toEqual([]);
    expect(p.removable).toEqual([]);
    expect(p.removed).toEqual([{ platform: "facebook", at: REMOVED_AT }]);
  });

  test("ac24_has_live_variant_and_all_removed_hold_when_the_only_live_attempt_is_unpublished", () => {
    const only = attempts([item("gbp", { unpublished_at: REMOVED_AT })]);
    expect(detail.hasLiveVariant(only)).toBe(true);
    expect(lib.allRemoved(only)).toBe(true);
    const mixed = attempts([item("gbp", { unpublished_at: REMOVED_AT }), item("facebook")]);
    expect(lib.allRemoved(mixed)).toBe(false);
    expect(
      lib.allRemoved(attempts([item("facebook", { status: "failed", remote_id: null })])),
    ).toBe(false);
  });

  describe("ac24_unpublish_call", () => {
    afterEach(() => vi.unstubAllGlobals());

    test("unpublish_posts_the_api_platform_id", async () => {
      const seen: { method: string; url: string; body: unknown }[] = [];
      vi.stubGlobal("fetch", async (input: Request) => {
        seen.push({ method: input.method, url: input.url, body: await input.json() });
        return new Response(
          JSON.stringify({ platform: "gbp", unpublished_at: "2026-10-23T09:30:00Z" }),
          { status: 200, headers: { "content-type": "application/json" } },
        );
      });
      const answer = await lib.unpublish("p1", "google_business");
      expect(answer.ok).toBe(true);
      expect(seen).toHaveLength(1);
      expect(seen[0].method).toBe("POST");
      expect(new URL(seen[0].url).pathname).toBe("/v1/posts/p1/unpublish");
      expect(seen[0].body).toEqual({ platform: "gbp" });
    });

    test("unpublish_answers_the_error_code_and_status_and_a_network_failure_as_status_0", async () => {
      vi.stubGlobal(
        "fetch",
        async () =>
          new Response(JSON.stringify({ error: { code: "publish_busy", message: "Busy." } }), {
            status: 409,
            headers: { "content-type": "application/json" },
          }),
      );
      expect(await lib.unpublish("p1", "facebook")).toMatchObject({
        ok: false,
        status: 409,
        code: "publish_busy",
        message: "Busy.",
      });
      vi.stubGlobal("fetch", async () => {
        throw new TypeError("offline");
      });
      expect(await lib.unpublish("p1", "facebook")).toMatchObject({ ok: false, status: 0 });
    });
  });
});

describe("FR-F1 video on the post page", () => {
  const toDetail = (
    detail as unknown as {
      toDetail: (
        post: unknown,
        photos: Record<string, string | null | undefined>,
        brand: string,
      ) => {
        variants: {
          photo: { src?: string; alt: string } | null;
          slides?: (string | undefined)[];
          video?: { src?: string; poster?: string };
        }[];
      };
    }
  ).toDetail;
  const postOf = (variant: Record<string, unknown>) => ({
    id: "p1",
    brand_id: "b1",
    starts_at: "2026-10-23T17:00:00Z",
    status: "needs_review",
    pillar: "Menu hero",
    variants: [
      {
        platform: "instagram",
        caption: "Tonkotsu tonight.",
        alt_text: "A bowl",
        ai_generated: false,
        asset_id: "v1",
        slide_ids: [],
        video: false,
        poster_asset_id: null,
        ...variant,
      },
    ],
  });
  const MP4 = "https://files.test/v.mp4";
  const JPG = "https://files.test/p.jpg";
  const first = (variant: Record<string, unknown>, photos: Record<string, string | null>) =>
    toDetail(postOf(variant), photos, "Nori").variants[0]!;

  test("fr_e2_a_carousel_carries_its_other_photos", () => {
    const v = first({ asset_id: "a1", slide_ids: ["s1", "s2"] }, { a1: JPG, s1: "/s1.jpg" });
    expect(v.slides).toEqual(["/s1.jpg", undefined]); // the second is still loading
    expect(first({}, { v1: JPG }).slides).toBeUndefined();
  });

  test("ac17_a_video_with_a_poster_gets_both_urls_and_no_photo_src", () => {
    const v = first({ video: true, poster_asset_id: "pp1" }, { v1: MP4, pp1: JPG });
    expect(v.video).toEqual({ src: MP4, poster: JPG });
    expect(v.photo?.src).toBeUndefined();
    expect(v.photo?.alt).toBe("A bowl");
  });

  test("ac17_a_missing_poster_drops_the_poster", () => {
    const v = first({ video: true, poster_asset_id: "pp1" }, { v1: MP4, pp1: null });
    expect(v.video?.src).toBe(MP4);
    expect(v.video?.poster).toBeUndefined();
    expect(v.photo).not.toBeNull();
  });

  test("ac17_a_loading_video_has_a_video_without_src", () => {
    const v = toDetail(postOf({ video: true, poster_asset_id: "pp1" }), { pp1: JPG }, "Nori")
      .variants[0]!;
    expect(v.video).toBeDefined();
    expect(v.video?.src).toBeUndefined();
    expect(v.photo).not.toBeNull();
  });

  test("ac17_a_missing_video_is_no_photo_and_no_video", () => {
    const v = first({ video: true, poster_asset_id: "pp1" }, { v1: null, pp1: JPG });
    expect(v.photo).toBeNull();
    expect(v.video).toBeUndefined();
  });

  test("ac17_an_image_variant_has_no_video", () => {
    const v = first({}, { v1: JPG });
    expect(v.video).toBeUndefined();
    expect(v.photo?.src).toBe(JPG);
  });
});
