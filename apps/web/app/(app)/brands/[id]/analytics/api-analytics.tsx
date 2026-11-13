"use client";

import * as React from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AnalyticsScreen } from "@/components/insights/analytics-screen";
import type { Period } from "@/components/insights/types";
import { api, ApiError } from "@/lib/api/client";
import { getOverview, overviewTiles, windows } from "@/lib/api/overview";
import { toView, useBrandHeader } from "@/lib/api/strategy";

// A 4xx answer (422 invalid_range included) is final; only failures and 5xx are retried.
const retry = (n: number, e: Error) => !(e instanceof ApiError && e.status < 500) && n < 3;

// The minimal overview on the API (FR-I2): four tiles for the last 7, 28 or 90 days against the
// period before. The server's default window says what today is, so the browser clock never
// matters; no trend, best, top posts, filter or export yet (V1-21, V1-23).
export function ApiAnalytics({ brandId }: { brandId: string }) {
  const brand = useBrandHeader(brandId);
  const [period, setPeriod] = React.useState<Period>("28");
  const n = Number(period);
  const base = useQuery({
    queryKey: ["overview", brandId],
    retry,
    queryFn: () => getOverview(brandId),
  });
  // Both windows in one query, so a new period shows the old pair (dimmed) until both arrive.
  const pair = useQuery({
    queryKey: ["overview", brandId, base.data?.to, n],
    enabled: Boolean(base.data),
    retry,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const w = windows(base.data!.to, n);
      // The 28-day window is the default answer itself.
      const [current, previous] = await Promise.all([
        n === 28 ? base.data! : getOverview(brandId, w.current),
        // A previous window that can't be read (422 invalid_range, say) has no earlier numbers.
        getOverview(brandId, w.previous).catch(() => null),
      ]);
      return { current, previous };
    },
  });
  const latest = (status: "published" | "exported") => ({
    queryKey: ["posts", brandId, status, 1],
    retry,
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
  const accounts = useQuery({
    queryKey: ["social-accounts", brandId],
    retry,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/social-accounts", {
        params: { path: { brand_id: brandId } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });

  // A failed refetch keeps the loaded tiles; only a read with nothing to show is a failure.
  const failed = [base, pair].filter((q) => q.isError && !q.data);
  return (
    <AnalyticsScreen
      basePath=""
      brand={brand}
      timezone={base.data?.timezone ?? "UTC"}
      period={period}
      onPeriod={setPeriod}
      caption={`Last ${n} days`}
      tiles={pair.data ? overviewTiles(pair.data.current, pair.data.previous) : null}
      pending={pair.isPlaceholderData}
      missing={(accounts.data?.items ?? [])
        .filter((a) => a.status === "disconnected")
        .map((a) => toView(a.platform))}
      reconnect={`/settings/social-accounts?brand=${encodeURIComponent(brandId)}`}
      // A failed or publishing post can be live too; the overview counts it, so it decides last.
      empty={
        published.data === false && exported.data === false && base.data?.posts_published === 0
      }
      onReload={
        failed.length > 0
          ? async () => (await Promise.all(failed.map((q) => q.refetch()))).every((r) => !r.isError)
          : undefined
      }
    />
  );
}
