import { queryOptions } from "@tanstack/react-query";
import type { ClientLink } from "@/components/settings/client-links-settings";
import { api, ApiError, retryUnlessFinal } from "./client";
import type { components } from "./schema";

export const toClientLink = (l: components["schemas"]["ClientLinkOut"]): ClientLink => ({
  id: l.id,
  name: l.name,
  url: l.url,
  expiresAt: l.expires_at,
  lastOpenedAt: l.last_opened_at,
});

// GET /v1/brands/{brand_id}/client-links (FR-G5): newest first.
export const clientLinksQuery = (brandId: string | undefined) =>
  queryOptions({
    queryKey: ["client-links", brandId],
    enabled: Boolean(brandId),
    retry: retryUnlessFinal,
    queryFn: async (): Promise<ClientLink[]> => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/client-links", {
        params: { path: { brand_id: brandId! } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data.items.map(toClientLink);
    },
  });
