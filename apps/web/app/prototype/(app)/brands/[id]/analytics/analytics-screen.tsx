"use client";

import * as React from "react";
import Link from "next/link";
import { format, parseISO } from "date-fns";
import { formatInTimeZone } from "date-fns-tz";
import { ArrowDownRight, ArrowUpRight, Download, Minus } from "lucide-react";
import { platform, type Platform } from "@/components/brand/types";
import type { Analytics, DailyMetric } from "@/components/insights/types";
import { TrendChart } from "@/components/insights/trend-chart";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useToast } from "@/components/ui/toast";
import { BrandHeader, BrandTitle, type HeaderBrand } from "../brand-header";

type Show = "normal" | "empty" | "partial";
const shows: { value: Show; label: string }[] = [
  { value: "normal", label: "With numbers" },
  { value: "empty", label: "No data yet" },
  { value: "partial", label: "A platform not connected" },
];
const periods = ["7", "28", "90"] as const;
type Period = (typeof periods)[number];

const num = new Intl.NumberFormat("en-GB");
const day = (d: string) => format(parseISO(d), "d MMM");
const sum = (rows: DailyMetric[], k: "reach" | "engagements" | "clicks" | "followers") =>
  rows.reduce((s, r) => s + r[k], 0);
const rate = (rows: DailyMetric[]) => {
  const reach = sum(rows, "reach");
  return reach ? (sum(rows, "engagements") / reach) * 100 : 0;
};
const names = (ps: Platform[]) => ps.map((p) => platform(p).short).join(" and ");

type Change = { dir: "up" | "down" | "same" | "none"; text: string };
function change(cur: number, prev: number | null, points = false): Change {
  if (prev === null || (!points && prev === 0)) return { dir: "none", text: "No earlier numbers" };
  const d = points ? cur - prev : ((cur - prev) / prev) * 100;
  const size = points ? `${Math.abs(d).toFixed(1)} points` : `${Math.round(Math.abs(d))}%`;
  if (Math.abs(d) < (points ? 0.05 : 0.5)) return { dir: "same", text: "No change" };
  return d > 0 ? { dir: "up", text: `Up ${size}` } : { dir: "down", text: `Down ${size}` };
}
const changeIcon = { up: ArrowUpRight, down: ArrowDownRight, same: Minus, none: Minus };

export function AnalyticsScreen({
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

  if (!data || show === "empty")
    return (
      <Frame brand={brand} show={show} setShow={setShow}>
        <BrandTitle title="Analytics" />
        <div className="flex flex-col items-start gap-4 rounded-2xl border p-8 lg:p-12">
          <h2 className="text-title">No numbers yet</h2>
          <p className="max-w-prose text-body text-muted-foreground">
            Numbers arrive a day after your first post goes out and fill in over its first week.
            Your first weekly summary lands the Monday after.
          </p>
          <Button asChild>
            <Link href={`/prototype/brands/${brand.id}/calendar`}>Open the calendar</Link>
          </Button>
        </div>
      </Frame>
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

  const kpis = [
    { label: "Reach", value: num.format(sum(cur, "reach")), key: "reach" as const },
    { label: "Engagement rate", value: `${rate(cur).toFixed(1)}%`, key: null },
    { label: "Link clicks", value: num.format(sum(cur, "clicks")), key: "clicks" as const },
    {
      label: "Followers gained",
      value: num.format(sum(cur, "followers")),
      key: "followers" as const,
    },
  ].map((k) => ({
    ...k,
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
    .sort((a, b) => b.reach - a.reach);
  const scope = filter === "all" ? names(connected) : platform(filter).short;
  const reachChange = kpis[0].change;
  const summary = `${kpis[0].value} people reached over ${curDates.length} days, ${
    reachChange.dir === "none"
      ? "with no earlier numbers to compare"
      : reachChange.text.toLowerCase()
  }${reachChange.dir === "none" || reachChange.dir === "same" ? "" : ` on the ${n} days before`}. Busiest day ${day(peak)}, with ${num.format(Math.max(...curReach))}.`;

  return (
    <Frame brand={brand} show={show} setShow={setShow}>
      <BrandTitle
        title="Analytics"
        caption={`Last ${n} days on ${scope}`}
        actions={
          <Button
            variant="secondary"
            onClick={() =>
              toast({
                title: "CSV exported",
                description: `${brand.id}-last-${n}-days.csv has ${posts.length} ${
                  posts.length === 1 ? "post" : "posts"
                } and the daily numbers.`,
                variant: "success",
              })
            }
          >
            <Download aria-hidden />
            Export CSV
          </Button>
        }
      />

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <ToggleGroup
          type="single"
          aria-label="Period"
          value={period}
          onValueChange={(v) => v && setPeriod(v as Period)}
        >
          {periods.map((p) => (
            <ToggleGroupItem key={p} value={p}>
              {`${p} days`}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <div className="flex items-center gap-2">
          <Label htmlFor="platform-filter" className="sr-only">
            Platform
          </Label>
          <Select value={filter} onValueChange={(v) => setOnly(v as Platform | "all")}>
            <SelectTrigger id="platform-filter" className="w-full sm:w-52">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All platforms</SelectItem>
              {connected.map((p) => (
                <SelectItem key={p} value={p}>
                  {platform(p).short}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      {missing.length > 0 && (
        <Banner
          variant="warning"
          title={`${names(missing)} ${missing.length === 1 ? "isn't" : "aren't"} connected`}
          description={`These numbers leave out ${names(missing)} until you reconnect.`}
          action={
            <Button variant="secondary" size="sm" asChild>
              <Link href="/prototype/settings/social-accounts">Reconnect</Link>
            </Button>
          }
        />
      )}

      <section aria-label="Totals">
        <dl className="grid grid-cols-2 gap-2 lg:grid-cols-4 lg:gap-4">
          {kpis.map((k) => {
            const Icon = changeIcon[k.change.dir];
            return (
              <div key={k.label} className="flex flex-col gap-1 rounded-2xl border p-4 lg:p-5">
                <dt className="text-caption text-muted-foreground">{k.label}</dt>
                <dd className="text-title tabular-nums">{k.value}</dd>
                <dd className="flex items-start gap-1 text-caption text-muted-foreground">
                  <Icon className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                  <span>
                    <span className="font-medium text-foreground tabular-nums">
                      {k.change.text}
                    </span>
                    {(k.change.dir === "up" || k.change.dir === "down") &&
                      ` on the previous ${n} days`}
                  </span>
                </dd>
              </div>
            );
          })}
        </dl>
      </section>

      <section className="rounded-2xl border p-4 lg:p-6">
        <TrendChart
          title="People reached per day"
          column="People reached"
          summary={summary}
          current={curDates.map((d, i) => ({ label: day(d), value: curReach[i] }))}
          previous={prevReach.length === curReach.length ? prevReach : []}
          format={(v) => num.format(v)}
        />
      </section>

      <section aria-labelledby="best" className="flex flex-col gap-3">
        <div>
          <h2 id="best" className="text-headline">
            What works best
          </h2>
          <p className="text-caption text-muted-foreground">All platforms, last 90 days</p>
        </div>
        <dl className="grid gap-2 sm:grid-cols-3 lg:gap-4">
          {(
            [
              ["Best pillar", data.best.pillar],
              ["Best format", data.best.format],
              ["Best time", data.best.time],
            ] as const
          ).map(([label, c]) => (
            <div key={label} className="flex flex-col gap-1 rounded-xl bg-card p-4">
              <dt className="text-caption text-muted-foreground">{label}</dt>
              <dd className="text-headline">{c.value}</dd>
              <dd className="text-caption text-muted-foreground">{c.detail}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-labelledby="top-posts" className="flex flex-col gap-3">
        <h2 id="top-posts" className="text-headline">
          Top posts
        </h2>
        {posts.length === 0 ? (
          <p className="text-body text-muted-foreground">
            {`No posts went out on ${scope} in the last ${n} days.`}
          </p>
        ) : (
          <ol className="grid grid-cols-2 gap-x-2 gap-y-5 sm:grid-cols-3 lg:grid-cols-4 lg:gap-x-4">
            {posts.map((p) => {
              const P = platform(p.platform);
              return (
                <li key={p.id} className="flex min-w-0 flex-col gap-2">
                  <div className="aspect-[4/5] overflow-hidden rounded-lg bg-muted">
                    {/* eslint-disable-next-line @next/next/no-img-element -- a local fixture image */}
                    <img src={p.photo.src} alt={p.photo.alt} className="size-full object-cover" />
                  </div>
                  <p className="line-clamp-2 text-body font-medium">{p.caption}</p>
                  <p className="flex items-center gap-1 text-caption text-muted-foreground">
                    <P.Icon className="size-3.5 shrink-0" aria-hidden />
                    {`${P.short}, ${formatInTimeZone(p.publishedAt, timezone, "EEE d MMM")}`}
                  </p>
                  <dl className="grid grid-cols-2 gap-1 text-caption">
                    {(
                      [
                        ["Reached", num.format(p.reach)],
                        ["Engagement", `${p.engagementRate}%`],
                        ["Saves", num.format(p.saves)],
                        ["Clicks", num.format(p.clicks)],
                      ] as const
                    ).map(([label, value]) => (
                      <div key={label} className="rounded-md bg-card px-2 py-1.5">
                        <dt className="text-muted-foreground">{label}</dt>
                        <dd className="font-semibold tabular-nums">{value}</dd>
                      </div>
                    ))}
                  </dl>
                </li>
              );
            })}
          </ol>
        )}
      </section>
    </Frame>
  );
}

function Frame({
  brand,
  show,
  setShow,
  children,
}: {
  brand: HeaderBrand;
  show: Show;
  setShow: (s: Show) => void;
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-8">
      <BrandHeader brand={brand} current="analytics" />
      <div className="flex flex-col gap-6">{children}</div>
      <PrototypeStates hint="See the numbers, the first week before any arrive, or a platform that isn't connected.">
        <PrototypeShow value={show} options={shows} onChange={setShow} />
      </PrototypeStates>
    </div>
  );
}
