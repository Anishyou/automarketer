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
import { Banner } from "@/components/ui/banner";
import { useToast } from "@/components/ui/toast";
import { toAsset } from "@/lib/api/assets";
import { api, ApiError, retryUnlessFinal } from "@/lib/api/client";
import { meQuery, useMembership } from "@/lib/api/me";
import { useJob, waitForJob } from "@/lib/api/jobs";
import { toAlternative, toPostEdit, toReviewPost } from "@/lib/api/review";
import type { components } from "@/lib/api/schema";
import { toApi } from "@/lib/api/strategy";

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

const at = (p: PostOut) => Date.parse(p.starts_at);
// The API's page order, (starts_at, id).
const before = (a: PostOut, b: PostOut) => at(a) < at(b) || (at(a) === at(b) && a.id < b.id);
const waits = (p: PostOut | null | undefined) => (p?.status === "needs_review" ? 1 : 0);
// The next page starts after the cursor post's current time, so a cursor post moved later would
// skip the posts between: the page's last post still in range carries the cursor on (the list
// drops posts it already has).
const cursorOf = (page: Page, old: PostOut | undefined, post: PostOut | null) => {
  if (!old || !post || page.next_cursor !== old.id || at(post) <= at(old)) return page.next_cursor;
  return (
    page.items.filter((x) => x.id !== old.id && !before(old, x)).at(-1)?.id ?? page.next_cursor
  );
};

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

// The review queue on the API (FR-G1..G3): the workspace of the brand the switcher
// shows, 50 posts a page, brand names and colours from each brand's profile and times in the zone `waiting` gives (any
// page's: a brand drops out of `waiting` once nothing of it waits). Decisions change the loaded
// pages in place, so decided posts stay listed this visit.
export function ApiReview() {
  const workspace = useMembership()?.workspace_id;
  return <Queue key={workspace} workspace={workspace} />;
}

function Queue({ workspace }: { workspace: string | undefined }) {
  const queryClient = useQueryClient();
  const { show: toast } = useToast();
  const me = useQuery(meQuery);
  const [filter, setFilter] = React.useState<string | null>(null);
  const key: Key = ["review-queue", workspace, filter];
  // An answer that comes after the filter changed is written to the list on screen now.
  const shownKey = React.useRef(key);
  React.useEffect(() => {
    shownKey.current = key;
  });
  // Writes made while "Show more posts" loads: that fetch puts back the pages it started from.
  const lateWrites = React.useRef<Map<string, PostOut | null> | null>(null);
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
      retry: false, // a failed profile reads "Brand" at once
      queryFn: async () => {
        const { data, error, response } = await api.GET("/v1/brands/{brand_id}/profile", {
          params: { path: { brand_id: id } },
        });
        if (!data) throw new ApiError(response.status, error);
        return data;
      },
    })),
  });
  const zones = new Map(
    queue.data?.pages.flatMap((p) => p.waiting.map((w) => [w.brand_id, w.timezone] as const)),
  );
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

  // Replaces (or with null drops) a post in the list on screen, and moves the brand's waiting
  // count with it (`count` false when putting back a write that a page fetch dropped).
  const replace = (id: string, post: PostOut | null, count = true) => {
    lateWrites.current?.set(id, post);
    const k = shownKey.current;
    queryClient.setQueryData<Data>(k, (d) => {
      if (!d) return d;
      const old = d.pages.flatMap((p) => p.items).find((p) => p.id === id);
      // A post undone after the filter changed comes into the list it belongs to.
      const joins =
        !old && post?.status === "needs_review" && (k[2] === null || k[2] === post.brand_id);
      const brand = old?.brand_id ?? post?.brand_id;
      if (!brand || (!old && !joins)) return d;
      const delta = count ? waits(post) - waits(old) : 0;
      const last = d.pages.length - 1;
      const first = joins ? d.pages.findIndex((p) => p.items.some((x) => before(post, x))) : -1;
      const into = !joins ? -1 : first < 0 ? last : first;
      const pages = d.pages.map((p, i) => {
        let items = post
          ? p.items.map((x) => (x.id === id ? post : x))
          : p.items.filter((x) => x.id !== id);
        if (i === into && post) {
          const n = items.findIndex((x) => before(post, x));
          items = n < 0 ? [...items, post] : [...items.slice(0, n), post, ...items.slice(n)];
        }
        return { ...p, items, next_cursor: cursorOf(p, old, post) };
      });
      const waiting = pages[last].waiting;
      pages[last] = {
        ...pages[last],
        waiting: waiting.some((w) => w.brand_id === brand)
          ? waiting.map((w) => (w.brand_id === brand ? { ...w, count: w.count + delta } : w))
          : delta > 0
            ? [...waiting, { brand_id: brand, count: delta, timezone: zones.get(brand) ?? "UTC" }]
            : waiting,
      };
      return { ...d, pages };
    });
  };
  // A post that answers 404 is gone from the list.
  const dropGone =
    <V,>(id: string) =>
    (r: Answer<V>) => {
      if (!r.ok && r.status === 404) replace(id, null);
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
            lateWrites.current = new Map();
            const r = await queue.fetchNextPage();
            const late = lateWrites.current;
            lateWrites.current = null;
            late.forEach((post, id) => replace(id, post, false));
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

  // Signed in without a workspace: nothing can wait for review.
  if (me.data?.memberships.length === 0)
    return (
      <div className="flex flex-col gap-6">
        <h1 className="text-display">Review</h1>
        <Banner
          variant="info"
          title="You're not in a workspace yet"
          description="Ask a workspace owner to invite you, then posts to review show up here."
        />
      </div>
    );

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
        return call(
          () =>
            api.POST("/v1/posts/{post_id}/approve", {
              ...path(p.id),
              body: { base_version: p.version },
            }),
          (d) => (replace(p.id, d), view(d)),
        ).then(dropGone(p.id));
      }}
      reject={(p, reasons, note) => {
        return call(
          () =>
            api.POST("/v1/posts/{post_id}/reject", {
              ...path(p.id),
              body: { base_version: p.version, reasons, ...(note !== null && { note }) },
            }),
          (d) => (replace(p.id, d), view(d)),
        ).then(dropGone(p.id));
      }}
      rewrite={(p, feedback) => {
        return call(
          () =>
            api.POST("/v1/posts/{post_id}/regenerate", {
              ...path(p.id),
              body: { base_version: p.version, feedback },
            }),
          (d) => (replace(p.id, d), view(d)),
        ).then(dropGone(p.id));
      }}
      alternatives={async (p, platform, kind) => {
        const asked = await call(
          () =>
            api.POST("/v1/posts/{post_id}/alternatives", {
              ...path(p.id),
              body: { platform: toApi(platform), kind },
            }),
          (d) => d.job_id,
        );
        if (!asked.ok) return asked;
        if (!(await waitForJob(queryClient, asked.value))) return { ok: false, status: 500 };
        return call(
          () => api.GET("/v1/posts/{post_id}/alternatives", path(p.id)),
          (d) => d.items.filter((a) => a.job_id === asked.value).map(toAlternative),
        );
      }}
      undo={(p) => {
        return call(
          () => api.POST("/v1/posts/{post_id}/undo", path(p.id)),
          (d) => (replace(p.id, d.post), { post: view(d.post), jobId: d.job_id }),
        ).then(dropGone(p.id));
      }}
      retryCheck={(p) => {
        return call(
          () => api.POST("/v1/posts/{post_id}/retry", path(p.id)),
          (d) => (replace(p.id, d.post), { post: view(d.post), jobId: d.job_id }),
        ).then(dropGone(p.id));
      }}
      save={(p, opened, draft) => {
        // `variants` is left out when only the time changed; the schema marks it required.
        const body = toPostEdit(
          opened,
          draft,
          p.brand.timezone,
        ) as components["schemas"]["PostEditIn"];
        return call(
          () => api.PATCH("/v1/posts/{post_id}", { ...path(p.id), body }),
          (d) => (replace(p.id, d.post), { post: view(d.post), jobId: d.job_id }),
        ).then(dropGone(p.id));
      }}
      refetch={async (id) => {
        const r = await call(
          () => api.GET("/v1/posts/{post_id}", path(id)),
          (d) => replace(id, d),
        );
        dropGone(id)(r);
        return r.ok || r.status === 404;
      }}
      JobWatch={JobWatch}
      photos={photos}
      wantPhoto={wantPhoto}
      loadPhotos={loadPhotos}
      basePath=""
    />
  );
}
