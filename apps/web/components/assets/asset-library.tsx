"use client";

import * as React from "react";
import Link from "next/link";
import { formatInTimeZone } from "date-fns-tz";
import { Upload } from "lucide-react";
import { BrandHeader, BrandTitle, type HeaderBrand } from "@/components/brand/brand-header";
import {
  PhotoRequestForm,
  type PhotoRequestAsk,
  type SentRequest,
} from "@/components/brand/photo-request-form";
import { useReturnFocus } from "@/components/brand/return-focus";
import type { Shot } from "@/components/brand/types";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { AssetSheet } from "./asset-sheet";
import { AssetTile } from "./asset-tile";
import {
  sourceLabels,
  type Asset,
  type AssetSource,
  type AssetType,
  type ImproveAsk,
  type UploadItem,
} from "./types";
import { UploadQueue } from "./upload-queue";

export type LibraryLoad = "ready" | "loading" | "error";
export type PhotoRequestRow = {
  id: string;
  token: string;
  sentTo: string;
  sentAt: string;
  expiresAt: string;
  pin: string | null;
  status: "sent" | "received" | "expired";
  filesReceived: number;
};
// Picked files arrive checked: `error` is set on those refused before any upload.
export type LibraryUploads = {
  items: UploadItem[];
  add: (files: { file: File; error?: string }[]) => void;
  retry: (id: string) => void;
  remove: (id: string) => void;
  clearFinished: () => void;
};

const typeOptions: { value: AssetType; label: string }[] = [
  { value: "image", label: "Images" },
  { value: "video", label: "Videos" },
  { value: "logo", label: "Logos" },
  { value: "font", label: "Fonts" },
];
const MB = 1024 * 1024;
export const FONT = /\.(woff2?|otf|ttf)$/i;

// Limits from FR-C1; anything else is refused with what to upload instead.
function check(f: File) {
  const image = f.type.startsWith("image/");
  const video = f.type.startsWith("video/");
  if (image && f.size > 25 * MB) return "Too large. Images can be up to 25 MB.";
  if (video && f.size > 500 * MB) return "Too large. Videos can be up to 500 MB.";
  if (!image && !video && !FONT.test(f.name))
    return "We can't use this file type. Upload images, videos, logos or fonts.";
}

function FilterSelect({
  label,
  value,
  all,
  options,
  onChange,
}: {
  label: string;
  value: string;
  all: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
}) {
  return (
    <Select value={value} onValueChange={onChange}>
      <SelectTrigger aria-label={label} className="w-full lg:w-44">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value="all">{all}</SelectItem>
        {options.map((o) => (
          <SelectItem key={o.value} value={o.value}>
            {o.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

// The asset library (FR-M1, FR-C1 to FR-C4, FR-N1). The assets, uploads and photo requests come
// in as props and async callbacks, so the prototype simulates them and the real page calls the
// API. `remove` and `restore` take the asset out of `assets` and put it back at `index`; `more`
// loads the next page. `children` is the prototype's Prototype states pill.
export function AssetLibrary({
  brand,
  basePath,
  timezone,
  load,
  onRetry,
  assets,
  more,
  uploads,
  requests,
  photos,
  sendPhotos,
  saveAlt,
  describe,
  improve,
  confirmRights,
  remove,
  restore,
  children,
}: {
  brand: HeaderBrand;
  basePath: string;
  timezone: string;
  load: LibraryLoad;
  onRetry: () => void;
  assets: Asset[];
  more?: { loading: boolean; load: () => void };
  uploads: LibraryUploads;
  requests: PhotoRequestRow[];
  photos: { email: string; whatsapp?: boolean; shots: Shot[]; pin?: string };
  sendPhotos: (ask: PhotoRequestAsk) => Promise<SentRequest | string>;
  // Each answers false when it failed.
  saveAlt: (id: string, alt: string) => Promise<boolean>;
  describe?: (id: string) => void; // reads an alt text the AI wrote meanwhile
  // The new version, which is then in `assets`, or what went wrong.
  improve: (asset: Asset, ask: ImproveAsk) => Promise<{ id: string } | { error: string }>;
  confirmRights?: (id: string) => void; // only crawled assets without confirmed rights need it
  remove: (asset: Asset, index: number) => Promise<boolean>;
  restore: (asset: Asset, index: number) => Promise<boolean>;
  children?: React.ReactNode;
}) {
  const { show: toast } = useToast();
  const [improving, setImproving] = React.useState<string[]>([]);
  const [source, setSource] = React.useState("all");
  const [type, setType] = React.useState("all");
  const [tag, setTag] = React.useState("all");
  // Counts enters minus leaves, since dragging over a child leaves its parent.
  const [dragDepth, setDragDepth] = React.useState(0);
  const [sheetId, setSheetId] = React.useState<string | null>(null);
  const [sheetOpen, setSheetOpen] = React.useState(false);
  const [nextId, setNextId] = React.useState<string | null>(null);
  const shown = React.useRef<string | null>(null); // the asset the open sheet shows
  React.useEffect(() => {
    shown.current = sheetOpen ? sheetId : null;
  }, [sheetOpen, sheetId]);
  const [requestOpen, setRequestOpen] = React.useState(false);
  const [sent, setSent] = React.useState<SentRequest | null>(null);
  const input = React.useRef<HTMLInputElement>(null);
  const returnFocus = useReturnFocus();

  const day = (iso: string, f = "d MMM") => formatInTimeZone(iso, timezone, f);
  const failed = (title: string) =>
    toast({ variant: "error", title, description: "Check your connection and try again." });

  const pick = (files: File[]) => {
    if (!files.length) return;
    uploads.add(files.map((file) => ({ file, error: check(file) })));
  };

  const send = async (ask: PhotoRequestAsk) => {
    const answer = await sendPhotos(ask);
    if (typeof answer !== "string") toast({ title: "Link sent", variant: "success" });
    return answer;
  };

  const tags = [...new Set(assets.flatMap((a) => a.tags))].sort();
  const filtered = assets.filter(
    (a) =>
      (source === "all" || a.source === source) &&
      (type === "all" || a.type === type) &&
      (tag === "all" || a.tags.includes(tag)),
  );
  const filtering = source !== "all" || type !== "all" || tag !== "all";
  const clearFilters = () => {
    setSource("all");
    setType("all");
    setTag("all");
  };
  const empty = assets.length === 0;
  const sheetAsset = assets.find((a) => a.id === sheetId) ?? null;
  const uploaded = uploads.items.filter((i) => i.status === "done").length;
  const hasFiles = (e: React.DragEvent) => Array.from(e.dataTransfer.types).includes("Files");

  const openSheet = (a: Asset) => {
    setSheetId(a.id);
    setSheetOpen(true);
    if (!a.alt && a.type === "image") describe?.(a.id);
  };
  // The open sheet moves on to a new version once it is in the list, so it never closes between.
  if (nextId && assets.some((a) => a.id === nextId)) {
    setSheetId(nextId);
    setNextId(null);
  }
  const root = (a: Asset) => a.versionOf ?? a.id;
  const versions = sheetAsset
    ? assets
        .filter((a) => root(a) === root(sheetAsset))
        .sort((a, b) => a.addedAt.localeCompare(b.addedAt) || (a.versionOf ? 1 : -1))
    : [];

  const improvePhoto = async (asset: Asset, ask: ImproveAsk) => {
    setImproving((ids) => [...ids, asset.id]);
    const answer = await improve(asset, ask);
    setImproving((ids) => ids.filter((id) => id !== asset.id));
    if ("error" in answer) {
      toast({ variant: "error", title: answer.error });
      return false;
    }
    if (shown.current === asset.id) {
      setNextId(answer.id);
      toast({ title: "New version ready", variant: "success" });
    } else
      toast({
        title: "New version ready",
        variant: "success",
        action: {
          label: "Show",
          altText: "Show the new version",
          onClick: () => {
            setSheetId(answer.id);
            setSheetOpen(true);
          },
        },
      });
    return true;
  };

  const openRequest = () => {
    setSent(null);
    returnFocus.remember();
    setRequestOpen(true);
  };

  return (
    <div
      className="relative flex flex-col gap-8"
      onDragEnter={(e) => hasFiles(e) && setDragDepth((d) => d + 1)}
      onDragOver={(e) => hasFiles(e) && e.preventDefault()}
      onDragLeave={(e) => hasFiles(e) && setDragDepth((d) => Math.max(0, d - 1))}
      onDrop={(e) => {
        e.preventDefault();
        setDragDepth(0);
        pick(Array.from(e.dataTransfer.files));
      }}
    >
      <BrandHeader basePath={basePath} brand={brand} current="assets" />
      <div className="flex flex-col gap-2">
        <BrandTitle
          title="Assets"
          actions={
            <>
              {!empty && (
                <Button variant="secondary" onClick={openRequest}>
                  Request photos
                </Button>
              )}
              <Button
                variant={empty ? "secondary" : "default"}
                className="flex-1 lg:flex-none"
                onClick={() => input.current?.click()}
              >
                Upload files
              </Button>
            </>
          }
        />
        <p className="text-caption text-muted-foreground">
          <span className="hidden lg:inline">
            Drop files anywhere on this page, or use Upload files.{" "}
          </span>
          Images up to 25 MB, videos up to 500 MB.
          <span className="hidden lg:inline"> Logos and fonts too.</span>
        </p>
        <input
          ref={input}
          type="file"
          multiple
          className="hidden"
          onChange={(e) => {
            pick(Array.from(e.target.files ?? []));
            e.target.value = "";
          }}
        />
      </div>

      {dragDepth > 0 && (
        <div className="pointer-events-none absolute inset-0 z-20 flex flex-col items-center justify-center gap-3 rounded-lg border-2 border-dashed border-primary bg-background/90 duration-(--duration-fast) animate-in fade-in-0">
          <Upload className="size-8 text-link" aria-hidden />
          <p className="text-headline">Drop to upload</p>
        </div>
      )}

      {uploads.items.length > 0 && (
        <section className="flex flex-col gap-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-headline">Uploads</h2>
            <Button variant="ghost" size="sm" onClick={uploads.clearFinished}>
              Clear finished
            </Button>
          </div>
          <UploadQueue
            items={uploads.items}
            doneLabel="Uploaded"
            onRetry={uploads.retry}
            onRemove={uploads.remove}
          />
          <p className="sr-only" aria-live="polite">
            {`${uploaded} of ${uploads.items.length} uploaded`}
          </p>
        </section>
      )}

      {load === "error" && (
        <Banner
          variant="danger"
          title="Couldn't load your assets"
          description="Check your connection and try again."
          action={
            <Button variant="secondary" size="sm" onClick={onRetry}>
              Try again
            </Button>
          }
        />
      )}

      {load === "ready" && requests.length > 0 && (
        <section className="flex flex-col gap-4">
          <h2 className="text-title">Photo requests</h2>
          <Card className="gap-0 p-0 lg:p-0">
            <ul className="divide-y">
              {requests.map((r) => (
                <li
                  key={r.id}
                  className="flex min-h-16 flex-col gap-2 px-4 py-3 lg:flex-row lg:items-center lg:gap-4"
                >
                  <div className="flex min-w-0 flex-1 flex-col">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-body font-medium">{r.sentTo}</span>
                      {r.status === "sent" && <Badge>Sent</Badge>}
                      {r.status === "received" && (
                        <Badge variant="success">
                          {`${r.filesReceived} ${r.filesReceived === 1 ? "file" : "files"} received`}
                        </Badge>
                      )}
                      {r.status === "expired" && <Badge>Expired</Badge>}
                    </div>
                    <span className="text-caption text-muted-foreground tabular-nums">
                      {`Sent ${day(r.sentAt)}, ${r.status === "expired" ? "expired" : "expires"} ${day(r.expiresAt)}`}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {r.pin && (
                      <span className="text-caption text-muted-foreground tabular-nums">{`PIN ${r.pin}`}</span>
                    )}
                    <Button asChild variant="ghost" size="sm">
                      <Link href={`${basePath}/p/${r.token}`} target="_blank">
                        Open link
                      </Link>
                    </Button>
                    {r.status === "expired" && (
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => void send({ to: r.sentTo, pin: false })}
                      >
                        Send again
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </Card>
        </section>
      )}

      {load === "loading" && (
        <div
          aria-busy="true"
          className="grid grid-cols-2 gap-2 md:gap-4 lg:grid-cols-3 xl:grid-cols-4"
        >
          <span className="sr-only">Loading</span>
          {Array.from({ length: 8 }, (_, i) => (
            <Skeleton key={i} className="aspect-square rounded-lg" />
          ))}
        </div>
      )}

      {load === "ready" && empty && (
        <Card className="items-center gap-6 p-12 text-center lg:p-12">
          <p className="text-body">No photos yet. Ask the owner to send some from their phone.</p>
          <Button onClick={openRequest}>Request photos</Button>
        </Card>
      )}

      {load === "ready" && !empty && (
        <section className="flex flex-col gap-4">
          <div className="flex items-baseline justify-between gap-4">
            <h2 className="text-title">Library</h2>
            <span className="text-caption text-muted-foreground tabular-nums">
              {`${filtered.length} ${filtered.length === 1 ? "asset" : "assets"}`}
            </span>
          </div>
          <ToggleGroup
            type="single"
            aria-label="Source"
            value={source}
            onValueChange={(v) => v && setSource(v)}
          >
            <ToggleGroupItem value="all">All sources</ToggleGroupItem>
            {(Object.keys(sourceLabels) as AssetSource[]).map((s) => (
              <ToggleGroupItem key={s} value={s}>
                {sourceLabels[s]}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          <div className="grid grid-cols-2 gap-2 lg:flex lg:items-center">
            <FilterSelect
              label="Type"
              value={type}
              all="All types"
              options={typeOptions}
              onChange={setType}
            />
            <FilterSelect
              label="Tag"
              value={tag}
              all="All tags"
              options={tags.map((t) => ({ value: t, label: t }))}
              onChange={setTag}
            />
            {filtering && (
              <Button variant="ghost" size="sm" className="col-span-2 w-fit" onClick={clearFilters}>
                Clear filters
              </Button>
            )}
          </div>
          {filtered.length === 0 ? (
            <div className="flex flex-col items-start gap-4 pt-4">
              <p className="text-body">No assets match these filters.</p>
              <Button variant="secondary" onClick={clearFilters}>
                Clear filters
              </Button>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2 pt-2 md:gap-4 lg:grid-cols-3 xl:grid-cols-4">
              {filtered.map((a) => (
                <AssetTile
                  key={a.id}
                  asset={a}
                  onOpen={() => {
                    returnFocus.remember();
                    openSheet(a);
                  }}
                />
              ))}
            </div>
          )}
          {more && (
            <Button
              variant="secondary"
              className="w-fit"
              loading={more.loading}
              onClick={more.load}
            >
              Show more assets
            </Button>
          )}
        </section>
      )}

      <AssetSheet
        asset={sheetAsset}
        versions={versions}
        improving={improving.includes(sheetId ?? "")}
        open={sheetOpen && Boolean(sheetAsset)}
        onOpenChange={setSheetOpen}
        onCloseAutoFocus={returnFocus.onCloseAutoFocus}
        onSaveAlt={async (alt) => {
          if (await saveAlt(sheetId!, alt)) toast({ title: "Alt text saved", variant: "success" });
          else failed("Couldn't save the alt text");
        }}
        onConfirmRights={() => {
          confirmRights?.(sheetId!);
          toast({ title: "Rights confirmed", variant: "success" });
        }}
        onImprove={(ask) => improvePhoto(sheetAsset!, ask)}
        onOpenVersion={openSheet}
        onDelete={async () => {
          const index = assets.findIndex((a) => a.id === sheetId);
          const removed = assets[index];
          setSheetOpen(false);
          if (!(await remove(removed, index))) return failed("Couldn't delete the asset");
          toast({
            title: "Asset deleted",
            action: {
              label: "Undo",
              altText: "Undo deleting the asset",
              onClick: async () => {
                if (!(await restore(removed, index))) failed("Couldn't restore the asset");
              },
            },
          });
        }}
      />

      <Dialog open={requestOpen} onOpenChange={setRequestOpen}>
        <DialogContent
          onCloseAutoFocus={returnFocus.onCloseAutoFocus}
          aria-describedby={undefined}
          className="max-h-[calc(100dvh-32px)] overflow-y-auto"
        >
          <DialogHeader>
            <DialogTitle>Request photos</DialogTitle>
          </DialogHeader>
          <PhotoRequestForm
            defaultEmail={photos.email}
            whatsapp={photos.whatsapp}
            shots={photos.shots}
            pin={photos.pin}
            basePath={basePath}
            sent={sent}
            onSend={async (ask) => {
              const answer = await send(ask);
              if (typeof answer === "string") return answer;
              setSent(answer);
            }}
            footer={(button) => (
              <DialogFooter>
                <DialogClose asChild>
                  <Button type="button" variant="secondary">
                    Cancel
                  </Button>
                </DialogClose>
                {button}
              </DialogFooter>
            )}
          />
          {sent && (
            <DialogFooter>
              <Button onClick={() => setRequestOpen(false)}>Done</Button>
            </DialogFooter>
          )}
        </DialogContent>
      </Dialog>

      {children}
    </div>
  );
}
