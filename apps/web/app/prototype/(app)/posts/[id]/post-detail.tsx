"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { formatInTimeZone } from "date-fns-tz";
import { ChevronLeft, ExternalLink } from "lucide-react";
import { problemLink } from "@/components/brand/brand-card";
import { platform, type Platform } from "@/components/brand/types";
import { captionRules, platformText, PlatformPreview } from "@/components/post/platform-preview";
import { statusLabel, statusVariant, type Post, type PostStatus } from "@/components/post/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";
import { BrandHeader, BrandTitle, type HeaderBrand } from "../../brands/[id]/brand-header";

type Brand = HeaderBrand & { timezone: string };

const box = "rounded-xl bg-card p-3";
const stateLabels: Record<PostStatus, string> = { ...statusLabel, failed: "Failed publish" };

export function BackLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link
      href={href}
      className="-ml-1 inline-flex min-h-11 w-max items-center gap-1 rounded-sm text-caption font-medium text-muted-foreground hover:text-foreground lg:min-h-0"
    >
      <ChevronLeft className="size-4" aria-hidden />
      {children}
    </Link>
  );
}

export function PostDetail({
  post: initial,
  brand,
  handles,
  examples,
  now,
}: {
  post: Post;
  brand: Brand;
  handles: Partial<Record<Platform, string>>;
  examples: Record<PostStatus, string>;
  now: string;
}) {
  const { show: toast } = useToast();
  const router = useRouter();
  const [post, setPost] = React.useState(initial);
  const [retrying, setRetrying] = React.useState(false);
  const when = (at: string, f = "EEE d MMM, HH:mm") => formatInTimeZone(at, brand.timezone, f);
  const names = (ids: Platform[]) => ids.map((id) => platform(id).short).join(" and ");
  const lastFail = [...post.attempts].reverse().find((a) => !a.ok);
  const published = post.status === "published";

  const retry = () => {
    setRetrying(true);
    setTimeout(() => {
      setRetrying(false);
      setPost((p) => ({
        ...p,
        status: "published",
        attempts: [
          ...p.attempts,
          ...p.platforms.map((pl) => ({ at: now, platform: pl, ok: true })),
        ],
      }));
      toast({
        variant: "success",
        title: "Published",
        description: `It's live on ${names(post.platforms)}.`,
      });
    }, 1500);
  };

  return (
    <div data-toasts="top" className="flex flex-col gap-8">
      <BrandHeader brand={brand} current="calendar" />
      <div className="flex flex-col gap-2">
        <BackLink href={`/prototype/brands/${brand.id}/calendar`}>Calendar</BackLink>
        <BrandTitle
          title={`Post for ${when(post.at, "EEE d MMM")}`}
          badge={<Badge variant={statusVariant[post.status]}>{statusLabel[post.status]}</Badge>}
          caption={`${post.pillar}, ${post.format.toLowerCase()}`}
          actions={
            <>
              {post.status === "needs_review" && (
                <Button asChild>
                  <Link href="/prototype/review">Review</Link>
                </Button>
              )}
              {post.video && (
                <Button variant="secondary" asChild>
                  <Link href={`/prototype/posts/${post.id}/video`}>Video preview</Link>
                </Button>
              )}
            </>
          }
        />
      </div>

      {post.status === "failed" && lastFail && (
        <Banner
          variant="danger"
          title={`Couldn't publish to ${platform(lastFail.platform).short}`}
          description={`${lastFail.reason ?? ""} Retry now, or move the post to another day in the calendar.`}
          action={
            <Button variant="secondary" size="sm" loading={retrying} onClick={retry}>
              Retry
            </Button>
          }
        />
      )}

      <div className="grid gap-8 lg:grid-cols-[minmax(0,26rem)_minmax(0,1fr)] lg:items-start">
        <section aria-labelledby="variants" className="flex flex-col gap-3">
          <h2 id="variants" className="sr-only">
            How it looks on each platform
          </h2>
          <Tabs defaultValue={post.platforms[0]}>
            <TabsList aria-label="Platform">
              {post.platforms.map((id) => (
                <TabsTrigger key={id} value={id}>
                  {platform(id).short}
                </TabsTrigger>
              ))}
            </TabsList>
            {post.platforms.map((id) => {
              const text = platformText(id, post.variants?.[id] ?? post.caption, post.hashtags);
              const rule = captionRules[id];
              return (
                <TabsContent key={id} value={id} className="flex flex-col gap-2">
                  <div className="overflow-hidden rounded-2xl border">
                    <PlatformPreview
                      id={id}
                      brand={brand}
                      handle={handles[id] ?? brand.name}
                      at={post.at}
                      photo={post.photo}
                      text={text}
                    />
                  </div>
                  {rule && (
                    <p className="text-caption text-muted-foreground">
                      {text.length > rule.shows
                        ? `${text.length} characters. ${platform(id).short} shows the first ${rule.shows}, then "${rule.more}".`
                        : `${text.length} characters. ${platform(id).short} shows all of it.`}
                    </p>
                  )}
                </TabsContent>
              );
            })}
          </Tabs>
        </section>

        <div className="flex flex-col gap-8">
          <dl className="grid gap-2 sm:grid-cols-2">
            <div className={box}>
              <dt className="text-caption text-muted-foreground">
                {published ? "Went out" : post.status === "failed" ? "Was due" : "Goes out"}
              </dt>
              <dd className="font-semibold">{when(post.at)}</dd>
            </div>
            <div className={box}>
              <dt className="text-caption text-muted-foreground">Where</dt>
              <dd className="flex flex-wrap items-center gap-x-3 font-semibold">
                {post.platforms.map((id) => {
                  const P = platform(id);
                  return (
                    <span key={id} className="inline-flex items-center gap-1">
                      <P.Icon className="size-4 text-muted-foreground" aria-hidden />
                      {P.short}
                    </span>
                  );
                })}
              </dd>
            </div>
            {published && (
              <div className={cn(box, "sm:col-span-2")}>
                <dt className="text-caption text-muted-foreground">Live post</dt>
                <dd>
                  {post.liveUrl ? (
                    <a
                      href={post.liveUrl}
                      target="_blank"
                      rel="noreferrer"
                      className={cn(problemLink, "inline-flex items-center gap-1 font-semibold")}
                    >
                      {`View on ${platform(post.platforms[0]).short}`}
                      <ExternalLink className="size-4" aria-hidden />
                      <span className="sr-only">(opens in a new tab)</span>
                    </a>
                  ) : (
                    <span className="font-semibold">
                      {`Live on ${names(post.platforms)}. The link appears here in a minute.`}
                    </span>
                  )}
                </dd>
              </div>
            )}
          </dl>

          {published && (
            <section aria-labelledby="results" className="flex flex-col gap-3">
              <h2 id="results" className="text-headline">
                Results
              </h2>
              {post.metrics ? (
                <dl className="grid grid-cols-3 gap-2">
                  {(
                    [
                      ["Reach", post.metrics.reach],
                      ["Likes", post.metrics.likes],
                      ["Clicks", post.metrics.clicks],
                    ] as const
                  ).map(([label, n]) => (
                    <div key={label} className={box}>
                      <dt className="text-caption text-muted-foreground">{label}</dt>
                      <dd className="text-title tabular-nums">{n.toLocaleString("en-GB")}</dd>
                    </div>
                  ))}
                </dl>
              ) : (
                <p className="text-body text-muted-foreground">
                  No numbers yet. They arrive within a day of posting.
                </p>
              )}
            </section>
          )}

          <section aria-labelledby="history" className="flex flex-col gap-3">
            <h2 id="history" className="text-headline">
              Review history
            </h2>
            <ol className="flex flex-col">
              {post.history.map((h, i) => (
                <li key={i} className="relative flex gap-3 pb-4 last:pb-0">
                  {i < post.history.length - 1 && (
                    <span
                      aria-hidden
                      className="absolute top-4 bottom-0 left-[4.5px] w-px bg-border"
                    />
                  )}
                  <span
                    aria-hidden
                    className="mt-1.5 size-2.5 shrink-0 rounded-full bg-foreground"
                  />
                  <div className="flex flex-col">
                    <span className="font-medium">{`${h.what} by ${h.by}`}</span>
                    <span className="text-caption text-muted-foreground">{when(h.at)}</span>
                  </div>
                </li>
              ))}
            </ol>
          </section>

          <section aria-labelledby="attempts" className="flex flex-col gap-3">
            <h2 id="attempts" className="text-headline">
              Publish attempts
            </h2>
            {post.attempts.length === 0 ? (
              <p className="text-body text-muted-foreground">
                {`None yet. The first try is ${when(post.at)}.`}
              </p>
            ) : (
              <ul className="flex flex-col gap-2">
                {post.attempts.map((a, i) => {
                  const P = platform(a.platform);
                  return (
                    <li key={i} className={cn(box, "flex flex-col gap-1")}>
                      <div className="flex items-center gap-2">
                        <P.Icon className="size-4 text-muted-foreground" aria-hidden />
                        <span className="font-semibold">{when(a.at)}</span>
                        <span className="text-caption text-muted-foreground">{P.short}</span>
                        <Badge variant={a.ok ? "success" : "danger"} className="ml-auto">
                          {a.ok ? "Published" : "Failed"}
                        </Badge>
                      </div>
                      {a.reason && <p className="text-caption text-muted-foreground">{a.reason}</p>}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </div>
      </div>

      <PrototypeStates hint="Open a post in each state: waiting for review, approved, scheduled, published or failed to publish.">
        <PrototypeShow
          value={post.status}
          options={(Object.keys(examples) as PostStatus[]).map((s) => ({
            value: s,
            label: stateLabels[s],
          }))}
          onChange={(s) => {
            if (examples[s] === post.id) setPost(initial);
            else router.push(`/prototype/posts/${examples[s]}`);
          }}
        />
      </PrototypeStates>
    </div>
  );
}
