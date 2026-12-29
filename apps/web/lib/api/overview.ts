import { addDays, format, parseISO } from "date-fns";
import { change, type Change, type KpiTile } from "@/components/insights/types";
import type { Platform } from "@/components/brand/types";
import { api, ApiError } from "./client";
import type { components } from "./schema";
import { toApi } from "./strategy";

export type OverviewOut = components["schemas"]["OverviewOut"];
export type Window = { from: string; to: string };

// A local date (yyyy-MM-dd) moved by whole days.
export const shift = (date: string, days: number) =>
  format(addDays(parseISO(date), days), "yyyy-MM-dd");

// The n-day window ending with the server's today (its default window's `to` is today + 1), and
// the n days before it. The browser's clock is never read.
export function windows(serverTo: string, n: number): { current: Window; previous: Window } {
  const from = shift(serverTo, -n);
  return { current: { from, to: serverTo }, previous: { from: shift(from, -n), to: from } };
}

// GET …/analytics/overview; without a window the server's 28-day default.
export async function getOverview(
  brandId: string,
  window?: Window,
  only: Platform | "all" = "all",
) {
  const { data, error, response } = await api.GET("/v1/brands/{brand_id}/analytics/overview", {
    params: {
      path: { brand_id: brandId },
      query: { ...window, platform: only === "all" ? undefined : toApi(only) },
    },
  });
  if (!data) throw new ApiError(response.status, error);
  return data;
}

const NONE: Change = { dir: "none", text: "No earlier numbers" };

function tile(
  label: string,
  value: number | null,
  previous: number | null,
  format: KpiTile["format"],
): KpiTile {
  const points = format === "percent";
  return {
    label,
    value,
    format,
    // Nothing now: no line, unless there was nothing before either.
    change: value === null ? (previous === null ? NONE : null) : change(value, previous, points),
  };
}

// The minimal tiles (FR-I2) and what a post and a click cost (FR-L6); `prev` null when the previous window couldn't be read.
export function overviewTiles(cur: OverviewOut, prev: OverviewOut | null): KpiTile[] {
  const pct = (r: number | null | undefined) => (r === null || r === undefined ? null : r * 100);
  // Nothing went out, or nobody clicked: there is nothing to divide by.
  const each = (o: OverviewOut | null, n: "posts_published" | "link_clicks") =>
    o && o[n] > 0 ? o.cost_usd / o[n] : null;
  return [
    tile("Posts published", cur.posts_published, prev?.posts_published ?? null, "count"),
    tile("Reach", cur.reach, prev?.reach ?? null, "count"),
    tile("Engagement rate", pct(cur.engagement_rate), pct(prev?.engagement_rate), "percent"),
    tile("Link clicks", cur.link_clicks, prev?.link_clicks ?? null, "count"),
    tile("Cost per post", each(cur, "posts_published"), each(prev, "posts_published"), "money"),
    tile("Cost per click", each(cur, "link_clicks"), each(prev, "link_clicks"), "money"),
  ];
}
