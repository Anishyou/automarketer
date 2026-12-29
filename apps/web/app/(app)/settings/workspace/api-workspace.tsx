"use client";

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { focusHeading, TryAgainBanner } from "@/components/post/post-detail";
import { SettingsHeader } from "@/components/settings/section";
import { WorkspaceSettings, type WorkspaceValues } from "@/components/settings/workspace-settings";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api/client";
import { meQuery, useMembership } from "@/lib/api/me";
import {
  modelOptions,
  modelValue,
  providersQuery,
  toRoute,
  workspaceQuery,
} from "@/lib/api/workspace";

const RETRY = "Check your connection and try again.";
const BROWSER = "browser"; // no zone set: the browser that adds a brand gives it its own

// Workspace settings on the API (FR-L4), for the workspace of the shell's brand.
export function ApiWorkspace() {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const member = useMembership();
  const query = workspaceQuery(member?.workspace_id);
  const workspace = useQuery(query);
  const data = workspace.data;
  const providers = useQuery(providersQuery(member?.workspace_id));
  const zones = React.useMemo(() => {
    const names = new Set(["UTC", ...(Intl.supportedValuesOf?.("timeZone") ?? [])]);
    if (data?.timezone) names.add(data.timezone);
    return [
      { value: BROWSER, label: "The time zone of whoever adds the brand" },
      ...[...names].sort().map((z) => ({ value: z, label: z.replaceAll("_", " ") })),
    ];
  }, [data?.timezone]);

  const models = React.useMemo(
    () => ({
      text: modelOptions(providers.data?.text, data?.text_route),
      image: modelOptions(providers.data?.image, data?.image_route),
    }),
    [providers.data, data?.text_route, data?.image_route],
  );

  const save = async (v: WorkspaceValues) => {
    let description = RETRY;
    try {
      const {
        data: saved,
        error,
        response,
      } = await api.PATCH("/v1/workspaces/{workspace_id}", {
        params: { path: { workspace_id: member!.workspace_id } },
        body: {
          name: v.name,
          timezone: v.timezone === BROWSER ? null : v.timezone,
          ai_images: v.aiImages,
          banned_words: v.bannedWords,
          // Only a changed one: a model that is no longer offered would be refused.
          ...(v.textModel !== modelValue(data!.text_route) && {
            text_route: toRoute(v.textModel!),
          }),
          ...(v.imageModel !== modelValue(data!.image_route) && {
            image_route: toRoute(v.imageModel!),
          }),
        },
      });
      if (saved) {
        queryClient.setQueryData(query.queryKey, saved);
        void queryClient.invalidateQueries({ queryKey: meQuery.queryKey }); // its name is there
        toast({ title: "Changes saved", variant: "success" });
        return true;
      }
      if (response.status === 403) description = "Ask an owner or admin to change them.";
      // A browser can know a newer time zone than the server does.
      if (response.status === 422) {
        const why = JSON.stringify(error);
        description = why.includes('"unsupported_provider"')
          ? "This AI is no longer available. Reload the page and choose another."
          : why.includes('"timezone"')
            ? "We don't know this time zone yet. Choose another place with the same time."
            : "Check the name and the words, then try again.";
      }
    } catch {}
    toast({ variant: "error", title: "Couldn't save the changes", description });
    return false;
  };

  let body: React.ReactNode;
  if (data && member)
    body = (
      <WorkspaceSettings
        key={member.workspace_id}
        workspace={{
          name: data.name,
          timezone: data.timezone ?? BROWSER,
          aiImages: data.ai_images,
          bannedWords: data.banned_words,
          textModel: modelValue(data.text_route),
          imageModel: modelValue(data.image_route),
        }}
        timezones={zones}
        textModels={models.text}
        imageModels={models.image}
        canEdit={member.role === "owner" || member.role === "admin"}
        onSave={save}
      />
    );
  else
    body = (
      <>
        <SettingsHeader title="Workspace" lead="What every brand in this workspace shares." />
        {workspace.isError ? (
          <TryAgainBanner
            title="Couldn't load the workspace"
            description={RETRY}
            onRetry={async () => !(await workspace.refetch()).isError}
            onRecovered={() => focusHeading()}
          />
        ) : (
          <div aria-busy="true" className="flex flex-col gap-4 rounded-2xl border p-5">
            <span className="sr-only">Loading</span>
            <Skeleton className="h-10 w-full max-w-sm" />
            <Skeleton className="h-10 w-full max-w-sm" />
          </div>
        )}
      </>
    );
  return <div className="flex max-w-3xl flex-col gap-6">{body}</div>;
}
