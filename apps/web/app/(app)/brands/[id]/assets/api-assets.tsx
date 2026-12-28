"use client";

import * as React from "react";
import { format } from "date-fns";
import {
  useInfiniteQuery,
  useQueries,
  useQuery,
  useQueryClient,
  type InfiniteData,
  type QueryClient,
} from "@tanstack/react-query";
import {
  AssetLibrary,
  type LibraryUploads,
  type PhotoRequestRow,
} from "@/components/assets/asset-library";
import type { Asset, UploadItem } from "@/components/assets/types";
import { photoRequestError } from "@/components/brand/photo-request-form";
import { toAsset } from "@/lib/api/assets";
import { api, ApiError } from "@/lib/api/client";
import { FINISHED, jobQuery } from "@/lib/api/jobs";
import type { components } from "@/lib/api/schema";
import { upload } from "@/lib/api/upload";

type AssetOut = components["schemas"]["AssetOut"];
type Me = components["schemas"]["MeOut"];
type Page = { items: Asset[]; next: string | null };
type Envelope = { error?: { message?: string } } | null;

const HEX = /^#[0-9a-f]{6}$/i;
const TIMEZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;
const FAILED = "Couldn't upload. Check your connection and try again.";
// The API's own copy for these answers is already the design's.
const REFUSED = [413, 415, 422];
let nextId = 0;

// Every picked file goes up at once, each with its own progress; a refused one keeps the API's
// reason, any other failure can be retried.
function useAssetUploads(brandId: string, onAdded: (out: AssetOut) => Promise<void>) {
  const [items, setItems] = React.useState<UploadItem[]>([]);
  const files = React.useRef(new Map<string, File>());
  const running = React.useRef(new Map<string, AbortController>());
  const patch = (id: string, change: Partial<UploadItem>) =>
    setItems((current) => current.map((i) => (i.id === id ? { ...i, ...change } : i)));

  const send = async (id: string) => {
    const form = new FormData();
    form.append("file", files.current.get(id)!);
    const control = new AbortController();
    running.current.set(id, control);
    let status = 0;
    let body: unknown = null;
    try {
      ({ status, body } = await upload(
        `/v1/brands/${encodeURIComponent(brandId)}/assets`,
        form,
        (progress) => patch(id, { progress }),
        true,
        control.signal,
      ));
    } catch {}
    running.current.delete(id);
    if (control.signal.aborted) return; // removed while it ran
    if (status === 201) {
      await onAdded(body as AssetOut);
      patch(id, { status: "done", progress: 100 });
    } else if (REFUSED.includes(status))
      patch(id, {
        status: "error",
        error: (body as Envelope)?.error?.message ?? FAILED,
        retryable: false,
      });
    else patch(id, { status: "error", error: FAILED, retryable: true });
  };

  const uploads: LibraryUploads = {
    items,
    add: (picked) => {
      const added = picked.map(({ file, error }): UploadItem => {
        const id = `upload-${++nextId}`;
        files.current.set(id, file);
        return {
          id,
          name: file.name,
          size: file.size,
          thumb: !error && file.type.startsWith("image/") ? URL.createObjectURL(file) : null,
          progress: 0,
          status: error ? "error" : "uploading",
          error: error ?? null,
          retryable: false,
        };
      });
      setItems((current) => [...current, ...added]);
      added.filter((i) => i.status === "uploading").forEach((i) => void send(i.id));
    },
    retry: (id) => {
      patch(id, { status: "uploading", progress: 0, error: null, retryable: false });
      void send(id);
    },
    remove: (id) => {
      running.current.get(id)?.abort();
      setItems((current) => current.filter((i) => i.id !== id));
    },
    clearFinished: () => setItems((current) => current.filter((i) => i.status !== "done")),
  };
  return uploads;
}

const NOT_IMPROVED = "Couldn't improve the photo. Try again, or ask for something else.";
const improveErrors: Record<string, string> = {
  improve_running:
    "This photo is already being improved. Reload in a minute to see its new version.",
  ai_images_off: "AI images are turned off for this workspace.",
  image_too_narrow: "This photo is too narrow to be improved.",
};

const GIVE_UP_MS = 10 * 60 * 1000;

// The result of a job once it succeeded, else null (also when it gets no turn in ten minutes). A read that fails is tried again: the job goes
// on without this page.
async function finished(queryClient: QueryClient, jobId: string) {
  const until = Date.now() + GIVE_UP_MS;
  for (let misses = 0; misses < 5 && Date.now() < until;) {
    try {
      const job = await queryClient.fetchQuery({ ...jobQuery(jobId), staleTime: 0 });
      if (FINISHED.includes(job.status)) return job.status === "succeeded" ? job.result : null;
      misses = 0;
    } catch {
      misses += 1;
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
  return null;
}

// The asset library on the API (FR-M1): pages of GET /v1/brands/{brand_id}/assets, uploads with
// progress, alt text, delete and restore, and photo requests sent during this visit (no API lists
// them yet). The brand name comes from its profile.
export function ApiAssets({ brandId }: { brandId: string }) {
  const queryClient = useQueryClient();
  // The (app) layout renders its children only once GET /v1/me answered.
  const meId = queryClient.getQueryData<Me>(["me"])?.id;
  const key = ["assets", brandId];
  const [requests, setRequests] = React.useState<PhotoRequestRow[]>([]);

  const profile = useQuery({
    queryKey: ["profile", brandId],
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/profile", {
        params: { path: { brand_id: brandId } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  const pages = useInfiniteQuery({
    queryKey: key,
    // The list changes only through this screen during a visit, and each load signs every URL.
    staleTime: Infinity,
    initialPageParam: null as string | null,
    getNextPageParam: (last: Page) => last.next,
    queryFn: async ({ pageParam }): Promise<Page> => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/assets", {
        params: {
          path: { brand_id: brandId },
          query: { limit: 100, ...(pageParam ? { cursor: pageParam } : {}) },
        },
      });
      if (!data) throw new ApiError(response.status, error);
      return {
        items: await Promise.all(data.items.map((a) => toAsset(a, meId))),
        next: data.next_cursor,
      };
    },
  });
  const statuses = useQueries({
    queries: requests.map((r) => ({
      queryKey: ["photo-request", r.token],
      queryFn: async () => {
        const { data, error, response } = await api.GET("/v1/photo-requests/{token}", {
          params: { path: { token: r.token } },
        });
        if (response.status === 410) return { expired: true, files: 0 };
        if (!data) throw new ApiError(response.status, error);
        return { expired: false, files: data.files_received };
      },
    })),
  });

  // Applies a change to the loaded pages, page by page.
  const edit = (change: (items: Asset[], page: number) => Asset[]) =>
    queryClient.setQueryData<InfiniteData<Page>>(
      key,
      (d) => d && { ...d, pages: d.pages.map((p, i) => ({ ...p, items: change(p.items, i) })) },
    );
  // Where a deleted asset was, so Undo puts it back there.
  const spots = React.useRef(new Map<string, { page: number; at: number }>());

  const uploads = useAssetUploads(brandId, async (out) => {
    const added = await toAsset(out, meId);
    edit((items, page) => (page === 0 ? [added, ...items] : items));
  });

  const fields = profile.data?.fields;
  const assets = pages.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <AssetLibrary
      brand={{
        id: brandId,
        name: fields?.name.value ?? "",
        logo: null,
        colour: fields?.colours.value.find((c) => HEX.test(c)) ?? null,
      }}
      basePath=""
      timezone={TIMEZONE}
      load={pages.isError ? "error" : pages.data ? "ready" : "loading"}
      onRetry={() => void pages.refetch()}
      assets={assets}
      more={
        pages.hasNextPage
          ? { loading: pages.isFetchingNextPage, load: () => void pages.fetchNextPage() }
          : undefined
      }
      uploads={uploads}
      requests={requests.map((r, i) => {
        const s = statuses[i].data;
        return s
          ? {
              ...r,
              status: s.expired ? "expired" : s.files ? "received" : "sent",
              filesReceived: s.files,
            }
          : r;
      })}
      photos={{ email: "", shots: [] }}
      sendPhotos={async ({ email, pin }) => {
        try {
          // The request needs the brand's name: wait for the profile when it is not in yet.
          const brand = (profile.data ?? (await profile.refetch()).data)?.fields;
          if (!brand) return photoRequestError(0, undefined);
          const { data, error, response } = await api.POST("/v1/brands/{brand_id}/photo-requests", {
            params: { path: { brand_id: brandId } },
            body: {
              email,
              brand_name: brand.name.value.slice(0, 120), // the API's limit
              vertical: brand.industry.value.vertical || null,
              pin,
            },
          });

          if (!data)
            return photoRequestError(response.status, new ApiError(response.status, error).code);
          const token = data.url.split("/").pop()!;
          setRequests((list) => [
            {
              id: data.id,
              token,
              sentTo: email,
              sentAt: new Date().toISOString(),
              expiresAt: data.expires_at,
              pin: data.pin,
              status: "sent",
              filesReceived: 0,
            },
            ...list,
          ]);
          return {
            email,
            pin: data.pin,
            token,
            expires: format(new Date(data.expires_at), "d MMM yyyy"),
          };
        } catch {
          return photoRequestError(0, undefined);
        }
      }}
      saveAlt={async (id, alt) => {
        try {
          const { data } = await api.PATCH("/v1/assets/{asset_id}", {
            params: { path: { asset_id: id } },
            body: { alt_text: alt },
          });
          if (data) {
            edit((items) => items.map((a) => (a.id === id ? { ...a, alt: data.alt_text } : a)));
            return true;
          }
        } catch {}
        return false;
      }}
      describe={async (id) => {
        try {
          const { data } = await api.GET("/v1/assets/{asset_id}", {
            params: { path: { asset_id: id } },
          });
          if (data?.alt_text)
            edit((items) => items.map((a) => (a.id === id ? { ...a, alt: data.alt_text } : a)));
        } catch {}
      }}
      improve={async (asset, ask) => {
        try {
          const { data, error, response } = await api.POST("/v1/assets/{asset_id}/improve", {
            params: { path: { asset_id: asset.id } },
            body: ask,
          });
          if (!data)
            return {
              error: improveErrors[new ApiError(response.status, error).code ?? ""] ?? NOT_IMPROVED,
            };
          const made = (await finished(queryClient, data.job_id))?.asset_id;
          if (typeof made !== "string") return { error: NOT_IMPROVED };
          const { data: out } = await api.GET("/v1/assets/{asset_id}", {
            params: { path: { asset_id: made } },
          });
          if (!out) return { error: NOT_IMPROVED };
          const added = await toAsset(out, meId);
          edit((items, page) => (page === 0 ? [added, ...items] : items));
          return { id: added.id };
        } catch {
          return { error: NOT_IMPROVED };
        }
      }}
      remove={async (asset) => {
        try {
          const { response } = await api.DELETE("/v1/assets/{asset_id}", {
            params: { path: { asset_id: asset.id } },
          });
          if (response.ok) {
            edit((items, page) => {
              const at = items.findIndex((a) => a.id === asset.id);
              if (at >= 0) spots.current.set(asset.id, { page, at });
              return items.filter((a) => a.id !== asset.id);
            });
            return true;
          }
        } catch {}
        return false;
      }}
      restore={async (asset) => {
        try {
          const { data } = await api.POST("/v1/assets/{asset_id}/restore", {
            params: { path: { asset_id: asset.id } },
          });
          if (data) {
            const back = await toAsset(data, meId);
            const spot = spots.current.get(asset.id) ?? { page: 0, at: 0 };
            edit((items, page) =>
              page === spot.page
                ? [...items.slice(0, spot.at), back, ...items.slice(spot.at)]
                : items,
            );
            return true;
          }
        } catch {}
        return false;
      }}
    />
  );
}
