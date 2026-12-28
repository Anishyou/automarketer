"use client";

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { focusHeading, TryAgainBanner } from "@/components/post/post-detail";
import { API_KEYS_LEAD, ApiKeysSettings } from "@/components/settings/api-keys-settings";
import { SettingsHeader } from "@/components/settings/section";
import type { ApiKey, Role } from "@/components/settings/types";
import { useShellBrand } from "@/components/shell/app-shell";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { apiKeysQuery } from "@/lib/api/api-keys";
import { api, ApiError } from "@/lib/api/client";

const TIMEZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;
const RETRY = "Check your connection and try again.";

// API keys on the API (FR-A4), for the workspace of the brand the switcher shows, else the first.
export function ApiApiKeys() {
  const { brand, loading } = useShellBrand();
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/me");
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  const memberships = me.data?.memberships ?? [];
  const workspace =
    memberships.find((m) => m.workspace_id === brand?.workspaceId) ??
    (loading ? undefined : memberships[0]);
  return (
    <div className="flex max-w-3xl flex-col gap-6">
      <Keys
        key={workspace?.workspace_id}
        workspaceId={workspace?.workspace_id}
        workspaceName={memberships.length > 1 ? workspace?.workspace_name : undefined}
      />
    </div>
  );
}

function Keys({
  workspaceId,
  workspaceName,
}: {
  workspaceId: string | undefined;
  workspaceName: string | undefined;
}) {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const query = apiKeysQuery(workspaceId);
  const list = useQuery(query);
  const reload = () => queryClient.invalidateQueries({ queryKey: query.queryKey });

  // After a Try again that worked, focus the h1 of the list it led to.
  const [refocus, setRefocus] = React.useState(false);
  const loaded = Boolean(list.data);
  React.useEffect(() => {
    if (refocus && loaded) {
      setRefocus(false);
      focusHeading();
    }
  }, [refocus, loaded]);

  const create = async (name: string, role: Role) => {
    let description = RETRY;
    try {
      const { data, error, response } = await api.POST("/v1/workspaces/{workspace_id}/api-keys", {
        params: { path: { workspace_id: workspaceId! } },
        body: { name, role: role as Exclude<Role, "owner"> },
      });
      if (data) {
        void reload(); // not awaited: a slow list must not hold back the only sight of the key
        return { id: data.id, secret: data.key };
      }
      const message = (error as { error?: { message?: string } } | undefined)?.error?.message;
      if (response.status === 409 && message) description = message;
      if (response.status === 403) description = "Ask an owner or admin to create it.";
      if (response.status === 422) description = "Use a name without special characters.";
    } catch {}
    toast({ variant: "error", title: "Couldn't create the key", description });
    return null;
  };
  const revoke = async (key: ApiKey) => {
    let description = `${key.name} still works. ${RETRY}`;
    try {
      const { response } = await api.DELETE("/v1/api-keys/{api_key_id}", {
        params: { path: { api_key_id: key.id } },
      });
      if (response.ok) {
        await queryClient.cancelQueries({ queryKey: query.queryKey });
        queryClient.setQueryData(query.queryKey, (keys) => keys?.filter((k) => k.id !== key.id));
        void reload();
        return true;
      }
      if (response.status === 403)
        description = `${key.name} still works. Ask an owner or admin to revoke it.`;
    } catch {}
    toast({ variant: "error", title: "Couldn't revoke the key", description });
    return false;
  };

  if (list.error instanceof ApiError && list.error.status === 403)
    return (
      <>
        <SettingsHeader title="API keys" lead={API_KEYS_LEAD} />
        <p className="text-body">Only an owner or admin can see and manage API keys.</p>
      </>
    );
  // A failed refetch keeps the loaded keys; only a first load that failed shows the Banner.
  if (list.isError && !list.data)
    return (
      <>
        <SettingsHeader title="API keys" lead={API_KEYS_LEAD} />
        <TryAgainBanner
          title="Couldn't load the API keys"
          description={RETRY}
          onRetry={async () => !(await list.refetch()).isError}
          onRecovered={() => setRefocus(true)}
        />
      </>
    );
  if (!list.data)
    return (
      <>
        <SettingsHeader title="API keys" lead={API_KEYS_LEAD} />
        <div aria-busy="true" className="flex flex-col divide-y rounded-2xl border">
          <span className="sr-only">Loading</span>
          {[0, 1].map((i) => (
            <div key={i} className="flex flex-col gap-2 p-4">
              <Skeleton className="h-5 w-40" />
              <Skeleton className="h-4 w-60" />
            </div>
          ))}
        </div>
      </>
    );
  return (
    <ApiKeysSettings
      keys={list.data}
      timezone={TIMEZONE}
      workspaceName={workspaceName}
      onCreate={create}
      onRevoke={revoke}
    />
  );
}
