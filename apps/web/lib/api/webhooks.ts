import { queryOptions } from "@tanstack/react-query";
import type { Webhook } from "@/components/settings/types";
import { api, ApiError, retryUnlessFinal } from "./client";

// GET /v1/workspaces/{workspace_id}/webhooks (FR-G6): oldest first; owners and admins only.
export const webhooksQuery = (workspaceId: string | undefined) =>
  queryOptions({
    queryKey: ["webhooks", workspaceId],
    enabled: Boolean(workspaceId),
    retry: retryUnlessFinal,
    queryFn: async (): Promise<Webhook[]> => {
      const { data, error, response } = await api.GET("/v1/workspaces/{workspace_id}/webhooks", {
        params: { path: { workspace_id: workspaceId! } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data.items.map((h) => ({
        id: h.id,
        url: h.url,
        events: h.events,
        lastDelivery: h.last_delivery_at
          ? {
              at: h.last_delivery_at,
              status: h.last_status,
            }
          : null,
        off: h.off,
      }));
    },
  });
