import { queryOptions } from "@tanstack/react-query";
import type { ApiKey } from "@/components/settings/types";
import { api, ApiError, retryUnlessFinal } from "./client";

// GET /v1/workspaces/{workspace_id}/api-keys (FR-A4): the active keys, newest first.
export const apiKeysQuery = (workspaceId: string | undefined) =>
  queryOptions({
    queryKey: ["api-keys", workspaceId],
    enabled: Boolean(workspaceId),
    retry: retryUnlessFinal,
    queryFn: async (): Promise<ApiKey[]> => {
      const { data, error, response } = await api.GET("/v1/workspaces/{workspace_id}/api-keys", {
        params: { path: { workspace_id: workspaceId! } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data.items.map((k) => ({
        id: k.id,
        name: k.name,
        prefix: k.prefix,
        role: k.role,
        createdAt: k.created_at,
        createdBy: k.created_by,
        lastUsedAt: k.last_used_at,
      }));
    },
  });
