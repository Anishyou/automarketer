import { queryOptions } from "@tanstack/react-query";
import { api, ApiError } from "./client";

// The member's own WhatsApp number in a workspace (FR-G7), and whether this instance can send
// WhatsApp messages at all. Not for a viewer, who can't approve.
export const whatsappQuery = (workspaceId: string | undefined) =>
  queryOptions({
    queryKey: ["whatsapp", workspaceId],
    enabled: Boolean(workspaceId),
    retry: false, // without it WhatsApp is left out
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/workspaces/{workspace_id}/whatsapp", {
        params: { path: { workspace_id: workspaceId! } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
