"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { BrandMark } from "@/components/brand/brand-mark";
import { platform, type Platform } from "@/components/brand/types";
import { Rows, SettingsHeader } from "@/components/settings/section";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { DisabledReason } from "@/components/ui/tooltip";

export type SocialBrand = {
  id: string;
  name: string;
  logo: string | null;
  colour: string | null;
  timezone: string;
  workspaceName?: string;
};
export type AccountStatus = "connected" | "expiring" | "disconnected" | "none";
export type AccountRow = {
  platform: Platform;
  status: AccountStatus;
  handle: string | null; // shown unless "none"
  expiresAt?: string | null; // when an expiring token ends
};

const VIEWER = "Ask an owner, admin or editor to connect accounts";

// Social accounts (FR-H8): exactly the rows given per brand, a problem Banner for each expiring
// or disconnected account, and Connect / Reconnect through `onConnect`. While `pending` (the
// pressed account) is set, that button loads and every other one is disabled.
export function SocialAccountsSettings({
  brands,
  canConnect = true,
  pending = null,
  onConnect,
  notice,
}: {
  brands: { brand: SocialBrand; rows: AccountRow[] }[];
  canConnect?: boolean;
  pending?: { brandId: string; platform: Platform } | null;
  onConnect: (brand: SocialBrand, platform: Platform) => void;
  notice?: React.ReactNode; // under the header, above the problem Banners
}) {
  const expires = (b: SocialBrand, r: AccountRow) =>
    r.expiresAt ? formatInTimeZone(r.expiresAt, b.timezone, "d MMM") : "soon";
  const connect = (b: SocialBrand, r: AccountRow, label: string, child: React.ReactNode) => {
    const pressed = pending?.brandId === b.id && pending.platform === r.platform;
    const reconnect = r.status !== "none";
    return (
      <DisabledReason reason={canConnect ? undefined : VIEWER}>
        <Button
          variant={reconnect ? "default" : "secondary"}
          size="sm"
          className="w-max"
          aria-label={label}
          loading={pressed}
          disabled={!canConnect || (pending !== null && !pressed)}
          onClick={() => onConnect(b, r.platform)}
        >
          {child}
        </Button>
      </DisabledReason>
    );
  };
  const problems = brands.flatMap(({ brand, rows }) =>
    rows
      .filter((r) => r.status === "expiring" || r.status === "disconnected")
      .map((r) => ({ brand, r })),
  );

  return (
    <>
      <SettingsHeader
        title="Social accounts"
        lead="We post to these accounts through our publishing partner. Each brand connects its own."
      />
      {notice}

      {problems.map(({ brand: b, r }) => {
        const p = platform(r.platform);
        const expiring = r.status === "expiring";
        return (
          <Banner
            key={`${b.id}:${r.platform}`}
            variant={expiring ? "warning" : "danger"}
            title={
              expiring
                ? `${b.name}'s ${p.short} connection ends on ${expires(b, r)}`
                : `${b.name}'s ${p.short} is disconnected`
            }
            description={
              expiring
                ? `Reconnect it so posts keep going out on ${p.short}.`
                : `Posts to ${p.short} are paused until you reconnect.`
            }
            action={connect(b, r, `Reconnect ${p.short}`, `Reconnect ${p.short}`)}
          />
        );
      })}

      {brands.map(({ brand: b, rows }) => (
        <section key={b.id} aria-labelledby={`social-${b.id}`} className="flex flex-col gap-3">
          <div className="flex items-center gap-3">
            <BrandMark
              name={b.name}
              logo={b.logo}
              colour={b.colour}
              size={32}
              className="rounded-full"
            />
            <div className="flex min-w-0 flex-col">
              <h2 id={`social-${b.id}`} className="truncate text-headline">
                {b.name}
              </h2>
              {b.workspaceName && (
                <span className="text-caption text-muted-foreground">{b.workspaceName}</span>
              )}
            </div>
          </div>
          <Rows label={`${b.name} accounts`}>
            {rows.map((r) => {
              const p = platform(r.platform);
              return (
                <li key={r.platform} className="flex flex-wrap items-center gap-3 p-4">
                  <span
                    aria-hidden
                    className="flex size-10 shrink-0 items-center justify-center rounded-md bg-secondary"
                  >
                    <p.Icon className="size-5" />
                  </span>
                  <div className="flex min-w-0 flex-1 flex-col">
                    <span className="text-body font-medium">{p.name}</span>
                    <span className="truncate text-caption text-muted-foreground">
                      {r.status === "none" ? "Not connected" : r.handle}
                    </span>
                  </div>
                  <div className="flex items-center gap-3">
                    {r.status === "connected" && (
                      <span className="text-caption text-muted-foreground">Connected</span>
                    )}
                    {r.status === "expiring" && (
                      <Badge variant="warning">{`Token expiring ${expires(b, r)}`}</Badge>
                    )}
                    {r.status === "disconnected" && <Badge variant="danger">Disconnected</Badge>}
                    {r.status === "none" &&
                      connect(b, r, `Connect ${p.short} for ${b.name}`, "Connect")}
                    {(r.status === "expiring" || r.status === "disconnected") &&
                      connect(b, r, `Reconnect ${p.short} for ${b.name}`, "Reconnect")}
                  </div>
                </li>
              );
            })}
          </Rows>
        </section>
      ))}
    </>
  );
}
