import * as React from "react";
import { BrandNav } from "@/components/brand/brand-nav";

// The header every brand screen shares: title, caption, actions, then the brand's sections.
export function BrandHeader({
  title,
  badge,
  caption,
  actions,
  brandId,
  current,
}: {
  title: string;
  badge?: React.ReactNode;
  caption: React.ReactNode;
  actions?: React.ReactNode;
  brandId: string;
  current: React.ComponentProps<typeof BrandNav>["current"];
}) {
  return (
    <div className="flex flex-col gap-4">
      {/* Phone: title, caption, actions. Desktop: actions to the right of both. */}
      <div className="grid gap-x-4 gap-y-2 lg:grid-cols-[1fr_auto] lg:items-center">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-display">{title}</h1>
          {badge}
        </div>
        <div className="text-caption text-muted-foreground lg:col-start-1">{caption}</div>
        {actions && (
          <div className="flex flex-wrap gap-2 pt-2 lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:pt-0">
            {actions}
          </div>
        )}
      </div>
      <BrandNav basePath="/prototype" brandId={brandId} current={current} />
    </div>
  );
}
