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
  // Shown while a change is on its way; it goes back when the change is refused.
  const [saving, setSaving] = React.useState<{ digest?: Digest; member?: string; on?: boolean }>(
    {},
  );

  const change = async (
    pending: typeof saving,
    done: string,
    send: () => Promise<{ response: Response }>,
    key: readonly unknown[],
  ) => {
    setSaving(pending);
    let description = RETRY;
    try {
      const { response } = await send();
      if (response.ok) {
        await queryClient.invalidateQueries({ queryKey: key });
        toast({ title: done });
        setSaving({});
        return;
      }
      if (response.status === 403) description = "Ask an owner or admin to change it.";
    } catch {}
    setSaving({});
    toast({ variant: "error", title: "Couldn't save the change", description });
  };
  const setDigest = (digest: Digest) =>
    void change(
      { digest },
      digestToast[digest],
      () =>
        api.PATCH("/v1/brands/{brand_id}", {
          params: { path: { brand_id: brand!.id } },
          body: { digest },
        }),
      brandKey,
    );
  const setApprover = (m: Member, on: boolean) =>
    void change(
      { member: m.id, on },
      on ? `${m.name} gets the digest` : `${m.name} no longer gets the digest`,
      () =>
        api.PATCH("/v1/memberships/{membership_id}", {
          params: { path: { membership_id: members.data!.memberships.get(m.id)! } },
          body: { approval_emails: on },
        }),
      people.queryKey,
    );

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
      <EmailSettings
        digest={settings.data && (saving.digest ?? settings.data.digest)}
        digestLabel={brand ? `Review digest for ${brand.name}` : undefined}
        onDigest={member.role === "viewer" ? undefined : setDigest}
        members={approvers}
        approvers={approvers
          .filter((m) => (saving.member === m.id ? saving.on : m.approvalEmails))
          .map((m) => m.id)}
        onApprover={manages ? setApprover : undefined}
      />
    );
  }
  return (
    <div className="flex max-w-3xl flex-col gap-6">
      <SettingsHeader title="Notifications" lead="How we tell you that posts need you." />
      {body}
    </div>
  );
}
