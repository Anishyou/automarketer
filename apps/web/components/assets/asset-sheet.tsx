/* eslint-disable @next/next/no-img-element -- local mock files and just-picked files */
"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { Sparkles } from "lucide-react";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { FieldDescription, FieldError } from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";
import { AssetPreview, displayName } from "./asset-tile";
import { areas, formatSize, sourceLabels, typeLabels, type Asset, type ImproveAsk } from "./types";

const day = (iso: string, f = "d MMM") => formatInTimeZone(iso, "Europe/London", f);
// Without its original (deleted, or on a later page) the first one listed is still a version.
const versionName = (i: number, v: Asset) => (v.versionOf ? `Version ${i + 1}` : "Original");

function rightsNote(a: Asset) {
  if (a.source === "owner") return `Sent by the owner on ${day(a.addedAt)}. Rights come with it.`;
  if (a.source === "uploaded") return `Uploaded by ${a.addedBy} on ${day(a.addedAt)}.`;
  if (a.source === "generated")
    return `Made with AI on ${day(a.addedAt)}. It's labelled as AI where platforms support it.`;
  return `From ${a.origin}. Rights confirmed by ${a.confirmedBy}.`;
}

// Everything about one asset: alt text, crops, details, versions and rights (FR-C2, FR-C3, FR-C4).
export function AssetSheet({
  asset,
  versions,
  improving,
  open,
  onOpenChange,
  onSaveAlt,
  onConfirmRights,
  onImprove,
  onOpenVersion,
  onDelete,
  onCloseAutoFocus,
}: {
  asset: Asset | null;
  versions: Asset[]; // this photo and the ones AI made from it, oldest first
  improving: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSaveAlt: (alt: string) => void;
  onConfirmRights: () => void;
  onImprove: (ask: ImproveAsk) => Promise<boolean>;
  onOpenVersion: (version: Asset) => void;
  onDelete: () => void;
  onCloseAutoFocus?: (e: Event) => void;
}) {
  const id = React.useId();
  const [alt, setAlt] = React.useState(asset?.alt ?? "");
  const [altError, setAltError] = React.useState<string | null>(null);
  const [shown, setShown] = React.useState(asset);
  // Reset the form when another asset opens; an alt text that arrives never replaces typed words.
  if (asset && asset !== shown) {
    if (asset.id !== shown?.id || alt === shown.alt) setAlt(asset.alt);
    if (asset.id !== shown?.id) setAltError(null);
    setShown(asset);
  }

  // Another version in the open sheet: its name says so to a screen reader.
  const title = React.useRef<HTMLHeadingElement>(null);
  const before = React.useRef<string | null>(null);
  React.useEffect(() => {
    const id = open ? (asset?.id ?? null) : null;
    if (id && before.current && before.current !== id) title.current?.focus();
    before.current = id;
  }, [open, asset?.id]);

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        aria-describedby={undefined}
        onCloseAutoFocus={onCloseAutoFocus}
        className="gap-6 lg:max-w-[480px]"
      >
        {asset && (
          <>
            <div className="flex flex-col gap-2">
              <AssetPreview
                asset={asset}
                className="max-h-80 min-h-40 w-full rounded-lg bg-card object-contain"
              />
              {asset.type === "video" && (
                <p className="text-caption text-muted-foreground">
                  Video preview isn&apos;t in the prototype.
                </p>
              )}
            </div>
            <SheetHeader>
              <SheetTitle ref={title} tabIndex={-1} className="break-words">
                {displayName(asset)}
              </SheetTitle>
            </SheetHeader>
            <div className="-mt-3 flex flex-wrap gap-2">
              <Badge>{sourceLabels[asset.source]}</Badge>
              {asset.source === "generated" && (
                <Badge>
                  <Sparkles aria-hidden />
                  AI image
                </Badge>
              )}
              {asset.rights === "confirmed" ? (
                <Badge variant="success">Rights confirmed</Badge>
              ) : (
                <Badge variant="warning">Rights unconfirmed</Badge>
              )}
            </div>

            <section className="flex flex-col gap-3">
              <h3 className="text-headline">Rights</h3>
              {asset.rights === "unconfirmed" ? (
                <>
                  <Banner
                    variant="warning"
                    title="Confirm your rights to use this"
                    description={`It came from ${asset.origin}. You can't use it in posts until you confirm.`}
                  />
                  <div className="flex min-h-11 items-center gap-3">
                    <Checkbox
                      id={`${id}-rights`}
                      onCheckedChange={(c) => c === true && onConfirmRights()}
                    />
                    <Label htmlFor={`${id}-rights`} className="text-body font-normal">
                      I have the rights to use this image
                    </Label>
                  </div>
                </>
              ) : (
                <p className="text-body text-muted-foreground">{rightsNote(asset)}</p>
              )}
            </section>

            {asset.type !== "font" && (
              <section className="flex flex-col gap-2">
                <Label htmlFor={`${id}-alt`}>Alt text</Label>
                <Textarea
                  id={`${id}-alt`}
                  value={alt}
                  aria-invalid={Boolean(altError) || undefined}
                  aria-describedby={`${id}-alt-help`}
                  onChange={(e) => setAlt(e.target.value)}
                />
                {altError ? (
                  <FieldError id={`${id}-alt-help`}>{altError}</FieldError>
                ) : (
                  <FieldDescription id={`${id}-alt-help`}>
                    {asset.alt
                      ? "Written by AI. Make it more specific if you can."
                      : asset.type === "image"
                        ? "AI writes one soon after the upload. You can also write your own."
                        : "Describe it in a few words."}
                  </FieldDescription>
                )}
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  className="w-fit"
                  onClick={() => {
                    if (!alt.trim()) return setAltError("Describe the image in a few words.");
                    setAltError(null);
                    onSaveAlt(alt.trim());
                  }}
                >
                  Save alt text
                </Button>
              </section>
            )}

            {asset.type === "image" && asset.rights === "confirmed" && (
              <Improve key={asset.id} running={improving} onImprove={onImprove} />
            )}

            {asset.crops.length > 0 && asset.src && (
              <section className="flex flex-col gap-3">
                <h3 className="text-headline">Crops</h3>
                <div className="grid grid-cols-4 items-end gap-2">
                  {asset.crops.map((ratio) => (
                    <figure key={ratio} className="flex flex-col gap-1">
                      <img
                        src={asset.src!}
                        alt=""
                        className="w-full rounded-md object-cover"
                        style={{
                          aspectRatio: ratio.replace(":", " / "),
                          objectPosition: `${asset.focal.x}% ${asset.focal.y}%`,
                        }}
                      />
                      <figcaption className="text-caption text-muted-foreground">
                        {ratio}
                      </figcaption>
                    </figure>
                  ))}
                </div>
              </section>
            )}

            <section className="flex flex-col gap-3">
              <h3 className="text-headline">Details</h3>
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-body">
                {asset.width && asset.height && (
                  <>
                    <dt className="text-muted-foreground">Dimensions</dt>
                    <dd className="tabular-nums">{`${asset.width} × ${asset.height}`}</dd>
                  </>
                )}
                <dt className="text-muted-foreground">Name</dt>
                <dd className="break-all">{asset.name}</dd>
                <dt className="text-muted-foreground">File size</dt>
                <dd className="tabular-nums">{formatSize(asset.size)}</dd>
                <dt className="text-muted-foreground">Type</dt>
                <dd>{typeLabels[asset.type]}</dd>
                <dt className="text-muted-foreground">Added</dt>
                <dd>{day(asset.addedAt, "d MMM yyyy")}</dd>
                {asset.tags.length > 0 && (
                  <>
                    <dt className="text-muted-foreground">Tags</dt>
                    <dd className="flex flex-wrap gap-1">
                      {asset.tags.map((t) => (
                        <Badge key={t}>{t}</Badge>
                      ))}
                    </dd>
                  </>
                )}
                {asset.colours.length > 0 && (
                  <>
                    <dt className="text-muted-foreground">Colours</dt>
                    <dd className="flex flex-wrap gap-2">
                      {asset.colours.map((c) => (
                        <span
                          key={c}
                          title={c}
                          className="size-6 rounded-full ring-1 ring-border ring-inset"
                          style={{ background: c }}
                        />
                      ))}
                    </dd>
                  </>
                )}
              </dl>
            </section>

            <section className="flex flex-col gap-3">
              <h3 className="text-headline">Versions</h3>
              <ul className="flex flex-col gap-2">
                {versions
                  .map((v, i) => ({ v, name: versionName(i, v) }))
                  .reverse()
                  .map(({ v, name }) => (
                    <li key={v.id} className="flex min-h-11 items-center justify-between gap-2">
                      <span className="flex flex-col">
                        <span className="text-body font-medium">{name}</span>
                        <span className="text-caption text-muted-foreground">
                          {v.versionOf ? `AI generated, ${day(v.addedAt)}` : day(v.addedAt)}
                        </span>
                      </span>
                      {v.id === asset.id ? (
                        <Badge>Current</Badge>
                      ) : (
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          aria-label={`Open ${name}`}
                          onClick={() => onOpenVersion(v)}
                        >
                          Open
                        </Button>
                      )}
                    </li>
                  ))}
              </ul>
            </section>

            <AlertDialog>
              <AlertDialogTrigger asChild>
                <Button type="button" variant="destructive" className="w-fit">
                  Delete asset
                </Button>
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>Delete this asset?</AlertDialogTitle>
                  <AlertDialogDescription>You can restore it for 30 days.</AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel>Cancel</AlertDialogCancel>
                  <AlertDialogAction variant="destructive" onClick={onDelete}>
                    Delete asset
                  </AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}

// Making a new version of a photo from an instruction (FR-C4).
function Improve({
  running,
  onImprove,
}: {
  running: boolean;
  onImprove: (ask: ImproveAsk) => Promise<boolean>;
}) {
  const id = React.useId();
  const [text, setText] = React.useState("");
  const [area, setArea] = React.useState("whole");
  const [error, setError] = React.useState(false);
  return (
    <section className="flex flex-col gap-4">
      <h3 className="text-headline">Improve this photo</h3>
      <div className="flex flex-col gap-2">
        <Label htmlFor={`${id}-ask`}>What should change?</Label>
        <Textarea
          id={`${id}-ask`}
          rows={2}
          maxLength={500}
          placeholder="Make the light warmer"
          value={text}
          disabled={running}
          aria-invalid={error || undefined}
          aria-describedby={`${id}-help`}
          onChange={(e) => {
            setText(e.target.value);
            setError(false);
          }}
        />
        {error ? (
          <FieldError id={`${id}-help`}>Say in a few words what should change.</FieldError>
        ) : (
          <FieldDescription id={`${id}-help`}>
            AI makes a new version. This one stays as it is.
          </FieldDescription>
        )}
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor={`${id}-area`}>Where?</Label>
        <Select value={area} disabled={running} onValueChange={setArea}>
          <SelectTrigger id={`${id}-area`} className="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {areas.map((a) => (
              <SelectItem key={a.value} value={a.value}>
                {a.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <Button
        type="button"
        variant="secondary"
        size="sm"
        className="w-fit"
        loading={running}
        onClick={() => {
          const instruction = text.trim();
          if (instruction.length < 3) return setError(true);
          const box = areas.find((a) => a.value === area)?.box ?? null;
          void onImprove({ instruction, area: box });
        }}
      >
        Make a new version
      </Button>
      <p role="status" className="text-caption text-muted-foreground empty:hidden">
        {running ? "Making it takes about a minute. You can close this meanwhile." : ""}
      </p>
    </section>
  );
}
