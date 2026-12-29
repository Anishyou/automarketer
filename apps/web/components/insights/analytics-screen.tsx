"use client";

import * as React from "react";
import Link from "next/link";
import { formatInTimeZone } from "date-fns-tz";
import { ArrowDownRight, ArrowUpRight, Download, Minus } from "lucide-react";
import { BrandHeader, BrandTitle, type HeaderBrand } from "@/components/brand/brand-header";
import { platform, type Platform } from "@/components/brand/types";
import {
  periods,
  type Best,
  type KpiTile,
  type Period,
  type TopPost,
} from "@/components/insights/types";
import { TrendChart, type TrendPoint } from "@/components/insights/trend-chart";
import { focusHeading, TryAgainBanner } from "@/components/post/post-detail";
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
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { usd } from "@/lib/money";
import { cn } from "@/lib/utils";

const num = new Intl.NumberFormat("en-GB");
const count = (v: number | null) => (v === null ? "—" : num.format(v));
const names = (ps: Platform[]) => ps.map((p) => platform(p).short).join(" and ");
const changeIcon = { up: ArrowUpRight, down: ArrowDownRight, same: Minus, none: Minus };

// The brand's numbers (FR-I2): period chips, KPI tiles against the previous period, and the
// optional trend, platform filter, What works best, Top posts and CSV export when given.
export function AnalyticsScreen({
  basePath,
  brand,
  timezone,
  period,
  onPeriod,
  caption,
  tiles,
  pending = false,
  missing = [],
  reconnect,
  empty = false,
  onReload,
  filter,
  trend,
  best,
  topPosts,
  onExport,
}: {
  basePath: string;
  brand: HeaderBrand;
  timezone: string;
  period: Period;
  onPeriod: (p: Period) => void;
  caption: string;
  tiles: KpiTile[] | null; // null: still loading
  pending?: boolean; // a new period loads: the old tiles stay, dimmed
  missing?: Platform[]; // not connected: the numbers leave them out
  reconnect: string;
  empty?: boolean; // nothing went out yet
  onReload?: () => Promise<boolean>; // the numbers couldn't be read
  filter?: {
    value: Platform | "all";
    options: Platform[];
    onChange: (v: Platform | "all") => void;
  };
  trend?: { title: string; summary: string; current: TrendPoint[]; previous: number[] };
  best?: Best;
  topPosts?: { posts: TopPost[]; none: string };
  onExport?: () => void | Promise<void>;
}) {
  const n = Number(period);
  const [exporting, setExporting] = React.useState(false);
  const download = async () => {
    setExporting(true);
    await onExport?.();
    setExporting(false);
  };
  let body: React.ReactNode;
  if (onReload)
    body = (
      <>
        <BrandTitle title="Analytics" />
        <TryAgainBanner
          title="Couldn't load the numbers"
          description="Check your connection and try again."
          onRetry={onReload}
          onRecovered={() => focusHeading()}
        />
      </>
    );
  else if (empty)
    body = (
      <>
        <BrandTitle title="Analytics" />
        <div className="flex flex-col items-start gap-4 rounded-2xl border p-8 lg:p-12">
          <h2 className="text-title">No numbers yet</h2>
          <p className="max-w-prose text-body text-muted-foreground">
            Numbers arrive a day after your first post goes out and fill in over its first week.
            Your first learnings arrive the Monday after.
          </p>
          <Button asChild>
            <Link href={`${basePath}/brands/${brand.id}/calendar`}>Open the calendar</Link>
          </Button>
        </div>
      </>
    );
  else
    body = (
      <>
        <BrandTitle
          title="Analytics"
          caption={caption}
          actions={
            onExport && (
              <Button variant="secondary" loading={exporting} onClick={() => void download()}>
                <Download aria-hidden />
                Export CSV
              </Button>
            )
          }
        />

        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <ToggleGroup
            type="single"
            aria-label="Period"
            value={period}
            onValueChange={(v) => v && onPeriod(v as Period)}
          >
            {periods.map((p) => (
              <ToggleGroupItem key={p} value={p}>
                {`${p} days`}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          {filter && (
            <div className="flex items-center gap-2">
              <Label htmlFor="platform-filter" className="sr-only">
                Platform
              </Label>
              <Select
                value={filter.value}
                onValueChange={(v) => filter.onChange(v as Platform | "all")}
              >
                <SelectTrigger id="platform-filter" className="w-full sm:w-52">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All platforms</SelectItem>
                  {filter.options.map((p) => (
                    <SelectItem key={p} value={p}>
                      {platform(p).short}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}
        </div>

        {missing.length > 0 && (
          <Banner
            variant="warning"
            title={`${names(missing)} ${missing.length === 1 ? "isn't" : "aren't"} connected`}
            description={`These numbers leave out ${names(missing)} until you reconnect.`}
            action={
              <Button variant="secondary" size="sm" asChild>
                <Link href={reconnect}>Reconnect</Link>
              </Button>
            }
          />
        )}

        <section aria-label="Totals">
          {tiles === null ? (
            <div aria-busy="true" className="grid grid-cols-2 gap-2 lg:grid-cols-4 lg:gap-4">
              <span className="sr-only">Loading</span>
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-28 rounded-2xl" />
              ))}
            </div>
          ) : (
            <dl
              aria-busy={pending || undefined}
              className={cn(
                "grid grid-cols-2 gap-2 transition-opacity lg:gap-4",
                tiles.length % 3 ? "lg:grid-cols-4" : "lg:grid-cols-3",
                pending && "opacity-60",
              )}
            >
              {tiles.map((k) => {
                const Icon = k.change && changeIcon[k.change.dir];
                return (
                  <div key={k.label} className="flex flex-col gap-1 rounded-2xl border p-4 lg:p-5">
                    <dt className="text-caption text-muted-foreground">{k.label}</dt>
                    <dd className="text-title tabular-nums">
                      {k.value === null ? (
                        <>
                          <span aria-hidden>—</span>
                          <span className="sr-only">No data</span>
                        </>
                      ) : k.format === "percent" ? (
                        `${k.value.toFixed(1)}%`
                      ) : k.format === "money" ? (
                        usd(k.value)
                      ) : (
                        num.format(k.value)
                      )}
                    </dd>
                    {k.change && Icon && (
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
                    )}
                  </div>
                );
              })}
            </dl>
          )}
        </section>

        {trend && (
          <section
            aria-busy={pending || undefined}
            className={cn(
              "rounded-2xl border p-4 transition-opacity lg:p-6",
              pending && "opacity-60",
            )}
          >
            <TrendChart
              title={trend.title}
              column="People reached"
              summary={trend.summary}
              current={trend.current}
              previous={trend.previous}
              format={(v) => num.format(v)}
            />
          </section>
        )}

        {best && (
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
                  ["Best pillar", best.pillar],
                  ["Best format", best.format],
                  ["Best time", best.time],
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
        )}

        {topPosts && (
          <section
            aria-labelledby="top-posts"
            aria-busy={pending || undefined}
            className={cn("flex flex-col gap-3 transition-opacity", pending && "opacity-60")}
          >
            <h2 id="top-posts" className="text-headline">
              Top posts
            </h2>
            {topPosts.posts.length === 0 ? (
              <p className="text-body text-muted-foreground">{topPosts.none}</p>
            ) : (
              <ol className="grid grid-cols-2 gap-x-2 gap-y-5 sm:grid-cols-3 lg:grid-cols-4 lg:gap-x-4">
                {topPosts.posts.map((p) => {
                  const P = platform(p.platform);
                  return (
                    <li key={p.id} className="flex min-w-0 flex-col gap-2">
                      <div className="aspect-[4/5] overflow-hidden rounded-lg bg-muted">
                        {p.photo && (
                          // eslint-disable-next-line @next/next/no-img-element -- a signed storage URL
                          <img
                            src={p.photo.src}
                            alt={p.photo.alt}
                            className="size-full object-cover"
                          />
                        )}
                      </div>
                      <p className="line-clamp-2 text-body font-medium">
                        {p.href ? (
                          <Link href={p.href} className="rounded-sm hover:underline">
                            {p.caption}
                          </Link>
                        ) : (
                          p.caption
                        )}
                      </p>
                      <p className="flex items-center gap-1 text-caption text-muted-foreground">
                        <P.Icon className="size-3.5 shrink-0" aria-hidden />
                        {`${P.short}, ${formatInTimeZone(p.publishedAt, timezone, "EEE d MMM")}`}
                      </p>
                      <dl className="grid grid-cols-2 gap-1 text-caption">
                        {(
                          [
                            ["Reached", count(p.reach)],
                            [
                              "Engagement",
                              p.engagementRate === null ? "—" : `${p.engagementRate.toFixed(1)}%`,
                            ],
                            ["Saves", count(p.saves)],
                            ["Clicks", count(p.clicks)],
                          ] as const
                        ).map(([label, value]) => (
                          <div key={label} className="rounded-md bg-card px-2 py-1.5">
                            <dt className="text-muted-foreground">{label}</dt>
                            <dd className="font-semibold tabular-nums">{value}</dd>
                          </div>
                        ))}
                      </dl>
                      {p.prompts && (
                        <details>
                          <summary className="inline-flex min-h-11 cursor-pointer items-center rounded-sm text-caption font-medium text-link lg:min-h-0">
                            What it was made from
                          </summary>
                          <dl className="mt-1 flex flex-col gap-2 text-caption">
                            <div>
                              <dt className="text-muted-foreground">Idea</dt>
                              <dd>{p.prompts.idea}</dd>
                            </div>
                            {p.prompts.image && (
                              <div>
                                <dt className="text-muted-foreground">AI image</dt>
                                <dd className="break-words">{p.prompts.image}</dd>
                              </div>
                            )}
                          </dl>
                        </details>
                      )}
                    </li>
                  );
                })}
              </ol>
            )}
          </section>
        )}
      </>
    );

  return (
    <div className="flex flex-col gap-8">
      <BrandHeader basePath={basePath} brand={brand} current="analytics" />
      <div className="flex flex-col gap-6">{body}</div>
    </div>
  );
}
