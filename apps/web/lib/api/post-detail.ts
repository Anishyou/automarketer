import type { Client } from "openapi-fetch";
import { platform, type Platform } from "@/components/brand/types";
import {
  reviewStatusLabel,
  reviewStatusVariant,
  type Answer,
  type AttemptOutcome,
  type PostDetailView,
  type PublishView,
  type ResultTile,
  type ResultsView,
} from "@/components/post/types";
import { api, ApiError } from "./client";
import type { components } from "./schema";
import { toView } from "./strategy";

type PostOut = components["schemas"]["PostOut"];
type AttemptsOut = components["schemas"]["AttemptsOut"];
type AttemptOut = AttemptsOut["items"][number];
export type ClicksOut = components["schemas"]["PostClicksOut"];
type PublishNowOut = components["schemas"]["PublishNowOut"];

// shortcut: job 034's metrics route is not in schema.d.ts yet; these types follow its spec.
// Use components["schemas"]["PostMetricsOut"] once 034 merges and `pnpm gen:api` runs.
type Snapshot = Record<
  | "impressions"
  | "reach"
  | "likes"
  | "comments"
  | "shares"
  | "saves"
  | "clicks"
  | "engagements"
  | "engagement_rate",
  number | null
>;
export type MetricsOut = {
  post_id: string;
  variants: {
    post_variant_id: string;
    platform: string;
    measured: boolean;
    published_at: string | null;
    latest: Snapshot | null;
    snapshots: Snapshot[];
  }[];
};
type Json<T> = { content: { "application/json": T } };
type Pending = {
  "/v1/posts/{post_id}/metrics": {
    get: {
      parameters: { path: { post_id: string } };
      responses: { 200: Json<MetricsOut> };
    };
  };
};
const pending = api as unknown as Client<Pending>;

const names = (ids: Platform[]) => ids.map((id) => platform(id).short).join(" and ");
const unique = <T>(xs: T[]) => [...new Set(xs)];
const path = (postId: string) => ({ params: { path: { post_id: postId } } });

// Only http(s) links leave the page (never javascript: or data:).
export const isSafeUrl = (url: string | null): url is string => {
  try {
    return url !== null && ["http:", "https:"].includes(new URL(url).protocol);
  } catch {
    return false;
  }
};

export async function getPost(postId: string) {
  const { data, error, response } = await api.GET("/v1/posts/{post_id}", path(postId));
  if (!data) throw new ApiError(response.status, error);
  return data;
}

export async function getAttempts(postId: string) {
  const { data, error, response } = await api.GET("/v1/posts/{post_id}/attempts", path(postId));
  if (!data) throw new ApiError(response.status, error);
  return data;
}

export async function getMetrics(postId: string) {
  const { data, error, response } = await pending.GET("/v1/posts/{post_id}/metrics", path(postId));
  if (!data) throw new ApiError(response.status, error);
  return data;
}

export async function getClicks(postId: string) {
  const { data, error, response } = await api.GET("/v1/posts/{post_id}/clicks", path(postId));
  if (!data) throw new ApiError(response.status, error);
  return data;
}

// POST …/publish-now (FR-H6): Retry, and with `confirm` the send after an unknown outcome.
export async function publishNow(postId: string, confirm: boolean): Promise<Answer<PublishNowOut>> {
  try {
    const { data, error, response } = await api.POST("/v1/posts/{post_id}/publish-now", {
      ...path(postId),
      // `{}` as the API defaults it; the generated type marks the defaulted field required.
      body: (confirm ? { confirm_unknown: true } : {}) as components["schemas"]["PublishNowIn"],
    });
    if (data) return { ok: true, value: data };
    const e = (error as { error?: { code?: string; message?: string; details?: unknown } })?.error;
    return {
      ok: false,
      status: response.status,
      code: e?.code,
      message: e?.message,
      details: e?.details,
    };
  } catch {
    return { ok: false, status: 0 };
  }
}

// The platforms an `outcome_unknown` answer names, as view ids.
export const unknownPlatforms = (details: unknown): Platform[] =>
  ((details as { platforms?: string[] } | null)?.platforms ?? []).map(toView);

// The post as the screen shows it. `photos`: signed URL per asset id, null when it is gone.
export function toDetail(
  post: PostOut,
  photos: Record<string, string | null | undefined>,
  brandName: string,
): PostDetailView {
  return {
    id: post.id,
    brandId: post.brand_id,
    startsAt: post.starts_at,
    status: post.status,
    badge: { label: reviewStatusLabel[post.status], variant: reviewStatusVariant[post.status] },
    caption: post.pillar,
    variants: post.variants.map((v) => {
      const src = v.asset_id ? photos[v.asset_id] : null;
      return {
        platform: toView(v.platform),
        caption: v.caption,
        photo: src === null ? null : { src, alt: v.alt_text },
        ai: v.ai_generated,
        handle: brandName,
      };
    }),
  };
}

const live = (a: AttemptOut) => a.status === "succeeded" && !a.export_url;

const outcome = (a: AttemptOut): AttemptOutcome =>
  a.status === "succeeded"
    ? a.export_url
      ? "exported"
      : "published"
    : a.status === "publishing"
      ? "sending"
      : a.status;

// Results need a live variant on its platform: a succeeded attempt with a remote id, no export.
export const hasLiveVariant = (a: AttemptsOut) => a.items.some((i) => live(i) && i.remote_id);

// Everything keyed on the attempts, not on the post status: a failed or exported post can
// have a live variant.
export function toPublish(a: AttemptsOut, brandId: string): PublishView {
  const at = a.publish_at ?? a.scheduled_for;
  const when: PublishView["when"] =
    a.status === "published"
      ? { label: "Went out", at: a.published_at ?? at }
      : a.status === "exported"
        ? { label: "Exported", at: a.published_at ?? at }
        : a.status === "failed"
          ? { label: "Was due", at: a.scheduled_for }
          : { label: "Goes out", at };
  const lastFail = a.items.filter((i) => i.status === "failed" || i.status === "unknown").at(-1);
  return {
    when,
    live: a.items
      .filter((i) => live(i) && isSafeUrl(i.url))
      .map((i) => ({ platform: toView(i.platform), url: i.url! })),
    unlinked: unique(
      a.items.filter((i) => live(i) && !isSafeUrl(i.url)).map((i) => toView(i.platform)),
    ),
    takeDown: unique(a.items.filter(live).map((i) => toView(i.platform))),
    exports: a.items
      .filter((i) => i.status === "succeeded" && i.export_url)
      .map((i) => ({ platform: toView(i.platform), url: i.export_url! })),
    failure:
      a.status === "failed"
        ? {
            title: lastFail
              ? `Couldn't publish to ${platform(toView(lastFail.platform)).short}`
              : "Couldn't publish",
            description: a.failure_reason ?? "",
            reconnect:
              lastFail?.error?.code === "account_disconnected"
                ? `/settings/social-accounts?brand=${encodeURIComponent(brandId)}`
                : null,
          }
        : null,
    attempts: a.items.map((i) => ({
      id: i.id,
      platform: toView(i.platform),
      at: i.started_at,
      round: i.round,
      outcome: outcome(i),
      message: i.error?.message ?? null,
    })),
  };
}

const sum = (xs: (number | null)[]) => {
  const known = xs.filter((x): x is number => x !== null);
  return known.length ? known.reduce((n, x) => n + x, 0) : null;
};

// The Results tiles (FR-I3, FR-I7). Reach and Likes add up the measured variants' latest
// snapshots; Clicks is the short-link total once any platform has a tracked link.
export function toResults(m: MetricsOut, c: ClicksOut): Extract<ResultsView, { state: "ready" }> {
  const measured = m.variants.filter((v) => v.measured);
  const counted = measured.filter((v) => v.latest);
  const tracked = c.platforms.filter((p) => p.links > 0);
  const tiles: ResultTile[] = [];
  const notes: string[] = [];
  if (counted.length > 0) {
    tiles.push({ label: "Reach", value: sum(counted.map((v) => v.latest!.reach)) });
    tiles.push({ label: "Likes", value: sum(counted.map((v) => v.latest!.likes)) });
    if (counted.length < measured.length)
      notes.push(`Numbers so far for ${names(counted.map((v) => toView(v.platform)))}.`);
  }
  if (tracked.length > 0) tiles.push({ label: "Clicks", value: c.total });
  if (tracked.length > 1)
    notes.push(
      `Clicks: ${tracked
        .map((p) => `${platform(toView(p.platform)).short} ${p.clicks.toLocaleString("en-GB")}`)
        .join(", ")}`,
    );
  return { state: "ready", tiles, notes };
}
