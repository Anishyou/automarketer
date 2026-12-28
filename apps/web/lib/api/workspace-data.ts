import { queryOptions } from "@tanstack/react-query";
import type { DataExport } from "@/components/settings/types";
import { api, ApiError } from "./client";
import type { components } from "./schema";

export const toExport = (body: components["schemas"]["ExportOut"]): DataExport | null =>
  body.export && {
    status: body.export.status,
    expiresAt: body.export.expires_at,
    url: body.export.url,
  };

// The workspace's latest export (FR-L5), read by its owner only. Its link works for 15 minutes, so
// it is read again well before that.
export const exportQuery = (workspaceId: string | undefined) =>
  queryOptions({
    queryKey: ["export", workspaceId],
    enabled: Boolean(workspaceId),
    refetchInterval: ({ state }) => (state.data?.status === "preparing" ? 5_000 : 10 * 60_000),
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/workspaces/{workspace_id}/export", {
        params: { path: { workspace_id: workspaceId! } },
      });
      if (!data) throw new ApiError(response.status, error);
      return toExport(data);
    },
  });
