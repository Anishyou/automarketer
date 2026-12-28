"use client";

import * as React from "react";
import Link from "next/link";
import { formatInTimeZone } from "date-fns-tz";
import { ChevronLeft, Download, ExternalLink } from "lucide-react";
import { problemLink } from "@/components/brand/brand-card";
import { BrandHeader, BrandTitle, type HeaderBrand } from "@/components/brand/brand-header";
import { platform, type Platform } from "@/components/brand/types";
import { captionRules, PlatformPreview } from "@/components/post/platform-preview";
import {
  attemptBadge,
  REMOVABLE_ON,
  type PostDetailView,
  type PublishView,
  type ResultsView,
} from "@/components/post/types";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { DisabledReason } from "@/components/ui/tooltip";
import { usd } from "@/lib/money";
import { cn } from "@/lib/utils";

const box = "rounded-xl bg-card p-3";
const names = (ids: Platform[]) => ids.map((id) => platform(id).short).join(" and ");
const noLinkSentence = (ids: Platform[]) =>
  `Live on ${names(ids)}. We don't have a link for it. Find it in the ${names(ids)} app${
    ids.length > 1 ? "s" : ""
  }.`;

// Moves focus to a heading; the brand title's h1 gets tabindex -1 the first time.
export function focusHeading(el: HTMLElement | null = document.querySelector("main h1")) {
  if (!el) return;
  if (!el.hasAttribute("tabindex")) el.setAttribute("tabindex", "-1");
  el.focus();
}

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

// A Banner (danger unless told) whose Try again stays mounted (loading) until the reload settles.
// `onRetry` answers whether it worked; a repeat failure mounts the Banner again so it is announced
// again.
export function TryAgainBanner({
  variant = "danger",
  title,
  description,
  onRetry,
  onRecovered,
}: {
  variant?: "danger" | "warning";
  title: string;
  description: string;
  onRetry: () => Promise<boolean>;
  onRecovered?: () => void;
}) {
  const [loading, setLoading] = React.useState(false);
  const [round, setRound] = React.useState(0);
  const button = React.useRef<HTMLButtonElement>(null);
  const refocus = React.useRef(false);
  React.useEffect(() => {
    if (refocus.current) button.current?.focus();
    refocus.current = false;
  }, [round]);
  return (
    <Banner
      key={round}
      variant={variant}
      title={title}
      description={description}
      action={
        <Button
          ref={button}
          type="button"
          variant="secondary"
          size="sm"
          className="w-max"
          loading={loading}
          onClick={async () => {
            setLoading(true);
            const ok = await onRetry();
            setLoading(false);
            if (ok) return onRecovered?.();
            refocus.current = true;
            setRound((r) => r + 1);
          }}
        >
          Try again
        </Button>
      }
    />
  );
}

// One post (FR-H6): how it looks on each platform, when and where it goes out, its live links,
// results and publish attempts. `publish` null with `onReloadAttempts`: the attempts couldn't be
// read, so everything that depends on them is left out; without it they are still loading.
export function PostDetail({
  basePath,
  brand,
  post,
  publish,
  onReloadAttempts,
  results,
  history,
  actions,
  onRetry,
  retrying = false,
  canPublish = true,
  noLink = noLinkSentence,
  onRemove,
  removing = null,
  rewrite,
  cost,
}: {
  basePath: string;
  brand: HeaderBrand & { timezone: string };
  post: PostDetailView;
  publish: PublishView | null;
  onReloadAttempts?: () => Promise<boolean>;
  results?: ResultsView; // left out: no Results section
  history?: { what: string; by: string; at: string }[];
  actions?: React.ReactNode;
  onRetry?: () => void;
  retrying?: boolean;
  cost?: number; // US dollars (FR-L6); left out until it is known
  canPublish?: boolean;
  noLink?: (platforms: Platform[]) => string;
  onRemove?: (platform: Platform) => void; // left out: no Remove buttons
  removing?: Platform | null; // its Remove request is running
  // A rejected or generating post: its job is on the way, or ended without a new version.
  rewrite?: { waiting: boolean; onRetry: () => Promise<boolean> };
}) {
  const when = (at: string, f = "EEE d MMM, HH:mm") => formatInTimeZone(at, brand.timezone, f);
  const failure = publish?.failure ?? null;
  const attemptsHeading = React.useRef<HTMLHeadingElement>(null);
  const resultsHeading = React.useRef<HTMLHeadingElement>(null);
  // After a Retry, focus lands on the h1 once the Banner has gone.
  const retried = React.useRef(false);
  React.useEffect(() => {
    if (retried.current && !failure) {
      retried.current = false;
      focusHeading();
    }
  }, [failure]);
  const rounds = new Set(publish?.attempts.map((a) => a.round)).size > 1;
  const stillLive =
    publish &&
    (publish.live.length > 0 || publish.unlinked.length > 0 || publish.removable.length > 0);
  const live = publish && (stillLive || publish.removed.length > 0);
  const remove = (p: Platform) =>
    onRemove &&
    publish?.removable.includes(p) && (
      <DisabledReason
        reason={canPublish ? undefined : "Ask an owner, admin or editor to remove posts."}
      >
        <Button
          variant="secondary"
          size="sm"
          className="w-max"
          loading={removing === p}
          disabled={!canPublish || (removing !== null && removing !== p)}
          onClick={() => onRemove(p)}
        >
          {`Remove from ${platform(p).short}`}
        </Button>
      </DisabledReason>
    );
  const row = "flex flex-wrap items-center gap-x-3 gap-y-1";

  const retry = onRetry && (
    <DisabledReason reason={canPublish ? undefined : "Ask an owner, admin or editor to publish."}>
      <Button
        variant="secondary"
        size="sm"
        className="w-max"
        loading={retrying}
        disabled={!canPublish}
        onClick={() => {
          retried.current = true;
          onRetry();
        }}
      >
        Retry
      </Button>
    </DisabledReason>
  );

  const video = post.status === "generating";
  const stopped = {
    title: video ? "Couldn't make the video" : "Couldn't write a new version",
    description: `It stopped before it was ready. ${
      canPublish ? "Try again." : "Ask an owner, admin or editor to try again."
    }`,
  };

  return (
    <div data-toasts="top" className="flex flex-col gap-8">
      <BrandHeader basePath={basePath} brand={brand} current="calendar" />
      <div className="flex flex-col gap-2">
        <BackLink href={`${basePath}/brands/${brand.id}/calendar`}>Calendar</BackLink>
        <BrandTitle
          title={`Post for ${when(post.startsAt, "EEE d MMM")}`}
          badge={<Badge variant={post.badge.variant}>{post.badge.label}</Badge>}
          caption={post.caption}
          actions={
            (post.status === "needs_review" || actions) && (
              <>
                {post.status === "needs_review" && (
                  <Button asChild>
                    <Link href={`${basePath}/review`}>Review</Link>
                  </Button>
                )}
                {actions}
              </>
            )
          }
        />
      </div>

      {failure && (
        <Banner
          variant="danger"
          title={failure.title}
          description={failure.description}
          action={
            (retry || failure.reconnect) && (
              <div className="flex flex-wrap gap-2">
                {retry}
                {failure.reconnect && (
                  <Button variant="secondary" size="sm" asChild>
                    <Link href={failure.reconnect}>Reconnect</Link>
                  </Button>
                )}
              </div>
            )
          }
        />
      )}

      {rewrite &&
        (rewrite.waiting ? (
          <Banner
            title={video ? "The video is being made" : "A new version is being written"}
            description="This page updates when it's ready."
          />
        ) : canPublish ? (
          <TryAgainBanner
            {...stopped}
            onRetry={rewrite.onRetry}
            onRecovered={() => focusHeading()}
          />
        ) : (
          <Banner variant="danger" {...stopped} />
        ))}

      <div className="grid gap-8 lg:grid-cols-[minmax(0,26rem)_minmax(0,1fr)] lg:items-start">
        <section aria-labelledby="variants" className="flex flex-col gap-3">
          <h2 id="variants" className="sr-only">
            How it looks on each platform
          </h2>
          {post.variants.length === 0 ? (
            <p className="text-body text-muted-foreground">Nothing is written for this post yet.</p>
          ) : (
            <Tabs defaultValue={post.variants[0].platform}>
              <TabsList aria-label="Platform">
                {post.variants.map((v) => (
                  <TabsTrigger key={v.platform} value={v.platform}>
                    {platform(v.platform).short}
                  </TabsTrigger>
                ))}
              </TabsList>
              {post.variants.map((v) => {
                const rule = captionRules[v.platform];
                const n = Array.from(v.caption).length;
                const name = platform(v.platform).short;
                return (
                  <TabsContent key={v.platform} value={v.platform} className="flex flex-col gap-2">
                    <div className="overflow-hidden rounded-2xl border">
                      <PlatformPreview
                        id={v.platform}
                        brand={brand}
                        handle={v.handle}
                        at={post.startsAt}
                        photo={v.photo}
                        slides={v.slides}
                        video={v.video}
                        text={v.caption}
                        ai={v.ai}
                      />
                    </div>
                    {rule && (
                      <p className="text-caption text-muted-foreground">
                        {n > rule.shows
                          ? `${n} characters. ${name} shows the first ${rule.shows}, then "${rule.more}".`
                          : `${n} characters. ${name} shows all of it.`}
                      </p>
                    )}
                  </TabsContent>
                );
              })}
            </Tabs>
          )}
        </section>

        <div className="flex flex-col gap-8">
          {(publish || post.variants.length > 0) && (
            <dl className="grid gap-2 sm:grid-cols-2">
              {publish && (
                <div className={box}>
                  <dt className="text-caption text-muted-foreground">{publish.when.label}</dt>
                  <dd className="font-semibold">{when(publish.when.at)}</dd>
                </div>
              )}
              {post.variants.length > 0 && (
                <div className={box}>
                  <dt className="text-caption text-muted-foreground">Where</dt>
                  <dd className="flex flex-wrap items-center gap-x-3 font-semibold">
                    {post.variants.map((v) => {
                      const P = platform(v.platform);
                      return (
                        <span key={v.platform} className="inline-flex items-center gap-1">
                          <P.Icon className="size-4 text-muted-foreground" aria-hidden />
                          {P.short}
                        </span>
                      );
                    })}
                  </dd>
                </div>
              )}
              {live && (
                <div className={cn(box, "sm:col-span-2")}>
                  <dt className="text-caption text-muted-foreground">
                    {stillLive ? "Live post" : "Removed"}
                  </dt>
                  <dd className="flex flex-col gap-1">
                    {publish.live.map((l, i) => (
                      <div key={i} className={row}>
                        <a
                          href={l.url}
                          target="_blank"
                          rel="noreferrer"
                          className={cn(
                            problemLink,
                            "inline-flex min-h-11 w-max items-center gap-1 font-semibold lg:min-h-0",
                          )}
                        >
                          {`View on ${platform(l.platform).short}`}
                          <ExternalLink className="size-4" aria-hidden />
                          <span className="sr-only">(opens in a new tab)</span>
                        </a>
                        {remove(l.platform)}
                      </div>
                    ))}
                    {publish.unlinked.length > 0 && (
                      <div className={row}>
                        <span className="font-semibold">{noLink(publish.unlinked)}</span>
                        {publish.unlinked.map((p) => (
                          <React.Fragment key={p}>{remove(p)}</React.Fragment>
                        ))}
                      </div>
                    )}
                    {publish.removed.map((r) => (
                      <span key={r.platform} className="text-caption text-muted-foreground">
                        {`Removed from ${platform(r.platform).short} on ${when(r.at)}.`}
                      </span>
                    ))}
                    {publish.takeDown.map((p) => {
                      const name = platform(p).short;
                      return (
                        <span key={p} className="text-caption text-muted-foreground">
                          {`To take it down, delete it in the ${name} app.${
                            REMOVABLE_ON.includes(p) ? "" : ` ${name} doesn't let us remove posts.`
                          }`}
                        </span>
                      );
                    })}
                  </dd>
                </div>
              )}
              {publish && publish.exports.length > 0 && (
                <div className={cn(box, "sm:col-span-2")}>
                  <dt className="text-caption text-muted-foreground">Export</dt>
                  <dd className="flex flex-col gap-1">
                    {publish.exports.map((e, i) => (
                      <a
                        key={i}
                        href={e.url}
                        className={cn(
                          problemLink,
                          "inline-flex min-h-11 w-max items-center gap-1 font-semibold lg:min-h-0",
                        )}
                      >
                        <Download className="size-4" aria-hidden />
                        {`Download the ${platform(e.platform).short} export`}
                      </a>
                    ))}
                  </dd>
                </div>
              )}
              {cost !== undefined && (
                <div className={box}>
                  <dt className="text-caption text-muted-foreground">Cost to make</dt>
                  <dd className="font-semibold">{usd(cost)}</dd>
                </div>
              )}
            </dl>
          )}

          {results && (
            <section aria-labelledby="results" className="flex flex-col gap-3">
              <h2
                id="results"
                ref={resultsHeading}
                tabIndex={-1}
                className="text-headline focus:outline-none"
              >
                Results
              </h2>
              {results.state === "loading" ? (
                <div aria-busy="true" className="grid grid-cols-3 gap-2">
                  <span className="sr-only">Loading</span>
                  {[0, 1, 2].map((i) => (
                    <Skeleton key={i} className="h-18 rounded-xl" />
                  ))}
                </div>
              ) : results.state === "error" ? (
                <TryAgainBanner
                  title="Couldn't load the numbers"
                  description="Try again."
                  onRetry={results.onRetry}
                  onRecovered={() => focusHeading(resultsHeading.current)}
                />
              ) : results.tiles.length === 0 ? (
                <p className="text-body text-muted-foreground">
                  {results.removed
                    ? "No numbers were collected before it was removed."
                    : "No numbers yet. They arrive within a day of posting."}
                </p>
              ) : (
                <>
                  <dl className="grid grid-cols-3 gap-2">
                    {results.tiles.map((t) => (
                      <div key={t.label} className={box}>
                        <dt className="text-caption text-muted-foreground">{t.label}</dt>
                        <dd className="text-title tabular-nums">
                          {t.value === null ? (
                            <>
                              <span aria-hidden>—</span>
                              <span className="sr-only">No data</span>
                            </>
                          ) : (
                            t.value.toLocaleString("en-GB")
                          )}
                        </dd>
                      </div>
                    ))}
                  </dl>
                  {results.notes.map((n) => (
                    <p key={n} className="text-caption text-muted-foreground">
                      {n}
                    </p>
                  ))}
                </>
              )}
            </section>
          )}

          {history && (
            <section aria-labelledby="history" className="flex flex-col gap-3">
              <h2 id="history" className="text-headline">
                Review history
              </h2>
              <ol className="flex flex-col">
                {history.map((h, i) => (
                  <li key={i} className="relative flex gap-3 pb-4 last:pb-0">
                    {i < history.length - 1 && (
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
          )}

          <section aria-labelledby="attempts" className="flex flex-col gap-3">
            <h2
              id="attempts"
              ref={attemptsHeading}
              tabIndex={-1}
              className="text-headline focus:outline-none"
            >
              Publish attempts
            </h2>
            {!publish ? (
              onReloadAttempts ? (
                <TryAgainBanner
                  title="Couldn't load the attempts"
                  description="Try again."
                  onRetry={onReloadAttempts}
                  onRecovered={() => focusHeading(attemptsHeading.current)}
                />
              ) : (
                <div aria-busy="true" className="flex flex-col gap-2">
                  <span className="sr-only">Loading</span>
                  <Skeleton className="h-16 rounded-xl" />
                </div>
              )
            ) : publish.attempts.length === 0 ? (
              <p className="text-body text-muted-foreground">
                {publish.when.label === "Goes out"
                  ? `None yet. The first try is ${when(publish.when.at)}.`
                  : "None yet."}
              </p>
            ) : (
              <ul className="flex flex-col gap-2">
                {publish.attempts.map((a) => {
                  const P = platform(a.platform);
                  const badge = attemptBadge[a.outcome];
                  return (
                    <li key={a.id} className={cn(box, "flex flex-col gap-1")}>
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                        <P.Icon className="size-4 text-muted-foreground" aria-hidden />
                        <span className="font-semibold">{when(a.at)}</span>
                        <span className="text-caption text-muted-foreground">{P.short}</span>
                        {rounds && (
                          <span className="text-caption text-muted-foreground">{`Round ${a.round}`}</span>
                        )}
                        <Badge variant={badge.variant} className="ml-auto">
                          {badge.label}
                        </Badge>
                      </div>
                      {a.message && (
                        <p className="text-caption text-muted-foreground">{a.message}</p>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
