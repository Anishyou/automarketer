import { describe, expect, test } from "vitest";
import type { components } from "./schema";
import { isSafeUrl, toPublish, toResults, type ClicksOut, type MetricsOut } from "./post-detail";

type AttemptsOut = components["schemas"]["AttemptsOut"];
type Item = AttemptsOut["items"][number];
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
});
