"use client";

import { useQuery } from "@tanstack/react-query";
import { BrandList } from "@/components/brand/brand-list";
import { useBrands } from "@/lib/api/brands";
import { meQuery } from "@/lib/api/me";

// The real brand list (FR-M1): every workspace's brands, with the library photos as plain tiles.
export function ApiBrands() {
  const me = useQuery(meQuery);
  const memberships = me.data?.memberships;
  const brands = useBrands(
    memberships?.map((m) => m.workspace_id),
    "always",
  );
  return (
    <BrandList
      brands={brands.data ?? []}
      workspaces={Object.fromEntries(
        (memberships ?? []).map((m) => [m.workspace_id, m.workspace_name]),
      )}
      state={brands.isError && !brands.data ? "error" : brands.data ? "ready" : "loading"}
      onRetry={() => void brands.refetch()}
      basePath=""
      tiles="photos"
    />
  );
}
