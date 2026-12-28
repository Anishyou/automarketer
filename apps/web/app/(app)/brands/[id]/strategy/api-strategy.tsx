"use client";

import { StrategyScreen } from "@/components/brand/strategy-screen";
import { useMembership } from "@/lib/api/me";
import { useBrandHeader, useStrategy } from "@/lib/api/strategy";

const TIMEZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

// The strategy screen on the API (FR-M1, FR-D1, FR-D2): GET and PUT the brand's strategy, and
// suggest pillars once when a proposed strategy has none. The saved date is in the browser's zone.
export function ApiStrategy({ brandId }: { brandId: string }) {
  const brand = useBrandHeader(brandId);
  const strategy = useStrategy(brandId);
  const member = useMembership(brandId);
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
      canEdit={member !== undefined && member.role !== "viewer"}
    />
  );
}
