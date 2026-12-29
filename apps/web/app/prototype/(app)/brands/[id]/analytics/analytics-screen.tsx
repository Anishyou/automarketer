"use client";

import * as React from "react";
import { format, parseISO } from "date-fns";
import { platform, type Platform } from "@/components/brand/types";
import { AnalyticsScreen } from "@/components/insights/analytics-screen";
import {
  change,
  type Analytics,
  type DailyMetric,
  type KpiTile,
  type Period,
} from "@/components/insights/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { useToast } from "@/components/ui/toast";
import type { HeaderBrand } from "../brand-header";

type Show = "normal" | "empty" | "partial";
const shows: { value: Show; label: string }[] = [
  { value: "normal", label: "With numbers" },
  { value: "empty", label: "No data yet" },
  { value: "partial", label: "A platform not connected" },
];

const num = new Intl.NumberFormat("en-GB");
const day = (d: string) => format(parseISO(d), "d MMM");
const sum = (rows: DailyMetric[], k: "reach" | "engagements" | "clicks" | "followers") =>
  rows.reduce((s, r) => s + r[k], 0);
const rate = (rows: DailyMetric[]) => {
  const reach = sum(rows, "reach");
  return reach ? (sum(rows, "engagements") / reach) * 100 : 0;
};
const names = (ps: Platform[]) => ps.map((p) => platform(p).short).join(" and ");

export function PrototypeAnalytics({
  brand,
  timezone,
  data,
}: {
  brand: HeaderBrand;
  timezone: string;
  data: Analytics | null;
}) {
  const { show: toast } = useToast();
  const [show, setShow] = React.useState<Show>("normal");
  const [period, setPeriod] = React.useState<Period>("28");
  const [only, setOnly] = React.useState<Platform | "all">("all");
  const n = Number(period);

  // A platform not connected: the brand's own gaps, or (if it has none) its last platform drops.
  const missing =
    data && show === "partial" && data.notConnected.length === 0 && data.connected.length > 1
      ? [data.connected.at(-1)!]
      : (data?.notConnected ?? []);
  const connected = data?.connected.filter((p) => !missing.includes(p)) ?? [];
  const filter = only === "all" || connected.includes(only) ? only : "all";
  const shown = (p: Platform) => connected.includes(p) && (filter === "all" || p === filter);

  const pill = (
    <PrototypeStates hint="See the numbers, the first week before any arrive, or a platform that isn't connected.">
      <PrototypeShow value={show} options={shows} onChange={setShow} />
    </PrototypeStates>
  );
  const common = {
    basePath: "/prototype",
    brand,
    timezone,
    period,
    onPeriod: setPeriod,
    reconnect: "/prototype/settings/social-accounts",
  };
  if (!data || show === "empty")
    return (
      <>
        <AnalyticsScreen {...common} caption="" tiles={[]} empty />
        {pill}
      </>
    );

  const rows = data.daily.filter((r) => shown(r.platform));
  const dates = [...new Set(rows.map((r) => r.date))].sort();
  const curDates = dates.slice(-n);
  const prevDates = dates.slice(-2 * n, -n);
  const cur = rows.filter((r) => curDates.includes(r.date));
  const prev = rows.filter((r) => prevDates.includes(r.date));
  const hasPrev = prev.length > 0;
  const perDay = (ds: string[], rs: DailyMetric[]) =>
    ds.map((d) =>
      sum(
        rs.filter((r) => r.date === d),
        "reach",
      ),
    );

  const kpis: KpiTile[] = [
    { label: "Reach", key: "reach" as const },
    { label: "Engagement rate", key: null },
    { label: "Link clicks", key: "clicks" as const },
    { label: "Followers gained", key: "followers" as const },
  ].map((k) => ({
    label: k.label,
    value: k.key ? sum(cur, k.key) : rate(cur),
    format: k.key ? "count" : "percent",
    change: k.key
      ? change(sum(cur, k.key), hasPrev ? sum(prev, k.key) : null)
      : change(rate(cur), hasPrev ? rate(prev) : null, true),
  }));

  const curReach = perDay(curDates, cur);
  const prevReach = perDay(prevDates, prev);
  const peak = curDates[curReach.indexOf(Math.max(...curReach))];
  const since = curDates[0];
  const posts = data.topPosts
    .filter((p) => shown(p.platform) && p.publishedAt.slice(0, 10) >= since)
    .sort((a, b) => (b.reach ?? 0) - (a.reach ?? 0));
  const scope = filter === "all" ? names(connected) : platform(filter).short;
  const reachChange = kpis[0].change!;
  const summary = `${num.format(kpis[0].value!)} people reached over ${curDates.length} days, ${
    reachChange.dir === "none"
      ? "with no earlier numbers to compare"
      : reachChange.text.toLowerCase()
  }${reachChange.dir === "none" || reachChange.dir === "same" ? "" : ` on the ${n} days before`}. Busiest day ${day(peak)}, with ${num.format(Math.max(...curReach))}.`;

  return (
    <>
      <AnalyticsScreen
        {...common}
        caption={`Last ${n} days on ${scope}`}
        tiles={kpis}
        missing={missing}
        filter={{ value: filter, options: connected, onChange: setOnly }}
        trend={{
          title: "People reached per day",
          summary,
          current: curDates.map((d, i) => ({ label: day(d), value: curReach[i] })),
          previous: prevReach.length === curReach.length ? prevReach : [],
        }}
        best={data.best}
        topPosts={{ posts, none: `No posts went out on ${scope} in the last ${n} days.` }}
        onExport={() =>
          toast({
            title: "CSV exported",
            description: `${brand.id}-last-${n}-days.csv has ${posts.length} ${
              posts.length === 1 ? "post" : "posts"
            } and the daily numbers.`,
            variant: "success",
          })
        }
      />
      {pill}
    </>
  );
}
