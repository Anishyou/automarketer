"use client";

import * as React from "react";
import { flushSync } from "react-dom";
import Link from "next/link";
import { useRouter } from "next/navigation";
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
import { api, ApiError, retryUnlessFinal } from "@/lib/api/client";
import { useMembership } from "@/lib/api/me";
import { FINISHED, useJob } from "@/lib/api/jobs";
import {
  allRemoved,
  getAttempts,
  getClicks,
  getCost,
  getMetrics,
  getPost,
  hasLiveVariant,
  publishNow,
  retryPost,
  toDetail,
  toPublish,
  toResults,
  unknownPlatforms,
  unpublish,
} from "@/lib/api/post-detail";
import type { components } from "@/lib/api/schema";
import { toView, useBrandHeader } from "@/lib/api/strategy";

type PostOut = components["schemas"]["PostOut"];
type AttemptsOut = components["schemas"]["AttemptsOut"];
type Attempts = UseQueryResult<AttemptsOut>;

const POLL_MS = 2000;
const POLL_FOR_MS = 2 * 60 * 1000;
const UNSETTLED = ["scheduled", "publishing"];
const names = (ids: Platform[]) => ids.map((id) => platform(id).short).join(" and ");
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
  // After a Retry: poll every 2 s while the post is on its way, for at most 2 minutes.
  const [pollUntil, setPollUntil] = React.useState(0);
  const poll = (status: string | undefined) =>
    Date.now() < pollUntil && UNSETTLED.includes(status ?? "") ? POLL_MS : false;
  const post = useQuery({
    queryKey: ["post", postId],
    queryFn: () => getPost(postId),
    retry: retryUnlessFinal,
    refetchInterval: (q) => poll(q.state.data?.status),
  });
  const attempts = useQuery({
    queryKey: ["post", postId, "attempts"],
    queryFn: () => getAttempts(postId),
    retry: retryUnlessFinal,
    // Its own status (the post's): the two polls settle on their own answers.
    refetchInterval: (q) => poll(q.state.data?.status),
  });
  const member = useMembership(post.data?.brand_id);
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
      canPublish={member !== undefined && member.role !== "viewer"}
      refetch={() => void Promise.all([post.refetch(), attempts.refetch()])}
      refetchPost={post.refetch}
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
  refetchPost,
  startPolling,
  refocus,
  setRefocus,
}: {
  post: PostOut;
  attempts: Attempts;
  canPublish: boolean;
  refetch: () => void;
  refetchPost: () => Promise<unknown>;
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
    retry: retryUnlessFinal,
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
    retry: retryUnlessFinal,
    queryFn: () => getMetrics(post.id),
  });
  const clicks = useQuery({
    queryKey: ["post", post.id, "clicks"],
    enabled: live,
    retry: retryUnlessFinal,
    queryFn: () => getClicks(post.id),
  });
  // What the post cost so far (FR-L6); a rewrite adds to it. Left out when it can't be read.
  const cost = useQuery({
    queryKey: ["post", post.id, "cost", post.version],
    retry: retryUnlessFinal,
    queryFn: () => getCost(post.id),
  });
  // The original of each photo (a video's MP4 and its poster), signed once per visit; a deleted
  // asset answers 404.
  // shortcut: signed URLs are not refreshed when they expire on a long visit.
  const assetIds = [
    ...new Set(
      post.variants
        .flatMap((v) => [v.asset_id, v.video ? v.poster_asset_id : null, ...v.slide_ids])
        .filter((id): id is string => !!id),
    ),
  ];
  const urls = useQueries({
    queries: assetIds.map((id) => ({
      queryKey: ["asset-url", id],
      staleTime: Infinity,
      retry: retryUnlessFinal,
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
        description: "It goes out soon. The time on this page is the latest.",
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

  // The job a rejected or generating post waits for (FR-G3, FR-F8). Once it has ended or is gone,
  // the post is read again: only a post that still waits for that job was left without a result.
  const waits = post.status === "rejected" || post.status === "generating";
  const jobId = waits ? post.pending_job_id : null;
  const job = useJob(jobId);
  const ended =
    FINISHED.includes(job.data?.status ?? "") ||
    (job.error instanceof ApiError && job.error.status === 404);
  const [checked, setChecked] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (jobId && ended && checked !== jobId) void refetchPost().then(() => setChecked(jobId));
  }, [jobId, ended, checked, refetchPost]);
  const stopped = waits && (jobId === null || (ended && checked === jobId));
  const waiting = jobId !== null && job.data !== undefined && !ended;
  const tryAgain = async () => {
    const r = await retryPost(post.id);
    if (r.ok) {
      const key = ["post", post.id];
      // A read of the old row never lands over the new job.
      await queryClient.cancelQueries({ queryKey: key, exact: true });
      queryClient.setQueryData<PostOut>(key, r.value.post);
      return true;
    }
    if (r.status === 409) {
      await refetchPost();
      toast({ title: "This post changed", description: "We've loaded its latest state." });
      return true;
    }
    toast({
      variant: "error",
      title: "Couldn't retry",
      description: r.message ?? "Check your connection and try again.",
    });
    return false;
  };

  // Remove (FR-H6): confirmed in a dialog, one platform at a time.
  const router = useRouter();
  // The platform outlives the close, so the dialog keeps its text while it animates out.
  const [confirming, setConfirming] = React.useState<Platform | null>(null);
  const [confirmOpen, setConfirmOpen] = React.useState(false);
  const [removing, setRemoving] = React.useState<Platform | null>(null);
  const removeFocus = useReturnFocus();
  // Set once the Remove button goes (a success, or a 409's refetch that drops it): the dialog may
  // close after that, and focus belongs on the h1 then.
  const removed = React.useRef(false);
  const remove = async (p: Platform) => {
    if (removing) return;
    setRemoving(p);
    const key = ["post", post.id, "attempts"];
    // Before and after the call: a read of the old row never lands over the removal.
    await queryClient.cancelQueries({ queryKey: key });
    const r = await unpublish(post.id, p);
    const name = platform(p).short;
    if (r.ok) {
      await queryClient.cancelQueries({ queryKey: key });
      queryClient.setQueryData<AttemptsOut>(
        key,
        (old) =>
          old && {
            ...old,
            items: old.items.map((i) =>
              i.unpublishable && toView(i.platform) === p
                ? { ...i, unpublished_at: r.value.unpublished_at, unpublishable: false }
                : i,
            ),
          },
      );
      setRemoving(null);
      toast({ variant: "success", title: `Removed from ${name}` });
      removed.current = true;
      focusHeading();
      return void attempts.refetch();
    }
    // Rendered at once, so the button is enabled again before it gets focus back.
    flushSync(() => setRemoving(null));
    removeFocus.onCloseAutoFocus(new Event("focus"));
    if (r.status === 409 && r.code === "publish_busy")
      return toast({
        title: "This post is being published",
        description: "Try again in a minute.",
      });
    if (r.status === 409) {
      const back = document.activeElement;
      void attempts.refetch().then(({ data }) => {
        // The answer can take the Remove button away: focus moves to the h1 before it goes.
        const still = data?.items.some((i) => i.unpublishable && toView(i.platform) === p);
        if (still) return;
        removed.current = true;
        if ([back, document.body].includes(document.activeElement)) focusHeading();
      });
    }
    if (r.status === 403)
      return toast({
        variant: "error",
        title: "You can't remove posts",
        description: "Ask an owner, admin or editor to remove posts.",
      });
    const reconnect = `/settings/social-accounts?brand=${encodeURIComponent(brandId)}`;
    toast({
      variant: "error",
      title: "Couldn't remove it",
      description: r.message ?? "Check your connection and try again.",
      ...(r.code === "account_disconnected" && {
        action: { label: "Reconnect", altText: "Reconnect", onClick: () => router.push(reconnect) },
      }),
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
        ? { ...toResults(metrics.data, clicks.data), removed: allRemoved(attempts.data!) }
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
        cost={cost.data}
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
        onRemove={(p) => {
          removeFocus.remember();
          removed.current = false;
          setConfirming(p);
          setConfirmOpen(true);
        }}
        removing={removing}
        actions={
          canPublish &&
          post.status === "needs_review" &&
          post.variants.some((v) => v.video) && (
            <Button variant="secondary" asChild>
              <Link href={`/posts/${post.id}/video`}>Change the video</Link>
            </Button>
          )
        }
        rewrite={stopped || waiting ? { waiting, onRetry: tryAgain } : undefined}
      />
      <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <AlertDialogContent
          onCloseAutoFocus={(e) => {
            if (!removed.current) return removeFocus.onCloseAutoFocus(e);
            e.preventDefault();
            focusHeading();
          }}
        >
          {confirming && (
            <>
              <AlertDialogHeader>
                <AlertDialogTitle>{`Remove this post from ${platform(confirming).short}?`}</AlertDialogTitle>
                <AlertDialogDescription>
                  {`We delete it on ${platform(confirming).short}. You can't undo this.`}
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>Cancel</AlertDialogCancel>
                <AlertDialogAction variant="destructive" onClick={() => void remove(confirming)}>
                  {`Remove from ${platform(confirming).short}`}
                </AlertDialogAction>
              </AlertDialogFooter>
            </>
          )}
        </AlertDialogContent>
      </AlertDialog>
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
