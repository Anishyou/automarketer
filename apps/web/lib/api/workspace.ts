import { queryOptions } from "@tanstack/react-query";
import { api, ApiError } from "./client";

// The workspace's settings, shared by the calendar's auto-write switch and the onboarding wizard.
export const workspaceQuery = (workspaceId: string | undefined) =>
  queryOptions({
    queryKey: ["workspace", workspaceId],
    enabled: Boolean(workspaceId),
    retry: false, // what depends on it is left out when its read fails
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/workspaces/{workspace_id}", {
        params: { path: { workspace_id: workspaceId! } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
