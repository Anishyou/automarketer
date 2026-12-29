"use client";

import * as React from "react";
import Link from "next/link";
import { AssetTile } from "@/components/assets/asset-tile";
import type { Asset } from "@/components/assets/types";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";

export type PhotoPage = { items: Asset[]; next: string | null };

// "Choose a photo" (FR-G2): the brand's images from the library, a page at a time; crawled ones
// whose rights the brand hasn't confirmed are left out, as post generation leaves them out.
export function PhotoPicker({
  open,
  onOpenChange,
  brandId,
  current,
  loadPhotos,
  onChoose,
  assetsHref,
  onCloseAutoFocus,
  realOnly = false,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  brandId: string;
  current: string | null;
  loadPhotos: (brandId: string, cursor: string | null) => Promise<PhotoPage>;
  onChoose: (asset: Asset) => void;
  assetsHref: string;
  onCloseAutoFocus: (e: Event) => void;
  realOnly?: boolean; // leaves AI images out: a video shows only real photos
}) {
  const [items, setItems] = React.useState<Asset[]>([]);
  const [next, setNext] = React.useState<string | null>(null);
  const [state, setState] = React.useState<"loading" | "more" | "error" | "ready">("loading");
  const [failed, setFailed] = React.useState<string | null>(null); // the cursor that failed
  const list = React.useRef<HTMLUListElement>(null);
  const uid = React.useId();
  const run = React.useRef(0);
  const loader = React.useRef(loadPhotos);
  React.useEffect(() => {
    loader.current = loadPhotos;
  });

  const load = React.useCallback(
    async (cursor: string | null) => {
      const mine = ++run.current;
      setState(cursor ? "more" : "loading");
      try {
        const page = await loader.current(brandId, cursor);
        if (mine !== run.current) return; // closed or reloaded meanwhile
        const images = page.items.filter(
          (a) =>
            a.type === "image" &&
            a.rights !== "unconfirmed" &&
            !(realOnly && a.source === "generated"),
        );
        setItems((have) => (cursor ? [...have, ...images] : images));
        setNext(page.next);
        setState("ready");
        // Focus goes to the first tile the page added.
        if (cursor && images[0])
          requestAnimationFrame(() =>
            list.current
              ?.querySelector<HTMLElement>(`[data-asset-id="${images[0].id}"] button`)
              ?.focus(),
          );
      } catch {
        if (mine !== run.current) return;
        setFailed(cursor);
        setState("error");
      }
    },
    [brandId, realOnly],
  );

  React.useEffect(() => {
    if (!open) return;
    setItems([]);
    setNext(null);
    void load(null);
    return () => {
      run.current += 1;
    };
  }, [open, load]);

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="auto" onCloseAutoFocus={onCloseAutoFocus} aria-describedby={undefined}>
        <SheetHeader>
          <SheetTitle>Choose a photo</SheetTitle>
        </SheetHeader>
        {state === "error" && (
          <Banner
            variant="danger"
            title="Couldn't load your photos"
            description="Check your connection and try again."
            action={
              <Button variant="secondary" size="sm" onClick={() => void load(failed)}>
                Try again
              </Button>
            }
          />
        )}
        {state === "loading" && (
          <div aria-busy="true" className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-2">
            <span className="sr-only">Loading</span>
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="aspect-square rounded-lg" />
            ))}
          </div>
        )}
        {state === "ready" && items.length === 0 && !next && (
          <div className="flex flex-col items-start gap-3">
            <p className="text-body text-muted-foreground">No photos yet. Add some in Assets.</p>
            <Button variant="secondary" asChild>
              <Link href={assetsHref}>Go to assets</Link>
            </Button>
          </div>
        )}
        {items.length > 0 && (
          <ul ref={list} className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-2">
            {items.map((a) => (
              <li
                key={a.id}
                data-asset-id={a.id}
                aria-current={a.id === current ? "true" : undefined}
                className="flex flex-col gap-1"
                // The current tile's button is described by its "Current" Badge.
                ref={(li) => {
                  const button = li?.querySelector("button");
                  if (a.id === current) button?.setAttribute("aria-describedby", `${uid}-current`);
                  else button?.removeAttribute("aria-describedby");
                }}
              >
                <AssetTile asset={a} onOpen={() => onChoose(a)} />
                {a.id === current && (
                  <Badge id={`${uid}-current`} variant="accent" className="w-max">
                    Current
                  </Badge>
                )}
              </li>
            ))}
          </ul>
        )}
        {next && state !== "error" && (
          <Button
            variant="secondary"
            className="self-start"
            loading={state === "more"}
            onClick={() => void load(next)}
          >
            Show more photos
          </Button>
        )}
      </SheetContent>
    </Sheet>
  );
}
