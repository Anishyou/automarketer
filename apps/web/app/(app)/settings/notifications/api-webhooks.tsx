"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { focusHeading, TryAgainBanner } from "@/components/post/post-detail";
import type { Webhook, WebhookEvent } from "@/components/settings/types";
import { testToast, WebhooksSettings } from "@/components/settings/webhooks-settings";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api/client";
import { webhooksQuery } from "@/lib/api/webhooks";

const TIMEZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;
const RETRY = "Check your connection and try again.";

// Webhooks on the API (FR-G6), for an owner or admin of the workspace.
export function ApiWebhooks({ workspaceId }: { workspaceId: string }) {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const query = webhooksQuery(workspaceId);
  const list = useQuery(query);
  const reload = () => queryClient.invalidateQueries({ queryKey: query.queryKey });

  const add = async (url: string, events: WebhookEvent[]) => {
    let description = RETRY;
    try {
      const { data, error, response } = await api.POST("/v1/workspaces/{workspace_id}/webhooks", {
        params: { path: { workspace_id: workspaceId } },
        body: { url, events },
      });
      if (data) {
        void reload(); // not awaited: a slow list must not hold back the only sight of the secret
        return data.secret;
      }
      const message = (error as { error?: { message?: string } } | undefined)?.error?.message;
      if (response.status === 409 && message) description = message;
      if (response.status === 403) description = "Ask an owner or admin to add it.";
      if (response.status === 422) description = "Check the address and try again.";
    } catch {}
    toast({ variant: "error", title: "Couldn't add the webhook", description });
    return null;
  };
  const test = async (h: Webhook) => {
    let description = RETRY;
    try {
      const { data, error, response } = await api.POST("/v1/webhooks/{webhook_id}/test", {
        params: { path: { webhook_id: h.id } },
      });
      if (data) {
        await reload();
        toast(testToast(h.url, data.status));
        return;
      }
      const message = (error as { error?: { message?: string } } | undefined)?.error?.message;
      if (response.status === 409 && message) description = message;
      if (response.status === 429) description = "That was a lot of tests. Try again in a minute.";
      if (response.status === 404) {
        void reload();
        description = "Someone removed this webhook.";
      }
    } catch {}
    toast({ variant: "error", title: "Couldn't send the test", description });
  };
  const remove = async (h: Webhook) => {
    try {
      const { response } = await api.DELETE("/v1/webhooks/{webhook_id}", {
        params: { path: { webhook_id: h.id } },
      });
      // 404: someone else removed it already.
      if (response.ok || response.status === 404) {
        await queryClient.cancelQueries({ queryKey: query.queryKey });
        queryClient.setQueryData(query.queryKey, (hooks) => hooks?.filter((x) => x.id !== h.id));
        void reload();
        return true;
      }
    } catch {}
    toast({
      variant: "error",
      title: "Couldn't remove the webhook",
      description: `We still send to it. ${RETRY}`,
    });
    return false;
  };

  if (list.data)
    return (
      <WebhooksSettings
        webhooks={list.data}
        timezone={TIMEZONE}
        onAdd={add}
        onTest={test}
        onRemove={remove}
      />
    );
  if (list.isError)
    return (
      <TryAgainBanner
        title="Couldn't load the webhooks"
        description={RETRY}
        onRetry={async () => !(await list.refetch()).isError}
        onRecovered={() => focusHeading()}
      />
    );
  return (
    <div aria-busy="true" className="flex flex-col gap-2 rounded-2xl border p-4">
      <span className="sr-only">Loading</span>
      <Skeleton className="h-5 w-60" />
      <Skeleton className="h-4 w-40" />
    </div>
  );
}
