import type * as React from "react";
import Link from "next/link";
import { formatInTimeZone } from "date-fns-tz";
import { CalendarDays, Inbox, Plug, type LucideIcon } from "lucide-react";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { initials } from "@/lib/utils";
import { industryLabel, platform, type Platform } from "./types";

export type BrandCardBrand = {
  id: string;
  name: string;
  vertical: string;
  timezone: string;
  logo: string | null;
  nextPost: { at: string; platform: Platform } | null;
  needsReview: number;
  accounts: { platform: Platform; status: "connected" | "expiring" }[];
};

const link = "rounded-sm text-link underline-offset-4 hover:underline";

// The icon stays put; only the text after it wraps.
function Row({ Icon, children }: { Icon: LucideIcon; children: React.ReactNode }) {
  return (
    <div className="flex items-start gap-2 text-body">
      <Icon className="mt-1 size-4 shrink-0 text-muted-foreground" aria-hidden />
      <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">{children}</div>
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
  const expiring = brand.accounts.find((a) => a.status === "expiring");

  return (
    <Card className="gap-3 lg:p-4">
      <div className="flex min-w-0 items-center gap-3">
        <Avatar size="lg" shape="square" aria-hidden>
          {brand.logo && <AvatarImage src={brand.logo} alt="" />}
          <AvatarFallback>{initials(brand.name)}</AvatarFallback>
        </Avatar>
        <div className="flex min-w-0 flex-col">
          <Link
            href={href("profile")}
            data-brand-link
            className="truncate rounded-sm text-headline hover:text-link"
          >
            {brand.name}
          </Link>
          <span className="truncate text-caption text-muted-foreground">
            {workspaceName} · {industryLabel(brand.vertical)}
          </span>
        </div>
      </div>
      <Row Icon={CalendarDays}>
        {brand.nextPost ? (
          <Link href={href("calendar")} className={link}>
            {`Next post ${formatInTimeZone(brand.nextPost.at, brand.timezone, "EEE d MMM, HH:mm")} · ${platform(brand.nextPost.platform).short}`}
          </Link>
        ) : (
          <>
            <span className="text-muted-foreground">Nothing planned yet</span>
            <Link href={href("strategy")} className={link}>
              Plan posts
            </Link>
          </>
        )}
      </Row>
      <Row Icon={Inbox}>
        {brand.needsReview > 0 ? (
          <Link href={`${basePath}/review`} className={link}>
            {`${brand.needsReview} to review`}
          </Link>
        ) : (
          <span className="text-muted-foreground">Nothing to review</span>
        )}
      </Row>
      <Row Icon={Plug}>
        {brand.accounts.length === 0 ? (
          <>
            <Badge>No accounts</Badge>
            <Link href={`${basePath}/settings/social-accounts`} className={link}>
              Connect accounts
            </Link>
          </>
        ) : expiring ? (
          <>
            <Badge variant="warning">Token expiring</Badge>
            <Link href={`${basePath}/settings/social-accounts`} className={link}>
              {`Reconnect ${platform(expiring.platform).short}`}
            </Link>
          </>
        ) : (
          <>
            <Badge variant="success">Connected</Badge>
            <span className="text-caption text-muted-foreground">
              {brand.accounts.map((a) => platform(a.platform).short).join(", ")}
            </span>
          </>
        )}
      </Row>
    </Card>
  );
}
