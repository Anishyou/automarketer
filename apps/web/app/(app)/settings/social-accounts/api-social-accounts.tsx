"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { Platform } from "@/components/brand/types";
import { focusHeading, TryAgainBanner } from "@/components/post/post-detail";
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
import {
  connectSocialAccount,
  PARTNER_PROBLEM as PARTNER,
  socialAccountsQuery,
  useSocialAccountsSync,
  type SocialAccountsOut as Out,
} from "@/lib/api/social-accounts";
import { toView, useBrandHeader } from "@/lib/api/strategy";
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
  const profileState = queryClient.getQueryState(["profile", brandId]);
  const profileFailed = profileState?.status === "error" && profileState.data === undefined;
  const list = useQuery(socialAccountsQuery(brandId));
  const { problem, sync: syncAccounts } = useSocialAccountsSync(brandId);
  // Answers false when the sync left a problem worth trying again.
  const sync = React.useCallback(async () => (await syncAccounts()).ok, [syncAccounts]);
  const loaded = Boolean(list.data);
  const synced = React.useRef(false);
  React.useEffect(() => {
    if (!loaded || synced.current) return;
    synced.current = true;
    void sync();
  }, [loaded, sync]);

  // After a Try again that worked, focus the h1 of the page it led to (the rows' own header).
  const [refocus, setRefocus] = React.useState(false);
  const ready = Boolean(list.data && (brand.name || profileFailed));
  React.useEffect(() => {
    if (refocus && ready) {
      setRefocus(false);
      focusHeading();
    }
  }, [refocus, ready]);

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
    const answer = await connectSocialAccount(brandId);
    if ("url" in answer) return window.location.assign(answer.url);
    setPending(null);
    toast(answer.toast);
  };

  if (list.error instanceof ApiError && [404, 422].includes(list.error.status))
    return <OpenBrand />;
  // A failed refetch keeps the loaded rows; only a first load that failed shows the Banner.
  if (list.isError && !list.data)
    return (
      <>
        <SettingsHeader title="Social accounts" lead={lead} />
        <TryAgainBanner
          title="Couldn't load social accounts"
          description="Check your connection and try again."
          onRetry={async () => !(await list.refetch()).isError}
          onRecovered={() => setRefocus(true)}
        />
      </>
    );
  if (!ready || !list.data)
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
        problem &&
        (problem.retry ? (
          <TryAgainBanner
            variant="warning"
            title={PARTNER}
            description={problem.message}
            onRetry={sync}
            onRecovered={() => setRefocus(true)}
          />
        ) : (
          <Banner variant="warning" title={PARTNER} description={problem.message} />
        ))
      }
    />
  );
}
