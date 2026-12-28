"use client";

import * as React from "react";
import Link from "next/link";
import { useQueries, useQuery } from "@tanstack/react-query";
import { TryAgainBanner } from "@/components/post/post-detail";
import type { VideoEdit, VideoScene } from "@/components/post/types";
import { VideoEditor, type RenderState } from "@/components/post/video-editor";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { toAsset } from "@/lib/api/assets";
import { api, ApiError, retryUnlessFinal } from "@/lib/api/client";
import { FINISHED, useJob } from "@/lib/api/jobs";
import { meQuery, useMembership } from "@/lib/api/me";
import { getPost } from "@/lib/api/post-detail";
import { useBrandHeader } from "@/lib/api/strategy";
import { getFrame, getVideo, renderVideo, toVideoEdit } from "@/lib/api/video";

const TYPING_MS = 500;
const POLL_MS = 2000;

// The scene as the API draws it, asked for once the typing stops; the last one stays meanwhile.
function Frame({
  postId,
  template,
  scene,
}: {
  postId: string;
  template: string;
  scene: VideoScene;
}) {
  const [asked, setAsked] = React.useState({ template, scene });
  React.useEffect(() => {
    const t = setTimeout(() => setAsked({ template, scene }), TYPING_MS);
    return () => clearTimeout(t);
  }, [template, scene]);
  const frame = useQuery({
    queryKey: ["video-frame", postId, asked.template, asked.scene.assetId, asked.scene.caption],
    queryFn: () => getFrame(postId, asked.template, asked.scene),
    staleTime: Infinity,
    retry: retryUnlessFinal,
    placeholderData: (previous) => previous,
  });
  if (frame.isError)
    return (
      <p className="flex size-full items-center justify-center p-4 text-center text-caption text-muted-foreground">
        Couldn&apos;t draw this scene.
      </p>
    );
  if (!frame.data) return <Skeleton className="size-full" />;
  return (
    // eslint-disable-next-line @next/next/no-img-element -- a data URL
    <img
      src={frame.data}
      alt={scene.caption || "A photo without words"}
      className="size-full object-cover"
    />
  );
}

// The video page on the API (FR-F3, FR-F7): GET …/video, a drawn frame per scene, and rendering
// again, which follows the post's job until the post waits for review again.
export function ApiVideo({ postId }: { postId: string }) {
  const { show: toast } = useToast();
  const post = useQuery({
    queryKey: ["post", postId],
    queryFn: () => getPost(postId),
    retry: retryUnlessFinal,
  });
  const generating = post.data?.status === "generating";
  const jobId = generating ? post.data!.pending_job_id : null;
  const job = useJob(jobId);
  const ended =
    FINISHED.includes(job.data?.status ?? "") ||
    (job.error instanceof ApiError && job.error.status === 404);
  // The post moves on with its job, or a little later when the job was cancelled in the queue.
  const { refetch } = post;
  React.useEffect(() => {
    if (!ended) return;
    void refetch();
    const t = setInterval(() => void refetch(), POLL_MS);
    return () => clearInterval(t);
  }, [ended, refetch]);

  const assetId = post.data?.variants[0]?.asset_id ?? null;
  const video = useQuery({
    queryKey: ["post", postId, "video", assetId],
    enabled: post.data !== undefined,
    queryFn: () => getVideo(postId),
    retry: retryUnlessFinal,
    placeholderData: (previous) => previous,
  });
  const brand = useBrandHeader(post.data?.brand_id ?? "");
  const member = useMembership(post.data?.brand_id);
  const me = useQuery(meQuery);

  // What this visit's render became: another video, or the reason the earlier one stays.
  const [asked, setAsked] = React.useState<{ version: number; assetId: string | null } | null>(
    null,
  );
  const [done, setDone] = React.useState<RenderState>({ state: "idle" });
  const reason = post.data?.variants[0]?.visual_reason ?? "";
  React.useEffect(() => {
    // An older read of the post says nothing about this render.
    if (!asked || !post.data || post.data.version < asked.version) return;
    if (post.data.status === "generating") return;
    setAsked(null);
    if (assetId === asked.assetId)
      return setDone({ state: "stopped", title: "The video wasn't changed", description: reason });
    setDone({ state: "rendered" });
    toast({
      variant: "success",
      title: "Video rendered",
      description: "The post waits for your review.",
    });
  }, [asked, post.data, assetId, reason, toast]);

  const [wanted, setWanted] = React.useState<string[]>([]);
  const wantPhoto = React.useCallback(
    (id: string) => setWanted((w) => (w.includes(id) ? w : [...w, id])),
    [],
  );
  // shortcut: signed URLs are not refreshed when they expire on a long visit.
  const urls = useQueries({
    queries: wanted.map((id) => ({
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
  wanted.forEach((id, i) => {
    const e = urls[i]?.error;
    photos[id] = urls[i]?.data ?? (e instanceof ApiError && e.status === 404 ? null : undefined);
  });

  const back = { href: `/posts/${postId}`, label: "Post" };
  const plain = (body: React.ReactNode) => (
    <div className="flex flex-col items-start gap-4">
      <h1 tabIndex={-1} className="text-display">
        Video preview
      </h1>
      {body}
    </div>
  );
  const toPost = (
    <Button variant="secondary" asChild>
      <Link href={back.href}>Go to the post</Link>
    </Button>
  );
  if (post.error instanceof ApiError && post.error.status === 404)
    return plain(
      <>
        <p className="text-body">We can&apos;t find this post.</p>
        <Button variant="secondary" asChild>
          <Link href="/review">Go to review</Link>
        </Button>
      </>,
    );
  const failed = [post, video].filter((q) => q.isError && q.data === undefined);
  if (failed.length > 0)
    return plain(
      <TryAgainBanner
        title="Couldn't load this video"
        description="Check your connection and try again."
        onRetry={async () =>
          (await Promise.all(failed.map((q) => q.refetch()))).every((r) => !r.isError)
        }
      />,
    );
  if (!post.data || video.data === undefined || !brand.name)
    return (
      <div aria-busy="true" className="flex flex-col gap-8">
        <span className="sr-only">Loading</span>
        <Skeleton className="h-16 w-64" />
        <div className="grid gap-8 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
          <Skeleton className="aspect-[9/16] max-w-64 rounded-2xl" />
          <Skeleton className="h-80 rounded-xl" />
        </div>
      </div>
    );
  if (video.data === null)
    return plain(
      generating ? (
        <Banner title="The video is being made" description="This page updates when it's ready." />
      ) : (
        <>
          <p className="text-body">This post has no video to change.</p>
          {toPost}
        </>
      ),
    );

  const send = async (edit: VideoEdit) => {
    const r = await renderVideo(postId, post.data!.version, edit);
    if (r.ok) {
      setAsked({ version: r.value.version, assetId });
      setDone({ state: "idle" });
      await post.refetch();
      return;
    }
    if (r.status === 409) {
      await post.refetch();
      return void toast({
        title: "This post changed",
        description: "We've loaded its latest state. Try again.",
      });
    }
    toast({
      variant: "error",
      title: "Couldn't render the video",
      description:
        r.code === "asset_not_usable"
          ? "One of the photos can't be used. Choose another one."
          : "Check your connection and try again.",
    });
  };
  const loadPhotos = async (brandId: string, cursor: string | null) => {
    const { data, error, response } = await api.GET("/v1/brands/{brand_id}/assets", {
      params: { path: { brand_id: brandId }, query: { limit: 100, ...(cursor && { cursor }) } },
    });
    if (!data) throw new ApiError(response.status, error);
    return {
      items: await Promise.all(data.items.map((a) => toAsset(a, me.data?.id))),
      next: data.next_cursor,
    };
  };
  const locked =
    member?.role === "viewer"
      ? "Ask an owner, admin or editor to change the video."
      : post.data.status !== "needs_review" && !generating
        ? "Only the video of a post that needs review can be changed."
        : undefined;
  return (
    <VideoEditor
      basePath=""
      brand={brand}
      back={back}
      aspect={video.data.aspect}
      templates={video.data.templates}
      video={toVideoEdit(video.data)}
      photos={photos}
      wantPhoto={wantPhoto}
      frame={(template, scene) => <Frame postId={postId} template={template} scene={scene} />}
      render={generating ? { state: "rendering", progress: job.data?.progress ?? 0 } : done}
      onRender={send}
      onCancel={() => {
        if (jobId)
          api
            .POST("/v1/jobs/{job_id}/cancel", { params: { path: { job_id: jobId } } })
            .catch(() => {});
      }}
      locked={locked}
      loadPhotos={loadPhotos}
    />
  );
}
