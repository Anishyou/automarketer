"use client";

import * as React from "react";
import { platform, platforms, type Platform, type SocialAccount } from "@/components/brand/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import {
  SocialAccountsSettings as SharedSettings,
  type AccountStatus,
  type SocialBrand as SharedBrand,
} from "@/components/settings/social-accounts-settings";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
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

export type SocialBrand = SharedBrand & { workspaceName: string };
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
  ) as Record<string, AccountStatus>;
  const [show, setShow] = React.useState<Show>("expiring");
  const [status, setStatus] = React.useState(initial);
  const [target, setTarget] = React.useState<Target | null>(null);
  const from = React.useRef<HTMLElement | null>(null);

  const statusOf = (b: string, p: Platform) => status[key(b, p)] ?? "none";
  const account = (b: string, p: Platform) =>
    accounts.find((a) => a.brandId === b && a.platform === p);
  const handleOf = (b: SocialBrand, p: Platform) =>
    account(b.id, p)?.handle ?? handles[b.id]?.[p] ?? b.name;
  const open = (t: Target) => {
    from.current = document.activeElement as HTMLElement | null;
    setTarget(t);
  };

  const verb =
    target && statusOf(target.brand.id, target.platform) !== "none" ? "Reconnect" : "Connect";

  return (
    <>
      <SharedSettings
        brands={brands.map((b) => ({
          brand: b,
          rows: platforms.map((p) => ({
            platform: p.id,
            status: statusOf(b.id, p.id),
            handle: handleOf(b, p.id),
            expiresAt: account(b.id, p.id)?.expiresAt,
          })),
        }))}
        onConnect={(brand, p) =>
          open({ brand: brands.find((x) => x.id === brand.id)!, platform: p })
        }
      />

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
            const next: Record<string, AccountStatus> = { ...initial };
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
