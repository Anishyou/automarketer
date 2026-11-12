"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { Platform } from "@/components/brand/types";
import { TryAgainBanner } from "@/components/post/post-detail";
import { SettingsHeader } from "@/components/settings/section";
import {
  SocialAccountsSettings,
  type AccountRow,
} from "@/components/settings/social-accounts-settings";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { api, ApiError } from "@/lib/api/client";
import { isSafeUrl } from "@/lib/api/post-detail";
import type { components } from "@/lib/api/schema";
import { toView, useBrandHeader } from "@/lib/api/strategy";

type Out = components["schemas"]["SocialAccountsOut"];
type SyncProblem = { message: string; retry: boolean };

const PARTNER = "Couldn't check with our publishing partner";
const lead =
  "We post to these accounts through our publishing partner. Each brand connects its own.";

function OpenBrand() {
  return (
    <>
      <SettingsHeader title="Social accounts" lead={lead} />
      <div className="flex flex-col items-start gap-4">
        <p className="text-body">Open a brand to see its social accounts.</p>
        <Button variant="secondary" asChild>
          <Link href="/brands">Go to brands</Link>
        </Button>
      </div>
    </>
  );
}

const toRows = (out: Out): AccountRow[] =>
  out.items.map((i) => ({
    platform: toView(i.platform),
    status: i.status === "not_connected" ? "none" : i.status,
    handle: i.handle,
  }));

// Social accounts on the API (FR-H8): one brand from ?brand=, its rows from GET …/social-accounts,
// then one sync with the partner (which also picks up a return from the partner's page).
export function ApiSocialAccounts({ brandId }: { brandId: string | null }) {
  return (
    <div className="flex max-w-3xl flex-col gap-6">
      {brandId ? <Accounts brandId={brandId} /> : <OpenBrand />}
    </div>
  );
}

function Accounts({ brandId }: { brandId: string }) {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/me");
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  const brand = useBrandHeader(brandId);
  // useBrandHeader's query, read from the cache (this component re-renders with it).
  const profileFailed = queryClient.getQueryState(["profile", brandId])?.status === "error";
  const params = { params: { path: { brand_id: brandId } } };
  const list = useQuery({
    queryKey: ["social-accounts", brandId],
    retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 3,
    queryFn: async () => {
      const { data, error, response } = await api.GET(
        "/v1/brands/{brand_id}/social-accounts",
        params,
      );
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });

  const [problem, setProblem] = React.useState<SyncProblem | null>(null);
  const [syncing, setSyncing] = React.useState(false);
  const sync = React.useCallback(async () => {
    setSyncing(true);
    try {
      const { data, error, response } = await api.POST(
        "/v1/brands/{brand_id}/social-accounts/sync",
        { params: { path: { brand_id: brandId } } },
      );
      if (data) {
        queryClient.setQueryData(["social-accounts", brandId], data);
        setProblem(null);
      } else if (response.status === 403) setProblem(null);
      else if (response.status === 409)
        setProblem({
          message: (error as { error?: { message?: string } })?.error?.message ?? "",
          retry: false,
        });
      else setProblem({ message: "These may be out of date. Try again in a minute.", retry: true });
    } catch {
      setProblem({ message: "These may be out of date. Try again in a minute.", retry: true });
    }
    setSyncing(false);
  }, [brandId, queryClient]);
  const loaded = Boolean(list.data);
  const synced = React.useRef(false);
  React.useEffect(() => {
    if (!loaded || synced.current) return;
    synced.current = true;
    void sync();
  }, [loaded, sync]);

  const [pending, setPending] = React.useState<{ brandId: string; platform: Platform } | null>(
    null,
  );
  // Back from the partner through the back/forward cache: the page is live again.
  React.useEffect(() => {
    const back = (e: PageTransitionEvent) => {
      if (!e.persisted) return;
      setPending(null);
      void sync();
    };
    window.addEventListener("pageshow", back);
    return () => window.removeEventListener("pageshow", back);
  }, [sync]);

  const connect = async (platform: Platform) => {
    if (pending) return;
    setPending({ brandId, platform });
    let description = "Check your connection and try again.";
    try {
      const { data, error, response } = await api.POST(
        "/v1/brands/{brand_id}/social-accounts/connect",
        { ...params, body: { return_to: "settings" } },
      );
      if (data && isSafeUrl(data.url)) return window.location.assign(data.url);
      const message = (error as { error?: { message?: string } } | undefined)?.error?.message;
      if (response.status === 403) {
        setPending(null);
        return toast({
          variant: "error",
          title: "You can't connect accounts",
          description: "Ask an owner, admin or editor to connect them.",
        });
      }
      if ((response.status === 502 || response.status === 409) && message) description = message;
    } catch {}
    setPending(null);
    toast({ variant: "error", title: "Couldn't connect", description });
  };

  if (list.error instanceof ApiError && [404, 422].includes(list.error.status))
    return <OpenBrand />;
  if (list.isError)
    return (
      <>
        <SettingsHeader title="Social accounts" lead={lead} />
        <TryAgainBanner
          title="Couldn't load social accounts"
          description="Check your connection and try again."
          onRetry={async () => !(await list.refetch()).isError}
        />
      </>
    );
  if (!list.data || !(brand.name || profileFailed))
    return (
      <>
        <SettingsHeader title="Social accounts" lead={lead} />
        <div aria-busy="true" className="flex flex-col divide-y rounded-2xl border">
          <span className="sr-only">Loading</span>
          {[0, 1, 2].map((i) => (
            <div key={i} className="flex items-center gap-3 p-4">
              <Skeleton className="size-10" />
              <Skeleton className="h-5 w-40" />
            </div>
          ))}
        </div>
      </>
    );

  return (
    <SocialAccountsSettings
      brands={[
        {
          brand: { ...brand, name: brand.name || "This brand", timezone: "UTC" },
          rows: toRows(list.data),
        },
      ]}
      canConnect={me.data?.memberships[0]?.role !== "viewer"}
      pending={pending}
      onConnect={(_, platform) => void connect(platform)}
      notice={
        problem && (
          <Banner
            variant="warning"
            title={PARTNER}
            description={problem.message}
            action={
              problem.retry && (
                <Button
                  variant="secondary"
                  size="sm"
                  className="w-max"
                  loading={syncing}
                  onClick={() => void sync()}
                >
                  Try again
                </Button>
              )
            }
          />
        )
      }
    />
  );
}
