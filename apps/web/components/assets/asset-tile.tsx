/* eslint-disable @next/next/no-img-element -- local mock files and just-picked files */
import { Play, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { sourceLabels, type Asset } from "./types";

export function AssetPreview({ asset, className }: { asset: Asset; className?: string }) {
  if (asset.type === "font")
    return (
      <div className={cn("flex flex-col items-center justify-center gap-1", className)}>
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
      <div className={cn("flex items-center justify-center", className)}>
        <Play className="size-8 text-muted-foreground" aria-hidden />
      </div>
    );
  return (
    <img
      src={asset.src}
      alt=""
      className={cn(asset.type === "logo" ? "object-contain p-4" : "object-cover", className)}
      style={{ objectPosition: `${asset.focal.x}% ${asset.focal.y}%` }}
    />
  );
}

// A square button that opens the asset; its name is the alt text (or file name) and source.
export function AssetTile({ asset, onOpen }: { asset: Asset; onOpen: () => void }) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <button
        type="button"
        onClick={onOpen}
        aria-label={`${asset.alt || asset.name}, ${sourceLabels[asset.source]}`}
        className="relative aspect-square overflow-hidden rounded-lg bg-card"
      >
        <AssetPreview asset={asset} className="size-full" />
        <span className="absolute top-2 left-2 flex flex-col items-start gap-1">
          {asset.source === "generated" && (
            <Badge>
              <Sparkles aria-hidden />
              AI image
            </Badge>
          )}
          {asset.source === "crawled" && asset.rights === "unconfirmed" && (
            <Badge variant="warning">Rights unconfirmed</Badge>
          )}
          {asset.type === "video" && asset.duration && (
            <Badge>
              <Play aria-hidden />
              {asset.duration}
            </Badge>
          )}
        </span>
      </button>
      <span className="truncate text-caption">{asset.name}</span>
      <span className="truncate text-caption text-muted-foreground">
        {sourceLabels[asset.source]}
      </span>
    </div>
  );
}
