"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { focusHeading, TryAgainBanner } from "@/components/post/post-detail";
import {
  CLIENT_LINKS_LEAD,
  ClientLinksSettings,
  type ClientLink,
} from "@/components/settings/client-links-settings";
import { SettingsHeader } from "@/components/settings/section";
import { useShellBrand } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { api, ApiError } from "@/lib/api/client";
import { clientLinksQuery, toClientLink } from "@/lib/api/client-links";

const TIMEZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;
const RETRY = "Check your connection and try again.";

// Client review links (FR-G5) of the brand the switcher shows.
export function ApiClientLinks() {
  const { brand, loading } = useShellBrand();
  return (
    <div className="flex max-w-3xl flex-col gap-6">
      {brand || loading ? (
        <Links key={brand?.id} brandId={brand?.id} brandName={brand?.name ?? "this brand"} />
      ) : (
        <>
          <SettingsHeader title="Client links" lead={CLIENT_LINKS_LEAD} />
          <div className="flex flex-col items-start gap-4">
            <p className="text-body">Open a brand to see its client links.</p>
            <Button variant="secondary" asChild>
              <Link href="/brands">Go to brands</Link>
            </Button>
          </div>
        </>
      )}
    </div>
  );
}

function Links({ brandId, brandName }: { brandId: string | undefined; brandName: string }) {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const query = clientLinksQuery(brandId);
  const list = useQuery(query);
  const [now] = React.useState(() => new Date().toISOString());

  // After a Try again that worked, focus the h1 of the list it led to.
  const [refocus, setRefocus] = React.useState(false);
  const loaded = Boolean(list.data);
  React.useEffect(() => {
    if (refocus && loaded) {
      setRefocus(false);
      focusHeading();
    }
  }, [refocus, loaded]);

  const change = async (next: (links: ClientLink[]) => ClientLink[]) => {
    await queryClient.cancelQueries({ queryKey: query.queryKey });
    queryClient.setQueryData(query.queryKey, (links) => links && next(links));
    void queryClient.invalidateQueries({ queryKey: query.queryKey });
  };
  const create = async (name: string, days: number) => {
    let description = RETRY;
    try {
      const { data, error, response } = await api.POST("/v1/brands/{brand_id}/client-links", {
        params: { path: { brand_id: brandId! } },
        body: { name, days },
      });
      if (data) {
        const made = toClientLink(data);
        await change((links) => [made, ...links]);
        return made;
      }
      const message = (error as { error?: { message?: string } } | undefined)?.error?.message;
      if (response.status === 409 && message) description = message;
      if (response.status === 422) description = "Use a name without special characters.";
    } catch {}
    toast({ variant: "error", title: "Couldn't create the link", description });
    return null;
  };
  const remove = async (link: ClientLink) => {
    try {
      const { response } = await api.DELETE("/v1/client-links/{client_link_id}", {
        params: { path: { client_link_id: link.id } },
      });
      // 404: a teammate removed it first.
      if (response.ok || response.status === 404) {
        await change((links) => links.filter((l) => l.id !== link.id));
        return true;
      }
    } catch {}
    toast({
      variant: "error",
      title: "Couldn't remove the link",
      description: `It still works. ${RETRY}`,
    });
    return false;
  };

  if (list.data)
    return (
      <ClientLinksSettings
        brandName={brandName}
        links={list.data}
        timezone={TIMEZONE}
        now={now}
        onCreate={create}
        onRemove={remove}
      />
    );
  const refused = list.error instanceof ApiError && list.error.status === 403;
  return (
    <>
      <SettingsHeader title="Client links" lead={CLIENT_LINKS_LEAD} />
      {refused ? (
        <p className="text-body">Only people who can approve posts can see client links.</p>
      ) : list.isError ? (
        <TryAgainBanner
          title="Couldn't load the client links"
          description={RETRY}
          onRetry={async () => !(await list.refetch()).isError}
          onRecovered={() => setRefocus(true)}
        />
      ) : (
        <div aria-busy="true" className="flex flex-col gap-2 rounded-2xl border p-4">
          <span className="sr-only">Loading</span>
          <Skeleton className="h-5 w-40" />
          <Skeleton className="h-4 w-60" />
        </div>
      )}
    </>
  );
}
