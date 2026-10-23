/* eslint-disable @next/next/no-img-element -- local mock files and just-picked files */
import { Play, Sparkles, TriangleAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { sourceLabels, type Asset } from "./types";

// "tonkotsu-ramen.jpg" -> "Tonkotsu ramen"
export const displayName = (a: Asset) => {
  const base = a.name.replace(/\.\w+$/, "").replace(/[-_]+/g, " ");
  return base.charAt(0).toUpperCase() + base.slice(1);
};

export function AssetPreview({ asset, className }: { asset: Asset; className?: string }) {
  if (asset.type === "font")
    return (
      <div className={cn("flex flex-col items-center justify-center gap-1 bg-card", className)}>
        <span className="text-display" aria-hidden>
          Aa
        </span>
        <span className="text-caption text-muted-foreground">
          {asset.name.replace(/\.\w+$/, "")}
        </span>
      </div>
    );
  if (!asset.src)
    return (
      <div className={cn("flex items-center justify-center bg-card", className)}>
        <Play className="size-8 text-muted-foreground" aria-hidden />
      </div>
    );
  return (
    <img
      src={asset.src}
      alt=""
      className={cn(
        asset.type === "logo" ? "border bg-background object-contain p-4" : "object-cover",
        className,
      )}
      style={{ objectPosition: `${asset.focal.x}% ${asset.focal.y}%` }}
    />
  );
}

// Badges sit on the popover colour with a hairline, so they read on any photo.
const onPhoto = "border bg-popover text-popover-foreground";

// A square button that opens the asset; its name is the alt text (or name), source and badges.
export function AssetTile({ asset, onOpen }: { asset: Asset; onOpen: () => void }) {
  const ai = asset.source === "generated";
  const unconfirmed = asset.source === "crawled" && asset.rights === "unconfirmed";
  const label = [
    asset.alt || displayName(asset),
    sourceLabels[asset.source],
    ai && "AI image",
    unconfirmed && "Rights unconfirmed",
    asset.duration,
  ]
    .filter(Boolean)
    .join(", ");
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <button
        type="button"
        onClick={onOpen}
        aria-label={label}
        className="relative aspect-square overflow-hidden rounded-lg bg-card"
      >
        <AssetPreview asset={asset} className="size-full rounded-lg" />
        <span className="absolute top-2 left-2 flex flex-col items-start gap-1">
          {ai && (
            <Badge className={onPhoto}>
              <Sparkles aria-hidden />
              AI image
            </Badge>
          )}
          {unconfirmed && (
            <Badge className={cn(onPhoto, "text-warning")}>
              <TriangleAlert aria-hidden />
              Rights unconfirmed
            </Badge>
          )}
          {asset.type === "video" && asset.duration && (
            <Badge className={cn(onPhoto, "tabular-nums")}>
              <Play aria-hidden />
              {asset.duration}
            </Badge>
          )}
        </span>
      </button>
      <span className="truncate text-caption font-medium">{displayName(asset)}</span>
      <span className="truncate text-caption text-muted-foreground">
        {sourceLabels[asset.source]}
      </span>
    </div>
  );
}
