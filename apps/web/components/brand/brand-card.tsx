import type * as React from "react";
import Link from "next/link";
import { formatInTimeZone } from "date-fns-tz";
import { CalendarDays, ChevronRight, Inbox, Plug, type LucideIcon } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { BrandMark } from "./brand-mark";
import { industryLabel, platform, type Platform } from "./types";

export type BrandCardBrand = {
  id: string;
  name: string;
  vertical: string;
  timezone: string;
  logo: string | null;
  colour: string | null;
  covers: { src: string; alt: string }[]; // up to three rights-confirmed photos
  nextPost: { at: string; platform: Platform } | null;
  needsReview: number;
  accounts: { platform: Platform; status: "connected" | "expiring" }[];
};

// Problems are the only blue text on a card.
export const problemLink = "rounded-sm text-link underline-offset-4 hover:underline";
const row = "-mx-2 flex min-h-11 items-center gap-3 rounded-md px-2 text-body";

function RowLink({
  Icon,
  href,
  children,
}: {
  Icon: LucideIcon;
  href: string;
  children: React.ReactNode;
}) {
  return (
    <Link
      href={href}
      className={cn(row, "transition-colors duration-(--duration-fast) hover:bg-accent")}
    >
      <Icon className="size-5 shrink-0 text-muted-foreground" aria-hidden />
      <span className="min-w-0 flex-1">{children}</span>
      <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
    </Link>
  );
}

function Row({ Icon, children }: { Icon: LucideIcon; children: React.ReactNode }) {
  return (
    <div className={row}>
      <Icon className="size-5 shrink-0 text-muted-foreground" aria-hidden />
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1">{children}</div>
    </div>
  );
}

export const nextPostText = (brand: BrandCardBrand) =>
  brand.nextPost &&
  `Next post ${formatInTimeZone(brand.nextPost.at, brand.timezone, "EEE d MMM, HH:mm")}`;

// The next post's platform as an icon that reads "on Instagram".
export function PlatformIcon({ id }: { id: Platform }) {
  const p = platform(id);
  return (
    <>
      <p.Icon className="ml-1.5 inline size-4 align-[-2px] text-muted-foreground" aria-hidden />
      <span className="sr-only">{` on ${p.short}`}</span>
    </>
  );
}

// The account health: plain when fine, a badge and a link when it needs you.
export function Health({ brand, basePath }: { brand: BrandCardBrand; basePath: string }) {
  const expiring = brand.accounts.find((a) => a.status === "expiring");
  if (brand.accounts.length === 0)
    return (
      <>
        <Badge>No accounts</Badge>
        <Link href={`${basePath}/settings/social-accounts`} className={problemLink}>
          Connect accounts
        </Link>
      </>
    );
  if (expiring)
    return (
      <>
        <Badge variant="warning">Token expiring</Badge>
        <Link href={`${basePath}/settings/social-accounts`} className={problemLink}>
          {`Reconnect ${platform(expiring.platform).short}`}
        </Link>
      </>
    );
  return (
    <>
      <span>Connected</span>
      <span className="text-muted-foreground">
        {brand.accounts.map((a) => platform(a.platform).short).join(", ")}
      </span>
    </>
  );
}

// The photo strip: the brand's own photos, or its colour with "No photos yet".
function Strip({ brand }: { brand: BrandCardBrand }) {
  const photos = brand.covers.slice(0, 3);
  if (photos.length === 0)
    return (
      <div
        className={cn(
          "flex aspect-video items-center justify-center",
          brand.colour ? "ring-1 ring-border ring-inset" : "bg-secondary",
        )}
        style={brand.colour ? { backgroundColor: brand.colour } : undefined}
      >
        <span className="rounded-full bg-secondary px-3 py-1 text-caption text-muted-foreground">
          No photos yet
        </span>
      </div>
    );
  return (
    <div
      className={cn(
        "grid aspect-video gap-1 overflow-hidden",
        photos.length === 3 && "grid-cols-[2fr_1fr] grid-rows-2",
        photos.length === 2 && "grid-cols-2",
      )}
    >
      {photos.map((p, i) => (
        // eslint-disable-next-line @next/next/no-img-element -- a local fixture image
        <img
          key={p.src}
          src={p.src}
          alt=""
          className={cn(
            "size-full min-h-0 object-cover",
            photos.length === 3 && i === 0 && "row-span-2",
          )}
        />
      ))}
    </div>
  );
}

// Each link is its own focus stop; the card itself is not a link.
export function BrandCard({
  brand,
  workspaceName,
  basePath,
}: {
  brand: BrandCardBrand;
  workspaceName: string;
  basePath: string;
}) {
  const href = (section: string) => `${basePath}/brands/${brand.id}/${section}`;

  return (
    <Card className="gap-0 overflow-hidden p-0 lg:p-0">
      <Strip brand={brand} />
      <div className="flex flex-col gap-2 p-4">
        <div className="flex min-w-0 items-center gap-3">
          <BrandMark name={brand.name} logo={brand.logo} colour={brand.colour} size={40} />
          <div className="flex min-w-0 flex-col">
            <Link
              href={href("profile")}
              className="truncate rounded-sm text-headline underline-offset-4 hover:underline"
            >
              {brand.name}
            </Link>
            <span className="truncate text-caption text-muted-foreground">
              {`${industryLabel(brand.vertical)}, ${workspaceName}`}
            </span>
          </div>
        </div>
        <div className="flex flex-col">
          {brand.nextPost ? (
            <RowLink Icon={CalendarDays} href={href("calendar")}>
              {nextPostText(brand)}
              <PlatformIcon id={brand.nextPost.platform} />
            </RowLink>
          ) : (
            <Row Icon={CalendarDays}>
              <span className="text-muted-foreground">Nothing planned yet</span>
              <Link href={href("strategy")} className={problemLink}>
                Plan posts
              </Link>
            </Row>
          )}
          {brand.needsReview > 0 ? (
            <RowLink Icon={Inbox} href={`${basePath}/review`}>
              {`${brand.needsReview} to review`}
            </RowLink>
          ) : (
            <Row Icon={Inbox}>
              <span className="text-muted-foreground">Nothing to review</span>
            </Row>
          )}
          <Row Icon={Plug}>
            <Health brand={brand} basePath={basePath} />
          </Row>
        </div>
      </div>
    </Card>
  );
}

// The List view's row (agency scale): mark, name and industry, next post, review count, health.
export function BrandRow({ brand, basePath }: { brand: BrandCardBrand; basePath: string }) {
  const href = (section: string) => `${basePath}/brands/${brand.id}/${section}`;
  const quiet = "rounded-sm underline-offset-4 hover:underline";
  return (
    <li className="grid min-h-16 grid-cols-[32px_minmax(0,1fr)] items-center gap-x-3 gap-y-1 px-4 py-3 lg:grid-cols-[32px_minmax(0,1fr)_minmax(0,16rem)_8rem_minmax(0,14rem)]">
      <BrandMark name={brand.name} logo={brand.logo} colour={brand.colour} size={32} />
      <div className="flex min-w-0 flex-col">
        <Link href={href("profile")} className={cn("truncate text-body font-medium", quiet)}>
          {brand.name}
        </Link>
        <span className="truncate text-caption text-muted-foreground">
          {industryLabel(brand.vertical)}
        </span>
      </div>
      <div className="col-start-2 text-caption lg:col-start-auto lg:text-body">
        {brand.nextPost ? (
          <Link href={href("calendar")} className={quiet}>
            {nextPostText(brand)}
            <PlatformIcon id={brand.nextPost.platform} />
          </Link>
        ) : (
          <span className="text-muted-foreground">Nothing planned yet</span>
        )}
      </div>
      <div className="col-start-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-caption lg:contents lg:text-body">
        <div>
          {brand.needsReview > 0 ? (
            <Link href={`${basePath}/review`} className={quiet}>
              {`${brand.needsReview} to review`}
            </Link>
          ) : (
            <span className="text-muted-foreground">Nothing to review</span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Health brand={brand} basePath={basePath} />
        </div>
      </div>
    </li>
  );
}
