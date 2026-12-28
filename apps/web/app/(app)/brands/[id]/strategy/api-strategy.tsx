"use client";

import { useQueryClient } from "@tanstack/react-query";
import { StrategyScreen } from "@/components/brand/strategy-screen";
import { useBrandHeader, useStrategy } from "@/lib/api/strategy";
import type { components } from "@/lib/api/schema";

type Me = components["schemas"]["MeOut"];

const TIMEZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

// The strategy screen on the API (FR-M1, FR-D1, FR-D2): GET and PUT the brand's strategy, and
// suggest pillars once when a proposed strategy has none. The saved date is in the browser's zone.
export function ApiStrategy({ brandId }: { brandId: string }) {
  const brand = useBrandHeader(brandId);
  const strategy = useStrategy(brandId);
  // The (app) layout renders its children only once GET /v1/me answered.
  const me = useQueryClient().getQueryData<Me>(["me"]);
  return (
    <StrategyScreen
      brand={brand}
      basePath=""
      timezone={TIMEZONE}
      load={strategy.load}
      onRetry={strategy.reload}
      value={strategy.value}
      onChange={strategy.setValue}
      save={strategy.save}
      suggestion={strategy.suggestion}
      onSuggest={strategy.suggest}
      canEdit={me?.memberships[0]?.role !== "viewer"}
    />
  );
}
