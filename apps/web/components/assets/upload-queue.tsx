/* eslint-disable @next/next/no-img-element -- thumbnails are local or just-picked files */
import { Check, CircleAlert, ImageIcon, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { cn } from "@/lib/utils";
import { formatSize, type UploadItem } from "./types";

function Thumb({ item, className }: { item: UploadItem; className?: string }) {
  return (
    <div
      className={cn(
        "flex shrink-0 items-center justify-center overflow-hidden rounded-md bg-secondary",
        item.status === "error" && "opacity-50",
        className,
      )}
    >
      {item.thumb ? (
        <img src={item.thumb} alt="" className="size-full object-cover" />
      ) : (
        <ImageIcon className="size-4 text-muted-foreground" aria-hidden />
      )}
    </div>
  );
}

function Status({ item, doneLabel }: { item: UploadItem; doneLabel: string }) {
  if (item.status === "uploading")
    return <Progress value={item.progress} aria-label={`Uploading ${item.name}`} />;
  if (item.status === "done")
    return (
      <span className="flex items-center gap-1 text-caption text-success">
        <Check className="size-4" aria-hidden />
        {doneLabel}
      </span>
    );
  return (
    <span className="flex items-start gap-1 text-caption text-destructive">
      <CircleAlert className="mt-px size-4 shrink-0" aria-hidden />
      {item.error}
    </span>
  );
}

// Per-file progress. "list": a row per file with its size (the asset library). "grid": square
// thumbnails with the status under each, for picking photos on a phone (the photo request page).
export function UploadQueue({
  items,
  doneLabel,
  layout = "list",
  onRetry,
  onRemove,
}: {
  items: UploadItem[];
  doneLabel: string;
  layout?: "list" | "grid";
  onRetry: (id: string) => void;
  onRemove?: (id: string) => void;
}) {
  if (layout === "grid")
    return (
      <ul className="grid grid-cols-2 gap-2 min-[480px]:grid-cols-3">
        {items.map((item) => (
          <li key={item.id} className="flex min-w-0 flex-col gap-1.5">
            <Thumb item={item} className="aspect-square w-full" />
            <span className="truncate text-caption text-muted-foreground">{item.name}</span>
            <Status item={item} doneLabel={doneLabel} />
            {item.status === "error" && item.retryable && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                className="w-fit"
                aria-label={`Retry ${item.name}`}
                onClick={() => onRetry(item.id)}
              >
                Retry
              </Button>
            )}
          </li>
        ))}
      </ul>
    );
  return (
    <ul className="flex flex-col gap-3">
      {items.map((item) => (
        <li key={item.id} className="flex items-center gap-3">
          <Thumb item={item} className="size-10" />
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <div className="flex items-baseline gap-2">
              <span className="truncate text-body">{item.name}</span>
              <span className="shrink-0 text-caption text-muted-foreground tabular-nums">
                {formatSize(item.size)}
              </span>
            </div>
            <Status item={item} doneLabel={doneLabel} />
          </div>
          {item.status === "error" && item.retryable && (
            <Button type="button" variant="secondary" size="sm" onClick={() => onRetry(item.id)}>
              Retry
            </Button>
          )}
          {onRemove && (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label={`Remove ${item.name}`}
              onClick={() => onRemove(item.id)}
            >
              <X aria-hidden />
            </Button>
          )}
        </li>
      ))}
    </ul>
  );
}
