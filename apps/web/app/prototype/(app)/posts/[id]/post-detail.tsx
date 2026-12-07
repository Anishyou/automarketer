"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { platform, type Platform } from "@/components/brand/types";
import { platformText } from "@/components/post/platform-preview";
import { PostDetail as SharedPostDetail } from "@/components/post/post-detail";
import {
  statusLabel,
  statusVariant,
  type Post,
  type PostDetailView,
  type PostStatus,
  type PublishView,
  type ResultsView,
} from "@/components/post/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import type { HeaderBrand } from "../../brands/[id]/brand-header";

type Brand = HeaderBrand & { timezone: string };

const stateLabels: Record<PostStatus, string> = { ...statusLabel, failed: "Failed publish" };
const names = (ids: Platform[]) => ids.map((id) => platform(id).short).join(" and ");

// The fixture post as the shared screen's view: captions composed here, one slot time for all.
function view(post: Post, handles: Partial<Record<Platform, string>>, brandName: string) {
  const published = post.status === "published";
  const lastFail = [...post.attempts].reverse().find((a) => !a.ok);
  const detail: PostDetailView = {
    id: post.id,
    brandId: post.brandId,
    startsAt: post.at,
    status: post.status,
    badge: { label: statusLabel[post.status], variant: statusVariant[post.status] },
    caption: `${post.pillar}, ${post.format.toLowerCase()}`,
    variants: post.platforms.map((id) => ({
      platform: id,
      caption: platformText(id, post.variants?.[id] ?? post.caption, post.hashtags),
      photo: post.photo,
      // A real video post has one variant; this fixture plays its clip on Instagram only.
      ...(id === "instagram" && post.clip && { video: post.clip }),
      ai: false,
      handle: handles[id] ?? brandName,
    })),
  };
  const publish: PublishView = {
    when: {
      label: published ? "Went out" : post.status === "failed" ? "Was due" : "Goes out",
      at: post.at,
    },
    live: published && post.liveUrl ? [{ platform: post.platforms[0], url: post.liveUrl }] : [],
    unlinked: published && !post.liveUrl ? post.platforms : [],
    takeDown: [],
    removable: [],
    removed: [],
    exports: [],
    failure:
      post.status === "failed" && lastFail
        ? {
            title: `Couldn't publish to ${platform(lastFail.platform).short}`,
            description: `${lastFail.reason ?? ""} Retry now, or move the post to another day in the calendar.`,
            reconnect: null,
          }
        : null,
    attempts: post.attempts.map((a, i) => ({
      id: String(i),
      platform: a.platform,
      at: a.at,
      round: 1,
      outcome: a.ok ? "published" : "failed",
      message: a.reason ?? null,
    })),
  };
  const results: ResultsView | undefined = published
    ? {
        state: "ready",
        tiles: post.metrics
          ? [
              { label: "Reach", value: post.metrics.reach },
              { label: "Likes", value: post.metrics.likes },
              { label: "Clicks", value: post.metrics.clicks },
            ]
          : [],
        notes: [],
        removed: false,
      }
    : undefined;
  return { detail, publish, results };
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
  const { detail, publish, results } = view(post, handles, brand.name);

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
    <>
      <SharedPostDetail
        basePath="/prototype"
        brand={brand}
        post={detail}
        publish={publish}
        results={results}
        history={post.history}
        onRetry={retry}
        retrying={retrying}
        noLink={(ids) => `Live on ${names(ids)}. The link appears here in a minute.`}
        actions={
          post.video && (
            <Button variant="secondary" asChild>
              <Link href={`/prototype/posts/${post.id}/video`}>Video preview</Link>
            </Button>
          )
        }
      />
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
    </>
  );
}
