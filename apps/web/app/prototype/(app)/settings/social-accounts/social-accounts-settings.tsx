"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { BrandMark } from "@/components/brand/brand-mark";
import { platform, platforms, type Platform, type SocialAccount } from "@/components/brand/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useToast } from "@/components/ui/toast";
import { initials } from "@/lib/utils";
import { Rows, SettingsHeader } from "../settings-frame";

export type SocialBrand = {
  id: string;
  name: string;
  logo: string | null;
  colour: string | null;
  timezone: string;
  workspaceName: string;
};
type Status = SocialAccount["status"] | "disconnected" | "none";
type Show = "expiring" | "expired" | "fine";
type Target = { brand: SocialBrand; platform: Platform };

const key = (brandId: string, p: Platform) => `${brandId}:${p}`;

export function SocialAccountsSettings({
  brands,
  accounts,
  handles,
}: {
  brands: SocialBrand[];
  accounts: SocialAccount[];
  handles: Record<string, Partial<Record<Platform, string>>>; // what the partner window offers
}) {
  const { show: toast } = useToast();
  const initial = React.useMemo(
    () => Object.fromEntries(accounts.map((a) => [key(a.brandId, a.platform), a.status])),
    [accounts],
  ) as Record<string, Status>;
  const [show, setShow] = React.useState<Show>("expiring");
  const [status, setStatus] = React.useState(initial);
  const [target, setTarget] = React.useState<Target | null>(null);
  const from = React.useRef<HTMLElement | null>(null);

  const statusOf = (b: string, p: Platform) => status[key(b, p)] ?? "none";
  const account = (b: string, p: Platform) =>
    accounts.find((a) => a.brandId === b && a.platform === p);
  const handleOf = (b: SocialBrand, p: Platform) =>
    account(b.id, p)?.handle ?? handles[b.id]?.[p] ?? b.name;
  const expires = (b: SocialBrand, p: Platform) => {
    const at = account(b.id, p)?.expiresAt;
    return at ? formatInTimeZone(at, b.timezone, "d MMM") : "soon";
  };
  const open = (t: Target) => {
    from.current = document.activeElement as HTMLElement | null;
    setTarget(t);
  };

  const problems = brands.flatMap((b) =>
    platforms
      .filter((p) => ["expiring", "disconnected"].includes(statusOf(b.id, p.id)))
      .map((p) => ({ brand: b, platform: p.id, status: statusOf(b.id, p.id) })),
  );
  const verb =
    target && statusOf(target.brand.id, target.platform) !== "none" ? "Reconnect" : "Connect";

  return (
    <>
      <SettingsHeader
        title="Social accounts"
        lead="We post to these accounts through our publishing partner. Each brand connects its own."
      />

      {problems.map((x) => {
        const p = platform(x.platform);
        const expiring = x.status === "expiring";
        return (
          <Banner
            key={key(x.brand.id, x.platform)}
            variant={expiring ? "warning" : "danger"}
            title={
              expiring
                ? `${x.brand.name}'s ${p.short} connection ends on ${expires(x.brand, x.platform)}`
                : `${x.brand.name}'s ${p.short} is disconnected`
            }
            description={
              expiring
                ? `Reconnect it so posts keep going out on ${p.short}.`
                : `Posts to ${p.short} are paused until you reconnect.`
            }
            action={
              <Button
                size="sm"
                className="w-max"
                onClick={() => open({ brand: x.brand, platform: x.platform })}
              >
                {`Reconnect ${p.short}`}
              </Button>
            }
          />
        );
      })}

      {brands.map((b) => (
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
              <span className="text-caption text-muted-foreground">{b.workspaceName}</span>
            </div>
          </div>
          <Rows label={`${b.name} accounts`}>
            {platforms.map((p) => {
              const s = statusOf(b.id, p.id);
              return (
                <li key={p.id} className="flex flex-wrap items-center gap-3 p-4">
                  <span
                    aria-hidden
                    className="flex size-10 shrink-0 items-center justify-center rounded-md bg-secondary"
                  >
                    <p.Icon className="size-5" />
                  </span>
                  <div className="flex min-w-0 flex-1 flex-col">
                    <span className="text-body font-medium">{p.name}</span>
                    <span className="truncate text-caption text-muted-foreground">
                      {s === "none" ? "Not connected" : handleOf(b, p.id)}
                    </span>
                  </div>
                  <div className="flex items-center gap-3">
                    {s === "connected" && (
                      <span className="text-caption text-muted-foreground">Connected</span>
                    )}
                    {s === "expiring" && (
                      <Badge variant="warning">{`Token expiring ${expires(b, p.id)}`}</Badge>
                    )}
                    {s === "disconnected" && <Badge variant="danger">Disconnected</Badge>}
                    {s === "none" && (
                      <Button
                        variant="secondary"
                        size="sm"
                        aria-label={`Connect ${p.short} for ${b.name}`}
                        onClick={() => open({ brand: b, platform: p.id })}
                      >
                        Connect
                      </Button>
                    )}
                    {(s === "expiring" || s === "disconnected") && (
                      <Button
                        size="sm"
                        aria-label={`Reconnect ${p.short} for ${b.name}`}
                        onClick={() => open({ brand: b, platform: p.id })}
                      >
                        Reconnect
                      </Button>
                    )}
                  </div>
                </li>
              );
            })}
          </Rows>
        </section>
      ))}

      <Dialog open={target !== null} onOpenChange={(o) => !o && setTarget(null)}>
        {target && (
          <DialogContent
            onCloseAutoFocus={(e) => {
              e.preventDefault();
              // A Reconnect button goes away once connected; then land on the h1.
              const f = from.current;
              (f?.isConnected ? f : document.querySelector<HTMLElement>("main h1"))?.focus();
            }}
          >
            <DialogHeader>
              <DialogTitle>{`${verb} ${platform(target.platform).name}`}</DialogTitle>
              <DialogDescription>
                {`Sign in to ${platform(target.platform).short} in our partner's window, then choose the account ${target.brand.name} posts from.`}
              </DialogDescription>
            </DialogHeader>
            <Card className="flex-row items-center gap-3 lg:p-4">
              <Avatar aria-hidden>
                <AvatarFallback>
                  {initials(handleOf(target.brand, target.platform).replace("@", ""))}
                </AvatarFallback>
              </Avatar>
              <div className="flex min-w-0 flex-col">
                <span className="truncate text-body font-medium">
                  {handleOf(target.brand, target.platform)}
                </span>
                <span className="text-caption text-muted-foreground">Business account</span>
              </div>
            </Card>
            <p className="text-caption text-muted-foreground">
              Prototype: this stands in for the partner&apos;s sign-in window.
            </p>
            <DialogFooter>
              <Button variant="secondary" onClick={() => setTarget(null)}>
                Cancel
              </Button>
              <Button
                onClick={() => {
                  const p = platform(target.platform).short;
                  setStatus((cur) => ({
                    ...cur,
                    [key(target.brand.id, target.platform)]: "connected",
                  }));
                  setTarget(null);
                  toast({
                    title: verb === "Connect" ? `${p} connected` : `${p} reconnected`,
                    description: `Posts for ${target.brand.name} can go out on ${p}.`,
                    variant: "success",
                  });
                }}
              >
                Allow
              </Button>
            </DialogFooter>
          </DialogContent>
        )}
      </Dialog>

      <PrototypeStates hint="See an account whose token is about to expire, one that has expired, or none.">
        <PrototypeShow
          value={show}
          options={[
            { value: "expiring", label: "Token expiring" },
            { value: "expired", label: "Token expired" },
            { value: "fine", label: "No expiring tokens" },
          ]}
          onChange={(v) => {
            setShow(v);
            const next: Record<string, Status> = { ...initial };
            for (const a of accounts)
              if (a.status === "expiring")
                next[key(a.brandId, a.platform)] =
                  v === "expiring" ? "expiring" : v === "expired" ? "disconnected" : "connected";
            setStatus(next);
          }}
        />
      </PrototypeStates>
    </>
  );
}
