"use client";

import * as React from "react";
import Link from "next/link";
import { useQueries, useQuery, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { useReturnFocus } from "@/components/brand/return-focus";
import { platform, type Platform } from "@/components/brand/types";
import { focusHeading, PostDetail, TryAgainBanner } from "@/components/post/post-detail";
import type { ResultsView } from "@/components/post/types";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { api, ApiError } from "@/lib/api/client";
import {
  getAttempts,
  getClicks,
  getMetrics,
  getPost,
  hasLiveVariant,
  publishNow,
  toDetail,
  toPublish,
  toResults,
  unknownPlatforms,
} from "@/lib/api/post-detail";
import type { components } from "@/lib/api/schema";
import { useBrandHeader } from "@/lib/api/strategy";

type PostOut = components["schemas"]["PostOut"];
type Attempts = UseQueryResult<components["schemas"]["AttemptsOut"]>;

const POLL_MS = 2000;
const POLL_FOR_MS = 2 * 60 * 1000;
const UNSETTLED = ["scheduled", "publishing"];
const names = (ids: Platform[]) => ids.map((id) => platform(id).short).join(" and ");
// A 4xx answer (404 included) is final; only failures and 5xx are retried.
const retry = (n: number, e: Error) => !(e instanceof ApiError && e.status < 500) && n < 3;
// Refetches the queries that failed; answers whether all of them came back.
const reload = async (
  queries: { isError: boolean; refetch: () => Promise<{ isError: boolean }> }[],
) =>
  (await Promise.all(queries.filter((q) => q.isError).map((q) => q.refetch()))).every(
    (r) => !r.isError,
  );

function Loading() {
  return (
    <div aria-busy="true" className="flex flex-col gap-8">
      <span className="sr-only">Loading</span>
      <Skeleton className="h-16 w-64" />
      <Skeleton className="h-10 w-80 max-w-full" />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
        <Skeleton className="aspect-[4/5] rounded-2xl" />
        <div className="flex flex-col gap-2">
          <Skeleton className="h-16 rounded-xl" />
          <Skeleton className="h-16 rounded-xl" />
        </div>
      </div>
    </div>
  );
}

function Failed({
  onRetry,
  onRecovered,
}: {
  onRetry: () => Promise<boolean>;
  onRecovered: () => void;
}) {
  return (
    <div className="flex flex-col gap-6">
      <h1 tabIndex={-1} className="sr-only">
        Post
      </h1>
      <TryAgainBanner
        title="Couldn't load this post"
        description="Check your connection and try again."
        onRetry={onRetry}
        onRecovered={onRecovered}
      />
    </div>
  );
}

// The post page on the API (FR-H6, FR-I3, FR-I7): GET /v1/posts/{id} and its attempts, then the
// brand's header and zone; metrics and clicks only once a variant is live on its platform.
export function ApiPostDetail({ postId }: { postId: string }) {
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/me");
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  // After a Retry: poll every 2 s while the post is on its way, for at most 2 minutes.
  const [pollUntil, setPollUntil] = React.useState(0);
  const poll = (status: string | undefined) =>
    Date.now() < pollUntil && UNSETTLED.includes(status ?? "") ? POLL_MS : false;
  const post = useQuery({
    queryKey: ["post", postId],
    queryFn: () => getPost(postId),
    retry,
    refetchInterval: (q) => poll(q.state.data?.status),
  });
  const attempts = useQuery({
    queryKey: ["post", postId, "attempts"],
    queryFn: () => getAttempts(postId),
    retry,
    // Its own status (the post's): the two polls settle on their own answers.
    refetchInterval: (q) => poll(q.state.data?.status),
  });
  const [refocus, setRefocus] = React.useState(false);

  if (post.error instanceof ApiError && post.error.status === 404)
    return (
      <div className="flex flex-col items-start gap-4">
        <h1 className="sr-only">Post</h1>
        <p className="text-body">We can&apos;t find this post.</p>
        <Button variant="secondary" asChild>
          <Link href="/review">Go to review</Link>
        </Button>
      </div>
    );
  // A failed refetch keeps the loaded page; only a first load that failed shows the Banner.
  if (post.isError && !post.data)
    return <Failed onRetry={() => reload([post])} onRecovered={() => setRefocus(true)} />;
  if (!post.data) return <Loading />;
  return (
    <Loaded
      post={post.data}
      attempts={attempts}
      canPublish={me.data?.memberships[0]?.role !== "viewer"}
      refetch={() => void Promise.all([post.refetch(), attempts.refetch()])}
      startPolling={() => setPollUntil(Date.now() + POLL_FOR_MS)}
      refocus={refocus}
      setRefocus={setRefocus}
    />
  );
}

function Loaded({
  post,
  attempts,
  canPublish,
  refetch,
  startPolling,
  refocus,
  setRefocus,
}: {
  post: PostOut;
  attempts: Attempts;
  canPublish: boolean;
  refetch: () => void;
  startPolling: () => void;
  refocus: boolean;
  setRefocus: (v: boolean) => void;
}) {
  const { show: toast } = useToast();
  const brandId = post.brand_id;
  const brand = useBrandHeader(brandId);
  // useBrandHeader's query, read from the cache (this component re-renders with it) and
  // refetched with the query function that hook gave it.
  const queryClient = useQueryClient();
  const profileFailed = () => {
    const s = queryClient.getQueryState(["profile", brandId]);
    return s?.status === "error" && s.data === undefined;
  };
  const profile = {
    isError: profileFailed(),
    refetch: async () => {
      await queryClient.refetchQueries({ queryKey: ["profile", brandId], exact: true });
      return { isError: profileFailed() };
    },
  };
  // Without a range: the brand's zone (the only API that gives it).
  const zone = useQuery({
    queryKey: ["calendar", brandId],
    retry,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/calendar", {
        params: { path: { brand_id: brandId } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  const live = attempts.data ? hasLiveVariant(attempts.data) : false;
  const metrics = useQuery({
    queryKey: ["post", post.id, "metrics"],
    enabled: live,
    retry,
    queryFn: () => getMetrics(post.id),
  });
  const clicks = useQuery({
    queryKey: ["post", post.id, "clicks"],
    enabled: live,
    retry,
    queryFn: () => getClicks(post.id),
  });
  // The original of each photo, signed once per visit; a deleted asset answers 404.
  // shortcut: signed URLs are not refreshed when they expire on a long visit.
  const assetIds = [
    ...new Set(post.variants.map((v) => v.asset_id).filter((id): id is string => !!id)),
  ];
  const urls = useQueries({
    queries: assetIds.map((id) => ({
      queryKey: ["asset-url", id],
      staleTime: Infinity,
      retry,
      queryFn: async () => {
        const { data, error, response } = await api.GET("/v1/assets/{asset_id}/url", {
          params: { path: { asset_id: id } },
        });
        if (!data) throw new ApiError(response.status, error);
        return data.url;
      },
    })),
  });
  const photos: Record<string, string | null | undefined> = {};
  assetIds.forEach((id, i) => {
    const u = urls[i];
    // Only a 404 means the photo is gone; any other failure keeps it loading.
    photos[id] =
      u?.data ?? (u?.error instanceof ApiError && u.error.status === 404 ? null : undefined);
  });

  const [retrying, setRetrying] = React.useState(false);
  const sending = React.useRef(false);
  const [unknown, setUnknown] = React.useState<Platform[] | null>(null);
  // The dialog opens from state, so it returns focus to Retry itself.
  const returnFocus = useReturnFocus();
  const send = async (confirm: boolean) => {
    if (sending.current) return;
    sending.current = true;
    setRetrying(true);
    const r = await publishNow(post.id, confirm);
    sending.current = false;
    setRetrying(false);
    if (r.ok) {
      toast({
        variant: "success",
        title: "Publishing again",
        description: "It goes out within a minute.",
      });
      startPolling();
      return refetch();
    }
    if (r.status === 409 && r.code === "outcome_unknown")
      return setUnknown(unknownPlatforms(r.details));
    if (r.status === 409) {
      refetch();
      return toast({ title: "This post changed", description: "We've loaded its latest state." });
    }
    toast({
      variant: "error",
      ...(r.status === 403
        ? {
            title: "You can't publish posts",
            description: "Ask an owner, admin or editor to publish.",
          }
        : { title: "Couldn't retry", description: "Check your connection and try again." }),
    });
  };

  const failed = profile.isError || (zone.isError && !zone.data);
  // The page waits for the attempts' first answer; once a read has failed it shows without them.
  const ready = Boolean(zone.data && brand.name && (attempts.data || attempts.failureCount > 0));
  React.useEffect(() => {
    if (refocus && ready) {
      setRefocus(false);
      focusHeading();
    }
  }, [refocus, ready, setRefocus]);

  if (failed)
    return <Failed onRetry={() => reload([zone, profile])} onRecovered={() => setRefocus(true)} />;
  if (!ready) return <Loading />;

  const publish = attempts.data ? toPublish(attempts.data, brandId) : null;
  const results: ResultsView | undefined = !live
    ? undefined
    : (metrics.isError && !metrics.data) || (clicks.isError && !clicks.data)
      ? { state: "error", onRetry: () => reload([metrics, clicks]) }
      : metrics.data && clicks.data
        ? toResults(metrics.data, clicks.data)
        : { state: "loading" };
  const shown = unknown ?? [];
  return (
    <>
      <PostDetail
        basePath=""
        brand={{ ...brand, timezone: zone.data!.timezone }}
        post={toDetail(post, photos, brand.name)}
        publish={publish}
        onReloadAttempts={attempts.isError ? () => reload([attempts]) : undefined}
        results={results}
        onRetry={
          post.variants.length > 0
            ? () => {
                returnFocus.remember();
                void send(false);
              }
            : undefined
        }
        retrying={retrying}
        canPublish={canPublish}
      />
      <AlertDialog open={unknown !== null} onOpenChange={(o) => !o && setUnknown(null)}>
        <AlertDialogContent onCloseAutoFocus={returnFocus.onCloseAutoFocus}>
          <AlertDialogHeader>
            <AlertDialogTitle>{`Check ${names(shown)} first`}</AlertDialogTitle>
            <AlertDialogDescription>
              {`We can't tell whether this post went out on ${names(shown)}. Look for it in the ${names(shown)} app${shown.length > 1 ? "s" : ""}. If it's there, don't publish again.`}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={() => void send(true)}>Publish again</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
