import * as React from "react";
import { cn } from "@/lib/utils";
import { BrandMasthead } from "./brand-mark";
import { BrandNav } from "./brand-nav";

export type HeaderBrand = {
  id: string;
  name: string;
  logo: string | null;
  colour: string | null;
  website?: string | null; // undefined: not known, so no website line
};

// The brand context every brand screen shares: masthead, then the brand's sections.
export function BrandHeader({
  basePath,
  brand,
  current,
}: {
  basePath: string;
  brand: HeaderBrand;
  current: React.ComponentProps<typeof BrandNav>["current"];
}) {
  return (
    <div className="flex flex-col gap-6">
      <BrandMasthead
        name={brand.name}
        logo={brand.logo}
        colour={brand.colour}
        website={brand.website}
      />
      <BrandNav basePath={basePath} brandId={brand.id} current={current} />
    </div>
  );
}

// The screen's h1 row. Phone: title, caption, actions. Desktop: actions to the right of both.
export function BrandTitle({
  title,
  badge,
  caption,
  actions,
  className,
}: {
  title: string;
  badge?: React.ReactNode;
  caption?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("grid gap-x-4 gap-y-2 lg:grid-cols-[1fr_auto] lg:items-center", className)}>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-display">{title}</h1>
        {badge}
      </div>
      {caption && (
        <div className="text-caption text-muted-foreground lg:col-start-1">{caption}</div>
      )}
      {actions && (
        <div className="flex flex-wrap gap-2 pt-2 lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:pt-0">
          {actions}
        </div>
      )}
    </div>
  );
}
