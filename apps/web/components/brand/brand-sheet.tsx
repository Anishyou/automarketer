import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { BrandMark } from "./brand-mark";

export type SheetPhoto = { src: string; alt: string };
// Which parts the crawl has found so far; photos is how many.
export type SheetForming = {
  name: boolean;
  tagline: boolean;
  colours: boolean;
  logo: boolean;
  fonts: boolean;
  photos: number;
};

// Found parts fade in; reduced motion shows them at once (global rule).
const reveal =
  "animate-in fade-in-0 duration-(--duration-slow) ease-standard [animation-fill-mode:backwards]";

// The brand's identity as one composed sheet: mark, name, tagline, colours, fonts and photos.
// While `forming`, each part not found yet is a Skeleton in its final shape.
export function BrandSheet({
  name,
  tagline,
  logo,
  colours,
  fonts,
  photos,
  forming,
  className,
}: {
  name: string;
  tagline: string;
  logo: string | null;
  colours: string[];
  fonts: string[];
  photos: SheetPhoto[];
  forming?: SheetForming;
  className?: string;
}) {
  const has = (part: Exclude<keyof SheetForming, "photos">) => !forming || forming[part];
  const anim = forming ? reveal : undefined;
  const shown = forming ? photos.slice(0, forming.photos) : photos.slice(0, 3);
  const cells = forming ? 3 : shown.length;
  const { photos: found, ...parts } = forming ?? { photos: photos.length };
  const done = Object.values(parts).every(Boolean) && found >= Math.min(3, photos.length);

  return (
    <Card
      aria-busy={done ? undefined : true}
      className={cn(
        "grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,320px)] lg:gap-8 lg:p-8",
        cells === 0 && "lg:grid-cols-1",
        className,
      )}
    >
      {cells > 0 && (
        <div
          className={cn(
            "grid aspect-[4/3] grid-cols-[2fr_1fr] grid-rows-2 gap-1 overflow-hidden rounded-lg lg:col-start-2 lg:row-start-1",
            cells === 1 && "grid-cols-1 grid-rows-1",
            cells === 2 && "grid-cols-2 grid-rows-1",
          )}
        >
          {Array.from({ length: cells }, (_, i) => {
            const cell = cn("size-full", cells === 3 && i === 0 && "row-span-2");
            const photo = shown[i];
            return photo ? (
              // eslint-disable-next-line @next/next/no-img-element -- a local fixture image
              <img
                key={photo.src}
                src={photo.src}
                alt={photo.alt}
                className={cn(cell, "object-cover", anim)}
              />
            ) : (
              <Skeleton key={i} className={cn(cell, "rounded-none")} />
            );
          })}
        </div>
      )}
      <div className="flex min-w-0 flex-col gap-6 lg:col-start-1 lg:row-start-1">
        <div className="flex flex-col gap-4">
          {has("logo") ? (
            <BrandMark
              name={name}
              logo={logo}
              colour={colours[0]}
              size={96}
              className={cn("size-16 lg:size-24", anim)}
            />
          ) : (
            <Skeleton className="size-16 rounded-lg lg:size-24" />
          )}
          <div className="flex flex-col gap-1">
            {has("name") ? (
              <p className={cn("text-display break-words", anim)}>{name}</p>
            ) : (
              <Skeleton className="h-10 w-3/5" />
            )}
            {has("tagline") ? (
              <p className={cn("text-headline font-normal text-muted-foreground", anim)}>
                {tagline}
              </p>
            ) : (
              <Skeleton className="h-6 w-4/5" />
            )}
          </div>
        </div>
        <div className="flex flex-col gap-3">
          {has("colours") ? (
            <ul aria-label="Brand colours" className="flex flex-wrap gap-4">
              {colours.map((hex, i) => (
                <li
                  key={`${hex}-${i}`}
                  className={cn("flex flex-col items-center gap-1", anim)}
                  style={forming ? { animationDelay: `${i * 60}ms` } : undefined}
                >
                  <span
                    aria-hidden
                    className="size-8 rounded-full ring-1 ring-border ring-inset"
                    style={{ backgroundColor: hex }}
                  />
                  <span className="text-caption tabular-nums">
                    <span className="sr-only">Colour </span>
                    {hex}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <div className="flex gap-4">
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="size-8 rounded-full" />
              ))}
            </div>
          )}
          {has("fonts")
            ? fonts.length > 0 && (
                <p className={cn("text-caption text-muted-foreground", anim)}>
                  {fonts.length === 1
                    ? `Headings in ${fonts[0]}`
                    : `Headings in ${fonts[0]}, text in ${fonts[1]}`}
                </p>
              )
            : forming && <Skeleton className="h-4 w-40" />}
        </div>
      </div>
    </Card>
  );
}
