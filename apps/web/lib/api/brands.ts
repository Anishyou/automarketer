import { useQuery } from "@tanstack/react-query";
import type { ListBrand } from "@/components/brand/brand-list";
import { api, ApiError } from "./client";
import type { components } from "./schema";
import { toView } from "./strategy";

type BrandSummaryOut = components["schemas"]["BrandSummaryOut"];

export const toBrand = (item: BrandSummaryOut, workspaceId: string): ListBrand => ({
  id: item.id,
  workspaceId,
  settingUp: item.name === null,
  name: item.name ?? (item.website_url ? new URL(item.website_url).hostname : "New brand"),
  vertical: item.vertical ?? "",
  timezone: item.timezone,
  logo: null,
  colour: item.colour,
  covers: item.covers.map((src) => ({ src, alt: "" })),
  nextPost: item.next_post && {
    at: item.next_post.starts_at,
    platform: toView(item.next_post.platform),
  },
  needsReview: item.needs_review,
  accounts: item.accounts.map((p) => ({ platform: toView(p), status: "connected" })),
});

async function workspaceBrands(workspaceId: string) {
  const brands: ListBrand[] = [];
  let cursor: string | undefined;
  do {
    const { data, error, response } = await api.GET("/v1/workspaces/{workspace_id}/brands", {
      params: { path: { workspace_id: workspaceId }, query: { cursor } },
    });
    if (!data) throw new ApiError(response.status, error);
    brands.push(...data.items.map((item) => toBrand(item, workspaceId)));
    cursor = data.next_cursor ?? undefined;
  } while (cursor);
  return brands;
}

// Every brand of every workspace, in membership then creation order (FR-M1); the shell and
// /brands share it. `workspaceIds` undefined waits for /v1/me. Try again is the only retry, and
// the data refetches well before the covers' 15-minute signed URLs expire. The /brands page passes
// refetchOnMount "always", so review, calendar, photo and account changes show when it opens.
export function useBrands(
  workspaceIds: string[] | undefined,
  refetchOnMount: boolean | "always" = true,
) {
  return useQuery({
    queryKey: ["brands", ...(workspaceIds ?? [])],
    enabled: workspaceIds !== undefined,
    retry: false,
    staleTime: 5 * 60_000,
    refetchOnMount,
    // shortcut: loads every page of every workspace, page on the server once agencies pass a few hundred brands
    queryFn: async () => (await Promise.all(workspaceIds!.map(workspaceBrands))).flat(),
  });
}
