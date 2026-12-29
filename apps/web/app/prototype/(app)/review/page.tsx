"use client";

import * as React from "react";
import { fromZonedTime } from "date-fns-tz";
import { compose } from "@/components/post/edit-form";
import { ReviewQueue } from "@/components/post/review-queue";
import type {
  Alternative,
  Changed,
  ReviewBrand,
  ReviewFlag,
  ReviewPost,
  ReviewStatus,
} from "@/components/post/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { assets } from "@/mocks/assets";
import { brands } from "@/mocks/brands";
import { clientComment } from "@/mocks/client-links";
import { NOW } from "@/mocks/now";
import { slideshowClip } from "@/mocks/posts";
import { reviewPosts } from "@/mocks/review";

type Show = "queue" | "done" | "loading" | "error" | "blocked" | "video";

const reviewBrands: ReviewBrand[] = brands.map((b) => ({
  id: b.id,
  name: b.name,
  logo: b.logo,
  colour: b.colour,
  timezone: b.timezone,
}));
// Fixture photos are library assets; one not in the library is its own id.
const photos: Record<string, string> = Object.fromEntries([
  ...assets.flatMap((a) => (a.src ? [[a.id, a.src]] : [])),
  ...reviewPosts.flatMap((p) => [p.photo.src, ...(p.slides ?? [])].map((src) => [src, src])),
  [slideshowClip.src, slideshowClip.src],
]);
const assetOf = (src: string) => assets.find((a) => a.src === src)?.id ?? src;
const RECHECK: ReviewFlag = {
  level: "block",
  code: "recheck_pending",
  message: "Checking your changes. Try again in a moment.",
  match: null,
};
const BANNED: ReviewFlag = {
  level: "block",
  code: "banned_word",
  message: "Uses a banned word.",
  match: "nothing to prove",
};

const fixtures = (show: Show): ReviewPost[] =>
  reviewPosts.map((p, i) => ({
    id: p.id,
    brand: reviewBrands.find((b) => b.id === p.brandId)!,
    status: "needs_review",
    version: 1,
    pendingJobId: null,
    startsAt: p.at,
    autoApproveAt: p.autoApproveAt ?? null,
    comments: p.id === clientComment.postId ? [clientComment] : [],
    pillar: p.pillar,
    whyNow: p.why,
    // "A video post": the first post as a rendered video, which goes out on one platform.
    variants: (show === "video" && i === 0 ? p.platforms.slice(0, 1) : p.platforms).map(
      (platform) => ({
        platform,
        text: p.caption,
        hashtags: p.hashtags,
        caption: compose(p.caption, p.hashtags),
        altText: p.altText ?? p.photo.alt,
        firstComment: platform === "instagram" ? (p.firstComment ?? null) : null,
        ...(show === "video" && i === 0
          ? {
              assetId: slideshowClip.src,
              video: true,
              posterAssetId: assetOf(slideshowClip.poster),
            }
          : { assetId: assetOf(p.photo.src), video: false, posterAssetId: null }),
        slideIds:
          platform === "google_business" || (show === "video" && i === 0)
            ? []
            : (p.slides ?? []).map(assetOf),
        visualSource: p.visualSource ?? "owner",
        aiGenerated: p.aiGenerated ?? false,
        visualReason: p.visualReason ?? "",
        flags: [...(p.flags ?? []), ...(show === "blocked" && i === 0 ? [BANNED] : [])],
      }),
    ),
  }));

// A check finishes 1.5 s after it starts.
function JobWatch({ onDone }: { jobId: string; onDone: () => void }) {
  const done = React.useRef(onDone);
  React.useEffect(() => {
    done.current = onDone;
  });
  React.useEffect(() => {
    const t = setTimeout(() => done.current(), 1500);
    return () => clearTimeout(t);
  }, []);
  return null;
}

const otherCaptions = [
  "One counter, eight seats, and a chef who remembers your order. See you tonight.",
  "You could cook at home. Or you could sit down, look up, and have it handed to you.",
  "Fresh in this morning, on the counter by six. The good seats go first.",
];

// The review queue on fixtures: decisions and edits succeed locally, a saved change is checked
// for 1.5 s, and the Prototype states pill shows the other states.
export default function ReviewPage() {
  const [show, setShow] = React.useState<Show>("queue");
  const [posts, setPostsState] = React.useState(() => fixtures("queue"));
  const [filter, setFilter] = React.useState<string | null>(null);
  const latest = React.useRef(posts);
  const jobs = React.useRef(0);
  const setPosts = (next: ReviewPost[]) => {
    latest.current = next;
    setPostsState(next);
  };
  // Changes one post and answers with it, as the API would.
  const change = async (id: string, f: (p: ReviewPost) => ReviewPost) => {
    const next = f(latest.current.find((p) => p.id === id)!);
    setPosts(latest.current.map((p) => (p.id === id ? next : p)));
    return next;
  };
  const decide = (status: ReviewStatus) => async (p: ReviewPost) => ({
    ok: true as const,
    value: await change(p.id, (x) => ({
      ...x,
      status,
      version: x.version + 1,
      autoApproveAt: null,
    })),
  });
  // A change the brand-safety check looks at again.
  const checked = async (id: string, f: (p: ReviewPost) => ReviewPost) => {
    const jobId = `check-${++jobs.current}`;
    const post = await change(id, (x) => {
      const y = f(x);
      return {
        ...y,
        version: x.version + 1,
        autoApproveAt: null,
        pendingJobId: jobId,
        variants: y.variants.map((v) => ({
          ...v,
          flags: [...v.flags.filter((g) => g.code !== "moderation_failed"), RECHECK],
        })),
      };
    });
    return { ok: true as const, value: { post, jobId } as Changed };
  };

  const listed = show === "done" ? [] : posts.filter((p) => !filter || p.brand.id === filter);
  const waiting = reviewBrands.map((b) => ({
    brandId: b.id,
    count:
      show === "done"
        ? 0
        : posts.filter((p) => p.brand.id === b.id && p.status === "needs_review").length,
  }));

  return (
    <ReviewQueue
      posts={listed}
      brands={reviewBrands}
      waiting={waiting}
      filter={filter}
      onFilter={setFilter}
      load={show === "loading" ? "loading" : show === "error" ? "error" : "ready"}
      onRetry={() => setShow("queue")}
      more={null}
      now={() => Date.parse(NOW)}
      approve={decide("approved")}
      reject={decide("rejected")}
      rewrite={decide("rejected")}
      alternatives={async (p, platform, kind) => {
        await new Promise((r) => setTimeout(r, 1500));
        const v = p.variants.find((x) => x.platform === platform)!;
        const other = (id: string, extra: Partial<Alternative>): Alternative => ({
          id,
          text: "",
          hashtags: v.hashtags,
          firstComment: v.firstComment,
          assetId: null,
          altText: "",
          ai: false,
          ...extra,
        });
        return {
          ok: true,
          value:
            kind === "caption"
              ? otherCaptions.map((text, i) => other(`caption-${i}`, { text }))
              : assets
                  .filter(
                    (a) =>
                      a.brandId === p.brand.id &&
                      a.type === "image" &&
                      a.src &&
                      a.id !== v.assetId &&
                      !v.slideIds.includes(a.id),
                  )
                  .slice(0, 3)
                  .map((a) => other(`photo-${a.id}`, { assetId: a.id, altText: a.alt })),
        };
      }}
      undo={async (p) => ({
        ok: true,
        value: {
          post: await change(p.id, (x) => ({
            ...x,
            status: "needs_review",
            version: x.version + 1,
          })),
          jobId: null,
        },
      })}
      save={(p, opened, draft) =>
        checked(p.id, (x) => ({
          ...x,
          startsAt:
            draft.date === opened.date && draft.time === opened.time
              ? x.startsAt
              : fromZonedTime(`${draft.date}T${draft.time}:00`, x.brand.timezone).toISOString(),
          variants: x.variants.map((v) => {
            if (v.platform !== draft.platform) return v;
            const text = draft.text.trim();
            return {
              ...v,
              text,
              hashtags: draft.hashtags,
              caption: compose(text, draft.hashtags),
              firstComment: draft.firstComment?.trim() || null,
              assetId: draft.assetId,
              slideIds: draft.slideIds,
              altText: draft.altText,
              // A picked photo replaces the video, as the real PATCH answers.
              ...(draft.assetId !== v.assetId && { video: false, posterAssetId: null }),
            };
          }),
        }))
      }
      retryCheck={(p) => checked(p.id, (x) => x)}
      refetch={async (id) => {
        // The check passed, so its flag goes.
        await change(id, (x) => ({
          ...x,
          pendingJobId: null,
          variants: x.variants.map((v) => ({
            ...v,
            flags: v.flags.filter((f) => f.code !== "recheck_pending"),
          })),
        }));
        return true;
      }}
      JobWatch={JobWatch}
      photos={photos}
      wantPhoto={() => {}}
      loadPhotos={async (brandId) => ({
        items: assets.filter((a) => a.brandId === brandId),
        next: null,
      })}
      basePath="/prototype"
      brandsHref="/prototype/brands"
    >
      <PrototypeStates hint="See the queue with posts waiting, every post decided, loading, a load error, a post the brand-safety check blocked, or a video post.">
        <PrototypeShow
          value={show}
          options={[
            { value: "queue", label: "3 posts waiting" },
            { value: "done", label: "All caught up" },
            { value: "loading", label: "Loading" },
            { value: "error", label: "Load error" },
            { value: "blocked", label: "A blocked post" },
            { value: "video", label: "A video post" },
          ]}
          onChange={(v) => {
            setShow(v);
            setFilter(null);
            setPosts(fixtures(v));
          }}
        />
      </PrototypeStates>
    </ReviewQueue>
  );
}
