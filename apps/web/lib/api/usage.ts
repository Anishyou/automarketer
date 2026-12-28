import { queryOptions } from "@tanstack/react-query";
import { api, ApiError, retryUnlessFinal } from "./client";

// GET /v1/workspaces/{workspace_id}/usage (FR-L3): this month's spend and today's daily caps.
export const usageQuery = (workspaceId: string | undefined) =>
  queryOptions({
    queryKey: ["usage", workspaceId],
    enabled: Boolean(workspaceId),
    retry: retryUnlessFinal,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/workspaces/{workspace_id}/usage", {
        params: { path: { workspace_id: workspaceId! } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
