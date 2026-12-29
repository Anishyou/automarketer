"use client";

import * as React from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { platform, type Platform } from "@/components/brand/types";
import { AnalyticsScreen } from "@/components/insights/analytics-screen";
import type { Period } from "@/components/insights/types";
import { useToast } from "@/components/ui/toast";
import { api, ApiError, retryUnlessFinal } from "@/lib/api/client";
import { getBreakdown, getCsv, getTopPosts, toBest, toTrend } from "@/lib/api/insights";
import { getOverview, overviewTiles, shift, windows } from "@/lib/api/overview";
import { socialAccountsQuery } from "@/lib/api/social-accounts";
import { toView, useBrandHeader } from "@/lib/api/strategy";

// The analytics dashboard on the API (FR-I2, FR-I3, FR-I6): the last 7, 28 or 90 days, of one
// platform or all, against the period before. The server's default window says what today is, so
// the browser clock never matters. What works best always looks at 90 days on all platforms.
export function ApiAnalytics({ brandId }: { brandId: string }) {
  const brand = useBrandHeader(brandId);
  const [period, setPeriod] = React.useState<Period>("28");
  const [only, setOnly] = React.useState<Platform | "all">("all");
  const { show: toast } = useToast();
  const n = Number(period);
  const base = useQuery({
    queryKey: ["overview", brandId],
    retry: retryUnlessFinal,
    queryFn: () => getOverview(brandId),
  });
  // Both windows in one query, so a new period shows the old numbers (dimmed) until all arrive.
  const pair = useQuery({
    queryKey: ["overview", brandId, base.data?.to, n, only],
    enabled: Boolean(base.data),
    retry: retryUnlessFinal,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const w = windows(base.data!.to, n);
      // The 28-day window is the default answer itself.
      const [current, days, posts, previous, before] = await Promise.all([
        n === 28 && only === "all" ? base.data! : getOverview(brandId, w.current, only),
        getBreakdown(brandId, w.current, only),
        getTopPosts(brandId, w.current, only),
        // A previous window that can't be read (422 invalid_range, say) has no earlier numbers.
        getOverview(brandId, w.previous, only).catch(() => null),
        getBreakdown(brandId, w.previous, only).catch(() => null),
      ]);
      return { current, previous, posts, trend: toTrend(days, before) };
    },
  });
  const best = useQuery({
    queryKey: ["best", brandId, base.data?.to],
    enabled: Boolean(base.data),
    retry: retryUnlessFinal,
    queryFn: async () =>
      toBest(await getBreakdown(brandId, windows(base.data!.to, 90).current, "all")),
  });
  const latest = (status: "published" | "exported") => ({
    queryKey: ["posts", brandId, status, 1],
    retry: retryUnlessFinal,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/posts", {
        params: { path: { brand_id: brandId }, query: { status, limit: 1 } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data.items.length > 0;
    },
  });
  const published = useQuery(latest("published"));
  const exported = useQuery(latest("exported"));
  const accounts = useQuery(socialAccountsQuery(brandId)).data?.items ?? [];
  // Accounts that were ever connected: the others have no numbers.
  const platforms = accounts
    .filter((a) => a.status !== "not_connected")
    .map((a) => toView(a.platform));
  const scope = only === "all" ? "" : ` on ${platform(only).short}`;

  const exportCsv = async () => {
    const w = windows(base.data!.to, n).current;
    try {
      const url = URL.createObjectURL(await getCsv(brandId, w, only));
      const link = document.createElement("a");
      link.href = url;
      link.download = `posts-${w.from}-to-${shift(w.to, -1)}.csv`;
      link.click();
      // Not straight away: some browsers read it after the click returned.
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
      toast({
        variant: "success",
        title: "CSV exported",
        description: `Posts from the last ${n} days${scope}, with their numbers.`,
      });
    } catch {
      toast({
        variant: "error",
        title: "Couldn't export the posts",
        description: "Check your connection and try again.",
      });
    }
  };

  // A failed refetch keeps the loaded numbers; only a read with nothing to show is a failure.
  const failed = [base, pair, best].filter((q) => q.isError && !q.data);
  return (
    <AnalyticsScreen
      basePath=""
      brand={brand}
      timezone={base.data?.timezone ?? "UTC"}
      period={period}
      onPeriod={setPeriod}
      caption={`Last ${n} days${scope}`}
      tiles={pair.data ? overviewTiles(pair.data.current, pair.data.previous) : null}
      pending={pair.isPlaceholderData}
      missing={accounts.filter((a) => a.status === "disconnected").map((a) => toView(a.platform))}
      reconnect={`/settings/social-accounts?brand=${encodeURIComponent(brandId)}`}
      // A failed or publishing post can be live too; the overview counts it, so it decides last.
      empty={
        published.data === false && exported.data === false && base.data?.posts_published === 0
      }
      filter={
        platforms.length > 1 ? { value: only, options: platforms, onChange: setOnly } : undefined
      }
      trend={pair.data?.trend}
      best={best.data}
      topPosts={
        pair.data && {
          posts: pair.data.posts,
          none: `No numbers yet for posts from the last ${n} days${scope}.`,
        }
      }
      onExport={base.data && exportCsv}
      onReload={
        failed.length > 0
          ? async () => (await Promise.all(failed.map((q) => q.refetch()))).every((r) => !r.isError)
          : undefined
      }
    />
  );
}
