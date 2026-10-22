/* eslint-disable @next/next/no-img-element -- thumbnails are local or just-picked files */
import { Check, CircleAlert, ImageIcon, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { cn } from "@/lib/utils";
import { formatSize, type UploadItem } from "./types";

// One row per file: thumbnail, name, size, progress, then its status or a Retry.
export function UploadQueue({
  items,
  doneLabel,
  thumbSize = "md",
  onRetry,
  onRemove,
}: {
  items: UploadItem[];
  doneLabel: string;
  thumbSize?: "md" | "lg";
  onRetry: (id: string) => void;
  onRemove?: (id: string) => void;
}) {
  return (
    <ul className="flex flex-col gap-3">
      {items.map((item) => (
        <li key={item.id} className="flex items-center gap-3">
          <div
            className={cn(
              "flex shrink-0 items-center justify-center overflow-hidden rounded-sm bg-secondary",
              thumbSize === "md" ? "size-10" : "size-12",
            )}
          >
            {item.thumb ? (
              <img src={item.thumb} alt="" className="size-full object-cover" />
            ) : (
              <ImageIcon className="size-4 text-muted-foreground" aria-hidden />
            )}
          </div>
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <div className="flex items-baseline gap-2">
              <span className="truncate text-body">{item.name}</span>
              <span className="shrink-0 text-caption text-muted-foreground tabular-nums">
                {formatSize(item.size)}
              </span>
            </div>
            {item.status === "uploading" && (
              <Progress value={item.progress} aria-label={`Uploading ${item.name}`} />
            )}
            {item.status === "done" && (
              <span className="flex items-center gap-1 text-caption text-success">
                <Check className="size-4" aria-hidden />
                {doneLabel}
              </span>
            )}
            {item.status === "error" && (
              <span className="flex items-start gap-1 text-caption text-destructive">
                <CircleAlert className="mt-px size-4 shrink-0" aria-hidden />
                {item.error}
              </span>
            )}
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
