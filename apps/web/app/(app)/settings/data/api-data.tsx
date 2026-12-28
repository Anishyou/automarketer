"use client";

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { focusHeading, TryAgainBanner } from "@/components/post/post-detail";
import { DataSettings, deletionDay } from "@/components/settings/data-settings";
import { SettingsHeader } from "@/components/settings/section";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { useBrands } from "@/lib/api/brands";
import { api } from "@/lib/api/client";
import { meQuery, useMembership } from "@/lib/api/me";
import { exportQuery, toExport } from "@/lib/api/workspace-data";

const RETRY = "Check your connection and try again.";
const TIMEZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

// Export and delete on the API (FR-L5), for the workspace of the shell's brand. The banner that
// cancels a deletion is the shell's.
export function ApiData() {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const me = useQuery(meQuery).data;
  const member = useMembership();
  const owner = member?.role === "owner";
  const query = exportQuery(owner ? member.workspace_id : undefined);
  const exported = useQuery(query);
  const brands = useBrands(me?.memberships.map((m) => m.workspace_id));

  const startExport = async () => {
    try {
      const { data } = await api.POST("/v1/workspaces/{workspace_id}/export", {
        params: { path: { workspace_id: member!.workspace_id } },
      });
      if (data) {
        queryClient.setQueryData(query.queryKey, toExport(data));
        toast({
          title: "Export started",
          description: `We'll email ${me!.email} a link when it's ready.`,
        });
        return;
      }
    } catch {}
    toast({ variant: "error", title: "Couldn't start the export", description: RETRY });
  };

  const remove = async (name: string) => {
    let description = RETRY;
    try {
      const { data, response } = await api.POST("/v1/workspaces/{workspace_id}/deletion", {
        params: { path: { workspace_id: member!.workspace_id } },
        body: { name },
      });
      if (data) {
        await queryClient.invalidateQueries({ queryKey: meQuery.queryKey });
        toast({
          title: "Workspace deletion scheduled",
          description: `You can cancel until ${deletionDay(data.delete_after, TIMEZONE)}.`,
        });
        return true;
      }
      if (response.status === 422) description = "Its name has changed. Reload the page first.";
    } catch {}
    toast({ variant: "error", title: "Couldn't delete the workspace", description });
    return false;
  };

  let body: React.ReactNode;
  if (owner && exported.data !== undefined)
    body = (
      <DataSettings
        key={member.workspace_id}
        workspaceName={member.workspace_name}
        brandCount={
          brands.data?.filter((b) => b.workspaceId === member.workspace_id).length ?? null
        }
        exported={exported.data}
        timezone={TIMEZONE}
        deleting={member.delete_after !== null}
        onExport={startExport}
        onDelete={remove}
      />
    );
  else
    body = (
      <>
        <SettingsHeader
          title="Export and delete"
          lead="Take a copy of everything in the workspace, or delete it."
        />
        {member && !owner ? (
          <p className="text-body">
            {`Only the owner of ${member.workspace_name} can export or delete it.`}
          </p>
        ) : exported.isError ? (
          <TryAgainBanner
            title="Couldn't load your exports"
            description={RETRY}
            onRetry={async () => !(await exported.refetch()).isError}
            onRecovered={() => focusHeading()}
          />
        ) : (
          <div aria-busy="true" className="flex flex-col gap-4 rounded-2xl border p-5">
            <span className="sr-only">Loading</span>
            <Skeleton className="h-6 w-40" />
            <Skeleton className="h-10 w-full max-w-sm" />
          </div>
        )}
      </>
    );
  return <div className="flex max-w-3xl flex-col gap-6">{body}</div>;
}
