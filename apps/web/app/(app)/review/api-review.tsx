"use client";

import * as React from "react";
import {
  useInfiniteQuery,
  useQueries,
  useQuery,
  useQueryClient,
  type InfiniteData,
} from "@tanstack/react-query";
import { ReviewQueue } from "@/components/post/review-queue";
import type { Answer, ReviewBrand } from "@/components/post/types";
import { useToast } from "@/components/ui/toast";
import { toAsset } from "@/lib/api/assets";
import { api, ApiError } from "@/lib/api/client";
import { useJob } from "@/lib/api/jobs";
import { toPostEdit, toReviewPost } from "@/lib/api/review";
import type { components } from "@/lib/api/schema";

type PostOut = components["schemas"]["PostOut"];
type Page = components["schemas"]["ReviewQueueOut"];
type Data = InfiniteData<Page, string | null>;
type Key = readonly unknown[];
type Envelope = { error?: { code?: string; message?: string; details?: unknown } } | undefined;

const HEX = /^#[0-9a-f]{6}$/i;
const FINISHED = ["succeeded", "dead", "cancelled"];

// One API call as an Answer: the mapped data, or the error envelope (status 0 when it failed).
async function call<T, V>(
  run: () => Promise<{ data?: T; error?: unknown; response: Response }>,
  ok: (data: T) => V,
): Promise<Answer<V>> {
  try {
    const { data, error, response } = await run();
    if (data !== undefined) return { ok: true, value: ok(data) };
    const e = (error as Envelope)?.error;
    return {
      ok: false,
      status: response.status,
      code: e?.code,
      message: e?.message,
      details: e?.details,
    };
  } catch {
    return { ok: false, status: 0 };
  }
}

// Follows a job (FR-K2) until it ends, whatever its outcome, or is gone.
function JobWatch({ jobId, onDone }: { jobId: string; onDone: () => void }) {
  const job = useJob(jobId);
  const ended =
    FINISHED.includes(job.data?.status ?? "") ||
    (job.error instanceof ApiError && job.error.status === 404);
  const done = React.useRef(onDone);
  React.useEffect(() => {
    done.current = onDone;
  });
  React.useEffect(() => {
    if (ended) done.current();
  }, [ended]);
  return null;
}

// The review queue on the API (FR-G1..G3): the first membership's workspace, 50 posts a page,
// brand names and colours from each brand's profile and times in the zone `waiting` gives.
// Decisions change the loaded pages in place, so decided posts stay listed this visit.
export function ApiReview() {
  const queryClient = useQueryClient();
  const { show: toast } = useToast();
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/me");
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  const workspace = me.data?.memberships[0]?.workspace_id;
  const [filter, setFilter] = React.useState<string | null>(null);
  const key: Key = ["review-queue", workspace, filter];
  const queue = useInfiniteQuery({
    queryKey: key,
    enabled: Boolean(workspace),
    initialPageParam: null as string | null,
    getNextPageParam: (last: Page) => last.next_cursor,
    // A refetch would drop the posts decided this visit; Try again and paging are the reloads.
    staleTime: Infinity,
    gcTime: 0,
    refetchOnWindowFocus: false,
    retry: false,
    // While another filter loads, the filter row keeps the last counts; its posts are not shown.
    placeholderData: (previous) => previous,
    queryFn: async ({ pageParam }) => {
      const { data, error, response } = await api.GET(
        "/v1/workspaces/{workspace_id}/review-queue",
        {
          params: {
            path: { workspace_id: workspace! },
            query: {
              limit: 50,
              ...(filter && { brand_id: filter }),
              ...(pageParam && { cursor: pageParam }),
            },
          },
        },
      );
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });

  const loaded = queue.data && !queue.isPlaceholderData;
  const pages = (loaded && queue.data?.pages) || [];
  const waiting = queue.data?.pages.at(-1)?.waiting ?? [];
  const seen = new Set<string>();
  const items = pages
    .flatMap((p) => p.items)
    .filter((p) => !seen.has(p.id) && Boolean(seen.add(p.id)));
  const brandIds = [
    ...new Set([...waiting.map((w) => w.brand_id), ...items.map((p) => p.brand_id)]),
  ];
  const profiles = useQueries({
    queries: brandIds.map((id) => ({
      queryKey: ["profile", id],
      queryFn: async () => {
        const { data, error, response } = await api.GET("/v1/brands/{brand_id}/profile", {
          params: { path: { brand_id: id } },
        });
        if (!data) throw new ApiError(response.status, error);
        return data;
      },
    })),
  });
  const zones = new Map(waiting.map((w) => [w.brand_id, w.timezone]));
  const brands: ReviewBrand[] = brandIds.map((id, i) => {
    const profile = profiles[i];
    const fields = profile?.data?.fields;
    return {
      id,
      // A failed profile reads "Brand" and the queue still works.
      name: fields ? fields.name.value : profile?.isError ? "Brand" : null,
      logo: null,
      colour: fields?.colours.value.find((c) => HEX.test(c)) ?? null,
      timezone: zones.get(id) ?? "UTC",
    };
  });
  const brandOf = (id: string) => brands.find((b) => b.id === id);
  const view = (p: PostOut) =>
    toReviewPost(
      p,
      brandOf(p.brand_id) ?? {
        id: p.brand_id,
        name: null,
        logo: null,
        colour: null,
        timezone: "UTC",
      },
    );

  // Replaces (or with null drops) a post in the pages it was loaded into, and moves the brand's
  // waiting count with it.
  const replace = (k: Key, id: string, post: PostOut | null) =>
    queryClient.setQueryData<Data>(k, (d) => {
      const old = d?.pages.flatMap((p) => p.items).find((p) => p.id === id);
      if (!d || !old) return d;
      const delta =
        (post?.status === "needs_review" ? 1 : 0) - (old.status === "needs_review" ? 1 : 0);
      return {
        ...d,
        pages: d.pages.map((p, i) => ({
          ...p,
          items: post
            ? p.items.map((x) => (x.id === id ? post : x))
            : p.items.filter((x) => x.id !== id),
          waiting:
            i === d.pages.length - 1
              ? p.waiting.map((w) =>
                  w.brand_id === old.brand_id ? { ...w, count: w.count + delta } : w,
                )
              : p.waiting,
        })),
      };
    });
  // A post that answers 404 is gone from the list.
  const dropGone =
    <V,>(k: Key, id: string) =>
    (r: Answer<V>) => {
      if (!r.ok && r.status === 404) replace(k, id, null);
      return r;
    };
  const path = (id: string) => ({ params: { path: { post_id: id } } });

  const [wanted, setWanted] = React.useState<string[]>([]);
  const wantPhoto = React.useCallback(
    (id: string) => setWanted((w) => (w.includes(id) ? w : [...w, id])),
    [],
  );
  // The original of each photo shown, signed once per visit; a deleted asset answers 404.
  // shortcut: signed URLs are not refreshed when they expire on a long visit.
  const urls = useQueries({
    queries: wanted.map((id) => ({
      queryKey: ["asset-url", id],
      staleTime: Infinity,
      retry: (n: number, e: Error) => !(e instanceof ApiError && e.status < 500) && n < 3,
      queryFn: async () => {
        const { data, error, response } = await api.GET("/v1/assets/{asset_id}/url", {
          params: { path: { asset_id: id } },
        });
        if (!data) throw new ApiError(response.status, error);
        return data.url;
      },
    })),
  });
  const photos: Record<string, string | null> = {};
  wanted.forEach((id, i) => {
    const u = urls[i];
    if (u?.data) photos[id] = u.data;
    else if (u?.error instanceof ApiError && u.error.status === 404) photos[id] = null;
  });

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

  const more =
    loaded && queue.hasNextPage
      ? {
          loading: queue.isFetchingNextPage,
          load: async () => {
            const k = key;
            const r = await queue.fetchNextPage();
            if (!r.error) return;
            // The page link went stale (its post is gone): start again from the first page.
            if (r.error instanceof ApiError && r.error.code === "invalid_cursor")
              return void queryClient.resetQueries({ queryKey: k });
            toast({
              variant: "error",
              title: "Couldn't load more posts",
              description: "Check your connection and try again.",
            });
          },
        }
      : null;

  return (
    <ReviewQueue
      posts={items.map(view)}
      brands={brands}
      waiting={waiting.map((w) => ({ brandId: w.brand_id, count: w.count }))}
      filter={filter}
      onFilter={setFilter}
      load={loaded ? "ready" : queue.isError ? "error" : "loading"}
      onRetry={() => void queue.refetch()}
      more={more}
      now={Date.now}
      approve={(p) => {
        const k = key;
        return call(
          () =>
            api.POST("/v1/posts/{post_id}/approve", {
              ...path(p.id),
              body: { base_version: p.version },
            }),
          (d) => (replace(k, p.id, d), view(d)),
        ).then(dropGone(k, p.id));
      }}
      reject={(p, reasons, note) => {
        const k = key;
        return call(
          () =>
            api.POST("/v1/posts/{post_id}/reject", {
              ...path(p.id),
              body: { base_version: p.version, reasons, ...(note !== null && { note }) },
            }),
          (d) => (replace(k, p.id, d), view(d)),
        ).then(dropGone(k, p.id));
      }}
      undo={(p) => {
        const k = key;
        return call(
          () => api.POST("/v1/posts/{post_id}/undo", path(p.id)),
          (d) => (replace(k, p.id, d.post), { post: view(d.post), jobId: d.job_id }),
        ).then(dropGone(k, p.id));
      }}
      retryCheck={(p) => {
        const k = key;
        return call(
          () => api.POST("/v1/posts/{post_id}/retry", path(p.id)),
          (d) => (replace(k, p.id, d.post), { post: view(d.post), jobId: d.job_id }),
        ).then(dropGone(k, p.id));
      }}
      save={(p, opened, draft) => {
        const k = key;
        // `variants` is left out when only the time changed; the schema marks it required.
        const body = toPostEdit(
          opened,
          draft,
          p.brand.timezone,
        ) as components["schemas"]["PostEditIn"];
        return call(
          () => api.PATCH("/v1/posts/{post_id}", { ...path(p.id), body }),
          (d) => (replace(k, p.id, d.post), { post: view(d.post), jobId: d.job_id }),
        ).then(dropGone(k, p.id));
      }}
      refetch={async (id) => {
        const k = key;
        const r = await call(
          () => api.GET("/v1/posts/{post_id}", path(id)),
          (d) => replace(k, id, d),
        );
        dropGone(k, id)(r);
      }}
      JobWatch={JobWatch}
      photos={photos}
      wantPhoto={wantPhoto}
      loadPhotos={loadPhotos}
      basePath=""
    />
  );
}
