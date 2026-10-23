"use client";

import * as React from "react";
import Link from "next/link";
import { formatInTimeZone } from "date-fns-tz";
import { Upload } from "lucide-react";
import { AssetSheet, versionName } from "@/components/assets/asset-sheet";
import { AssetTile } from "@/components/assets/asset-tile";
import {
  CROPS,
  sourceLabels,
  type Asset,
  type AssetSource,
  type AssetType,
  type UploadItem,
} from "@/components/assets/types";
import { UploadQueue } from "@/components/assets/upload-queue";
import { PhotoRequestForm, type SentRequest } from "@/components/brand/photo-request-form";
import type { Shot } from "@/components/brand/types";
import {
  PrototypeShow,
  PrototypeStates,
  PrototypeSwitch,
} from "@/components/prototype/prototype-states";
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
import { useReturnFocus } from "@/app/prototype/return-focus";
import { useSimulatedUploads } from "@/app/prototype/simulated-uploads";
import type { PhotoRequest } from "@/mocks/types";
import { BrandHeader, BrandTitle, type HeaderBrand } from "../brand-header";

type Show = "ready" | "loading" | "error";
const shows: { value: Show; label: string }[] = [
  { value: "ready", label: "Ready" },
  { value: "loading", label: "Loading" },
  { value: "error", label: "Load error" },
];
const typeOptions: { value: AssetType; label: string }[] = [
  { value: "image", label: "Images" },
  { value: "video", label: "Videos" },
  { value: "logo", label: "Logos" },
  { value: "font", label: "Fonts" },
];
const MB = 1024 * 1024;
const WEEK = 7 * 24 * 60 * 60 * 1000;
const FONT = /\.(woff2?|otf|ttf)$/i;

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

export function AssetLibrary({
  brand,
  assets: initialAssets,
  requests: initialRequests,
  shots,
  pin,
  userName,
  now,
}: {
  brand: HeaderBrand & { ownerEmail: string; timezone: string };
  assets: Asset[];
  requests: PhotoRequest[];
  shots: Shot[];
  pin: string;
  userName: string;
  now: string;
}) {
  const { show: toast } = useToast();
  const [show, setShow] = React.useState<Show>("ready");
  const [assets, setAssets] = React.useState(initialAssets);
  const [current, setCurrent] = React.useState<Record<string, number>>(() =>
    Object.fromEntries(initialAssets.map((a) => [a.id, a.versions.length - 1])),
  );
  const [source, setSource] = React.useState("all");
  const [type, setType] = React.useState("all");
  const [tag, setTag] = React.useState("all");
  const [failNext, setFailNext] = React.useState(false);
  // Counts enters minus leaves, since dragging over a child leaves its parent.
  const [dragDepth, setDragDepth] = React.useState(0);
  const [sheetId, setSheetId] = React.useState<string | null>(null);
  const [sheetOpen, setSheetOpen] = React.useState(false);
  const [requests, setRequests] = React.useState(initialRequests);
  const [requestOpen, setRequestOpen] = React.useState(false);
  const [sent, setSent] = React.useState<SentRequest | null>(null);
  const input = React.useRef<HTMLInputElement>(null);
  const returnFocus = useReturnFocus();

  const day = (iso: string, f = "d MMM") => formatInTimeZone(iso, brand.timezone, f);
  const expires = new Date(Date.parse(now) + WEEK).toISOString();

  const uploads = useSimulatedUploads(
    "Couldn't upload. Check your connection and try again.",
    (item: UploadItem) => {
      const kind: AssetType = /\.(mp4|mov|webm|m4v)$/i.test(item.name)
        ? "video"
        : FONT.test(item.name)
          ? "font"
          : /\.svg$/i.test(item.name)
            ? "logo"
            : "image";
      const added: Asset = {
        id: item.id,
        brandId: brand.id,
        name: item.name,
        type: kind,
        source: "uploaded",
        src: kind === "image" || kind === "logo" ? item.thumb : null,
        alt: "",
        tags: [],
        width: null,
        height: null,
        size: item.size,
        colours: [],
        focal: { x: 50, y: 50 },
        crops: kind === "image" ? CROPS : [],
        versions: [{ label: "Original", at: now }],
        rights: "confirmed",
        origin: null,
        confirmedBy: null,
        addedBy: userName,
        addedAt: now,
        duration: null,
      };
      setAssets((list) => [added, ...list]);
      setCurrent((c) => ({ ...c, [added.id]: 0 }));
    },
  );

  const pick = (files: File[]) => {
    if (!files.length) return;
    uploads.add(
      files.map((f) => {
        const error = check(f);
        return {
          name: f.name,
          size: f.size,
          thumb: !error && f.type.startsWith("image/") ? URL.createObjectURL(f) : null,
          error,
        };
      }),
      failNext,
    );
    setFailNext(false);
  };

  const sendRequest = (r: SentRequest) => {
    setRequests((list) => [
      {
        id: `pr-new-${list.length + 1}`,
        token: r.token,
        brandId: brand.id,
        sentBy: userName,
        sentTo: r.email,
        sentAt: now,
        expiresAt: expires,
        pin: r.pin,
        status: "sent",
        filesReceived: 0,
      },
      ...list,
    ]);
    toast({ title: "Link sent", variant: "success" });
  };

  const update = (id: string, patch: Partial<Asset>) =>
    setAssets((list) => list.map((a) => (a.id === id ? { ...a, ...patch } : a)));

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
      <BrandHeader brand={brand} current="assets" />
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
            <Button
              variant="ghost"
              size="sm"
              onClick={() => uploads.clear((r) => r.status === "done")}
            >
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

      {show === "error" && (
        <Banner
          variant="danger"
          title="Couldn't load your assets"
          description="Check your connection and try again."
          action={
            <Button variant="secondary" size="sm" onClick={() => setShow("ready")}>
              Try again
            </Button>
          }
        />
      )}

      {show === "ready" && !empty && requests.length > 0 && (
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
                        <Badge variant="success">{`${r.filesReceived} files received`}</Badge>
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
                      <Link href={`/prototype/p/${r.token}`} target="_blank">
                        Open link
                      </Link>
                    </Button>
                    {r.status === "expired" && (
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() =>
                          sendRequest({ email: r.sentTo, pin: null, token: `${brand.id}-photos` })
                        }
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

      {show === "loading" && (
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

      {show === "ready" && empty && (
        <Card className="items-center gap-6 p-12 text-center lg:p-12">
          <p className="text-body">No photos yet. Ask the owner to send some from their phone.</p>
          <Button onClick={openRequest}>Request photos</Button>
        </Card>
      )}

      {show === "ready" && !empty && (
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
                    setSheetId(a.id);
                    returnFocus.remember();
                    setSheetOpen(true);
                  }}
                />
              ))}
            </div>
          )}
        </section>
      )}

      <AssetSheet
        asset={sheetAsset}
        current={sheetAsset ? current[sheetAsset.id] : 0}
        open={sheetOpen && Boolean(sheetAsset)}
        onOpenChange={setSheetOpen}
        onCloseAutoFocus={returnFocus.onCloseAutoFocus}
        onSaveAlt={(alt) => {
          update(sheetId!, { alt });
          toast({ title: "Alt text saved", variant: "success" });
        }}
        onConfirmRights={() => {
          update(sheetId!, { rights: "confirmed", confirmedBy: userName });
          toast({ title: "Rights confirmed", variant: "success" });
        }}
        onRestore={(i) => {
          setCurrent((c) => ({ ...c, [sheetId!]: i }));
          toast({ title: `${versionName(i)} restored`, variant: "success" });
        }}
        onDelete={() => {
          const index = assets.findIndex((a) => a.id === sheetId);
          const removed = assets[index];
          setSheetOpen(false);
          setAssets((list) => list.filter((a) => a.id !== removed.id));
          toast({
            title: "Asset deleted",
            action: {
              label: "Undo",
              altText: "Undo deleting the asset",
              onClick: () =>
                setAssets((list) => [...list.slice(0, index), removed, ...list.slice(index)]),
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
            brandId={brand.id}
            defaultEmail={brand.ownerEmail}
            shots={shots}
            pin={pin}
            expires={day(expires, "d MMM yyyy")}
            basePath="/prototype"
            sent={sent}
            onSend={(r) => {
              setSent(r);
              sendRequest(r);
            }}
            footer={(send) => (
              <DialogFooter>
                <DialogClose asChild>
                  <Button type="button" variant="secondary">
                    Cancel
                  </Button>
                </DialogClose>
                {send}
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

      <PrototypeStates hint="Pick a state, or make the next file you upload fail.">
        <PrototypeShow value={show} options={shows} onChange={setShow} />
        <PrototypeSwitch label="Fail the next file" checked={failNext} onChange={setFailNext} />
      </PrototypeStates>
    </div>
  );
}
