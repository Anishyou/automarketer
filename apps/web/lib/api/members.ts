import { queryOptions } from "@tanstack/react-query";
import type { Member } from "@/components/settings/types";
import { api, ApiError, retryUnlessFinal } from "./client";

// GET /v1/workspaces/{workspace_id}/members (FR-A3, FR-A5): the people, oldest first, then the open
// invites. A person's id is their user id; `memberships` maps it to the membership's. Accounts have
// no name yet, so the email stands for it.
export const membersQuery = (workspaceId: string | undefined) =>
  queryOptions({
    queryKey: ["members", workspaceId],
    enabled: Boolean(workspaceId),
    retry: retryUnlessFinal,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/workspaces/{workspace_id}/members", {
        params: { path: { workspace_id: workspaceId! } },
      });
      if (!data) throw new ApiError(response.status, error);
      const members: Member[] = [
        ...data.items.map((m) => ({
          id: m.user_id,
          name: m.email,
          email: m.email,
          role: m.role,
          invited: false,
          approvalEmails: m.approval_emails,
        })),
        ...data.invites.map((i) => ({
          id: i.id,
          name: i.email,
          email: i.email,
          role: i.role,
          invited: true,
          expired: Date.parse(i.expires_at) <= Date.now(),
        })),
      ];
      return { members, memberships: new Map(data.items.map((m) => [m.user_id, m.id])) };
    },
  });
