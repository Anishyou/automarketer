"use client";

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { focusHeading, TryAgainBanner } from "@/components/post/post-detail";
import { digestToast, EmailSettings } from "@/components/settings/email-settings";
import { SettingsHeader } from "@/components/settings/section";
import type { Digest, Member } from "@/components/settings/types";
import { useShellBrand } from "@/components/shell/app-shell";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { api, ApiError, retryUnlessFinal } from "@/lib/api/client";
import { useMembership } from "@/lib/api/me";
import { membersQuery } from "@/lib/api/members";
import { ApiWebhooks } from "./api-webhooks";
import { ApiWhatsApp } from "./api-whatsapp";

const RETRY = "Check your connection and try again.";

// Notifications on the API (FR-G6, FR-L4): the digest of the shell's brand and who in its
// workspace gets it. Viewers can't approve, so they never get one and aren't listed.
export function ApiNotifications() {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const { brand, loading } = useShellBrand();
  const member = useMembership();
  const people = membersQuery(member?.workspace_id);
  const members = useQuery(people);
  const brandKey = ["brand", brand?.id];
  const settings = useQuery({
    queryKey: brandKey,
    enabled: Boolean(brand),
    retry: retryUnlessFinal,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}", {
        params: { path: { brand_id: brand!.id } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  // Shown while each change is on its way, by brand or membership id; it goes back when the
  // change is refused.
  const [saving, setSaving] = React.useState<Record<string, Digest | boolean>>({});

  const change = async (
    id: string,
    value: Digest | boolean,
    done: string,
    send: () => Promise<{ response: Response }>,
    key: readonly unknown[],
  ) => {
    if (id in saving) return; // one change of a setting at a time, so the last one wins
    setSaving((s) => ({ ...s, [id]: value }));
    let failure: string | null = RETRY;
    try {
      const { response } = await send();
      if (response.ok) {
        failure = null;
        await queryClient.invalidateQueries({ queryKey: key });
      } else if (response.status === 403) failure = "Ask an owner or admin to change it.";
    } catch {}
    setSaving((s) => Object.fromEntries(Object.entries(s).filter(([k]) => k !== id)));
    toast(
      failure === null
        ? { title: done }
        : { variant: "error", title: "Couldn't save the change", description: failure },
    );
  };
  const setDigest = (digest: Digest) =>
    void change(
      brand!.id,
      digest,
      digestToast[digest],
      () =>
        api.PATCH("/v1/brands/{brand_id}", {
          params: { path: { brand_id: brand!.id } },
          body: { digest },
        }),
      brandKey,
    );
  const setApprover = (m: Member, on: boolean) => {
    const membership_id = members.data!.memberships.get(m.id)!;
    void change(
      membership_id,
      on,
      on ? `${m.name} gets the digest` : `${m.name} no longer gets the digest`,
      () =>
        api.PATCH("/v1/memberships/{membership_id}", {
          params: { path: { membership_id } },
          body: { approval_emails: on },
        }),
      people.queryKey,
    );
  };

  const failed = [members, settings].filter((q) => q.isError && !q.data);
  let body: React.ReactNode;
  if (failed.length > 0)
    body = (
      <TryAgainBanner
        title="Couldn't load the notifications"
        description={RETRY}
        onRetry={async () =>
          (await Promise.all(failed.map((q) => q.refetch()))).every((r) => !r.isError)
        }
        onRecovered={() => focusHeading()}
      />
    );
  else if (loading || !member || !members.data || (brand && !settings.data))
    body = (
      <div aria-busy="true" className="flex flex-col gap-4 rounded-2xl border p-5">
        <span className="sr-only">Loading</span>
        <Skeleton className="h-10 w-full max-w-sm" />
        <Skeleton className="h-10 w-full" />
      </div>
    );
  else {
    const manages = member.role === "owner" || member.role === "admin";
    const approvers = members.data.members.filter((m) => !m.invited && m.role !== "viewer");
    body = (
      <>
        <EmailSettings
          digest={
            settings.data && ((saving[brand!.id] as Digest | undefined) ?? settings.data.digest)
          }
          digestLabel={brand ? `Review digest for ${brand.name}` : undefined}
          onDigest={member.role === "viewer" ? undefined : setDigest}
          members={approvers}
          approvers={approvers
            .filter((m) => saving[members.data!.memberships.get(m.id)!] ?? m.approvalEmails)
            .map((m) => m.id)}
          onApprover={manages ? setApprover : undefined}
        />
        {member.role !== "viewer" && (
          <ApiWhatsApp key={member.workspace_id} workspaceId={member.workspace_id} />
        )}
        {manages && <ApiWebhooks key={member.workspace_id} workspaceId={member.workspace_id} />}
      </>
    );
  }
  return (
    <div className="flex max-w-3xl flex-col gap-6">
      <SettingsHeader
        title="Notifications"
        lead="How we tell you and your tools that posts need you."
      />
      {body}
    </div>
  );
}
