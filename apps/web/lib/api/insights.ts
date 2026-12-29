import { format, parseISO } from "date-fns";
import type { Platform } from "@/components/brand/types";
import { change, type Best, type TopPost } from "@/components/insights/types";
import { api, ApiError } from "./client";
import type { Window } from "./overview";
import type { components } from "./schema";
import { FORMATS, toApi, toView } from "./strategy";

export type BreakdownOut = components["schemas"]["BreakdownOut"];
type TopPostOut = components["schemas"]["TopPostOut"];
type ApiPlatform = TopPostOut["platform"];

const query = (window: Window, only: Platform | "all") => ({
  ...window,
  platform: only === "all" ? undefined : (toApi(only) as ApiPlatform),
});

// GET …/analytics/breakdown: the numbers per pillar, format, hour and publish day (FR-I2).
export async function getBreakdown(brandId: string, window: Window, only: Platform | "all") {
  const { data, error, response } = await api.GET("/v1/brands/{brand_id}/analytics/breakdown", {
    params: { path: { brand_id: brandId }, query: query(window, only) },
  });
  if (!data) throw new ApiError(response.status, error);
  return data;
}

// GET …/analytics/top-posts (FR-I3), as the view's.
export async function getTopPosts(brandId: string, window: Window, only: Platform | "all") {
  const { data, error, response } = await api.GET("/v1/brands/{brand_id}/analytics/top-posts", {
    params: { path: { brand_id: brandId }, query: query(window, only) },
  });
  if (!data) throw new ApiError(response.status, error);
  return data.items.map(toTopPost);
}

// GET …/analytics/posts.csv (FR-I6), as the bytes the API sent.
export async function getCsv(brandId: string, window: Window, only: Platform | "all") {
  const { data, error, response } = await api.GET("/v1/brands/{brand_id}/analytics/posts.csv", {
    params: { path: { brand_id: brandId }, query: query(window, only) },
    parseAs: "blob",
  });
  if (!data) throw new ApiError(response.status, error);
  return data as Blob;
}

const percent = (rate: number | null) => (rate === null ? null : Math.round(rate * 1000) / 10);

const toTopPost = (p: TopPostOut): TopPost => ({
  id: `${p.post_id}-${p.platform}`,
  photo: p.image_url === null ? null : { src: p.image_url, alt: p.alt_text },
  caption: p.text,
  platform: toView(p.platform),
  pillar: p.pillar,
  format: FORMATS[p.format],
  publishedAt: p.published_at,
  reach: p.reach,
  engagementRate: percent(p.engagement_rate),
  saves: p.saves,
  clicks: p.link_clicks,
  href: `/posts/${p.post_id}`,
  prompts: { idea: p.idea, image: p.image_prompt },
});

const num = new Intl.NumberFormat("en-GB");
const day = (d: string) => format(parseISO(d), "d MMM");
// 18 → "6pm"
const hour = (h: number) => `${h % 12 || 12}${h < 12 ? "am" : "pm"}`;

// What works best (FR-I2), or that there is too little to say so.
export function toBest(b: BreakdownOut): Best {
  const callout = <T>(
    best: T | null,
    groups: { value: T; engagement_rate: number | null; rated_posts: number }[],
    name: (v: T) => string,
    things: string,
  ) => {
    const g = groups.find((x) => x.value === best);
    return best === null || !g
      ? { value: "Not clear yet", detail: `Needs 3 measured posts each for two ${things}.` }
      : {
          value: name(best),
          detail: `${percent(g.engagement_rate)?.toFixed(1)}% engagement over ${g.rated_posts} posts.`,
        };
  };
  return {
    pillar: callout(b.best_pillar, b.pillars, (v) => v, "pillars"),
    format: callout(b.best_format, b.formats, (v) => FORMATS[v], "formats"),
    time: callout(b.best_hour, b.hours, hour, "times of day"),
  };
}

// The reach of each day's posts, against the same number of days before; undefined when nothing
// in the window has a value yet.
export function toTrend(cur: BreakdownOut, prev: BreakdownOut | null) {
  const known = cur.days.filter((d) => d.reach !== null);
  if (known.length === 0) return undefined;
  const sum = (b: BreakdownOut) => b.days.reduce((s, d) => s + (d.reach ?? 0), 0);
  const best = known.reduce((a, b) => (b.reach! > a.reach! ? b : a));
  const before = prev?.days.some((d) => d.reach !== null) ? prev : null;
  const c = change(sum(cur), before && sum(before));
  const against =
    c.dir === "none"
      ? "with no earlier numbers to compare"
      : c.dir === "same"
        ? `the same as the ${cur.days.length} days before`
        : `${c.text.toLowerCase()} on the ${cur.days.length} days before`;
  return {
    title: "Reach by publish day",
    summary: `Posts from these ${cur.days.length} days reached ${num.format(sum(cur))} people so far, ${against}. The best day was ${day(best.date)}, with ${num.format(best.reach!)}.`,
    current: cur.days.map((d) => ({ label: day(d.date), value: d.reach ?? 0 })),
    previous: before ? before.days.map((d) => d.reach ?? 0) : [],
  };
}
