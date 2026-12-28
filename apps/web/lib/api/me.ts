import { queryOptions, useQuery } from "@tanstack/react-query";
import { useShellBrand } from "@/components/shell/app-shell";
import { useBrands } from "./brands";
import { api, ApiError } from "./client";
import type { components } from "./schema";

export type Membership = components["schemas"]["MembershipOut"];

// GET /v1/me: the signed-in person and their workspaces. A 401 sends them to sign in.
export const meQuery = queryOptions({
  queryKey: ["me"],
  queryFn: async () => {
    const { data, error, response } = await api.GET("/v1/me");
    if (!data) throw new ApiError(response.status, error);
    return data;
  },
});

// The membership in the workspace that owns the brand (FR-A3): `brandId`, else the brand the
// switcher shows, else the first workspace. Undefined until it is known; with one workspace it
// needs no brand list.
export function useMembership(brandId?: string): Membership | undefined {
  const shell = useShellBrand().brand;
  const list = useQuery(meQuery).data?.memberships;
  const several = list && list.length > 1;
  const brands = useBrands(several ? list.map((m) => m.workspace_id) : undefined);
  if (!several) return list?.[0];
  const workspaceId = brandId
    ? brands.data?.find((b) => b.id === brandId)?.workspaceId
    : shell?.workspaceId;
  return (
    list.find((m) => m.workspace_id === workspaceId) ??
    (brandId || brands.isPending ? undefined : list[0])
  );
}
