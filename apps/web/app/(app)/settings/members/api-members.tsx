"use client";

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { focusHeading, TryAgainBanner } from "@/components/post/post-detail";
import { MembersSettings } from "@/components/settings/members-settings";
import { SettingsHeader } from "@/components/settings/section";
import type { Member, Role } from "@/components/settings/types";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api/client";
import { meQuery, useMembership, type Membership } from "@/lib/api/me";
import { membersQuery } from "@/lib/api/members";

const RETRY = "Check your connection and try again.";
type Failure = { error?: { message?: string } } | undefined;
type Assignable = Exclude<Role, "owner">;

// Members on the API (FR-A3, FR-A5), for the workspace of the brand the switcher shows.
export function ApiMembers() {
  const me = useQuery(meQuery);
  const membership = useMembership();
  return (
    <div className="flex max-w-3xl flex-col gap-6">
      <Members
        key={membership?.workspace_id}
        membership={membership}
        meId={me.data?.id ?? ""}
        none={me.data?.memberships.length === 0}
      />
    </div>
  );
}

function Members({
  membership,
  meId,
  none,
}: {
  membership: Membership | undefined;
  meId: string;
  none: boolean;
}) {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const query = membersQuery(membership?.workspace_id);
  const list = useQuery(query);

  // After a Try again that worked, focus the h1 of the list it led to.
  const [refocus, setRefocus] = React.useState(false);
  const loaded = Boolean(list.data);
  React.useEffect(() => {
    if (refocus && loaded) {
      setRefocus(false);
      focusHeading();
    }
  }, [refocus, loaded]);

  // Your own change also changes what the rest of the app may show.
  const reload = (m?: Member) =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: query.queryKey }),
      m?.id === meId && queryClient.invalidateQueries({ queryKey: meQuery.queryKey }),
    ]);

  const invite = async (email: string, role: Role): Promise<string | null> => {
    try {
      const { data, error, response } = await api.POST("/v1/workspaces/{workspace_id}/invites", {
        params: { path: { workspace_id: membership!.workspace_id } },
        body: { email, role: role as Assignable },
      });
      if (data) {
        void reload();
        return null;
      }
      if (response.status === 403) return "Ask an owner or admin to invite them.";
      if (response.status === 422) return "Enter an email address, like ken@example.com.";
      const message = (error as Failure)?.error?.message;
      if (message && response.status !== 500) return message;
    } catch {}
    return `We couldn't send the invite. ${RETRY}`;
  };

  // Sends one change of a member or an invite; a failure is a toast.
  const change = async (m: Member, title: string, send: () => Promise<{ response: Response }>) => {
    let description = RETRY;
    try {
      const { response } = await send();
      if (response.ok) {
        await reload(m);
        return true;
      }
      if (response.status === 403) description = "Ask an owner or admin to do it.";
      if (response.status === 404 || response.status === 409) {
        description = "The list has changed. Here is the latest.";
        void reload(m);
      }
    } catch {}
    toast({ variant: "error", title, description });
    return false;
  };
  const membershipId = (m: Member) => list.data!.memberships.get(m.id)!;
  const setRole = (m: Member, role: Role) => {
    const body = { role: role as Assignable };
    return change(m, `Couldn't change the role of ${m.name}`, () =>
      m.invited
        ? api.PATCH("/v1/invites/{invite_id}", { params: { path: { invite_id: m.id } }, body })
        : api.PATCH("/v1/memberships/{membership_id}", {
            params: { path: { membership_id: membershipId(m) } },
            body,
          }),
    );
  };
  const remove = (m: Member) =>
    m.invited
      ? change(m, "Couldn't cancel the invite", () =>
          api.DELETE("/v1/invites/{invite_id}", { params: { path: { invite_id: m.id } } }),
        )
      : change(m, `Couldn't remove ${m.name}`, () =>
          api.DELETE("/v1/memberships/{membership_id}", {
            params: { path: { membership_id: membershipId(m) } },
          }),
        );

  if (none)
    return (
      <>
        <SettingsHeader title="Members" lead="Who can see a workspace, and what they can do." />
        <p className="text-body">
          You&apos;re not in a workspace. Ask a workspace owner to invite you.
        </p>
      </>
    );
  // A failed refetch keeps the loaded list; only a first load that failed shows the Banner.
  if (list.isError && !list.data)
    return (
      <>
        <SettingsHeader title="Members" lead="Who can see this workspace, and what they can do." />
        <TryAgainBanner
          title="Couldn't load the members"
          description={RETRY}
          onRetry={async () => !(await list.refetch()).isError}
          onRecovered={() => setRefocus(true)}
        />
      </>
    );
  if (!membership || !list.data)
    return (
      <>
        <SettingsHeader title="Members" lead="Who can see this workspace, and what they can do." />
        <div aria-busy="true" className="flex flex-col divide-y rounded-2xl border">
          <span className="sr-only">Loading</span>
          {[0, 1].map((i) => (
            <div key={i} className="flex items-center gap-3 p-4">
              <Skeleton className="size-8 rounded-full" />
              <Skeleton className="h-5 w-40" />
            </div>
          ))}
        </div>
      </>
    );
  return (
    <MembersSettings
      members={list.data.members}
      workspaceName={membership.workspace_name}
      meId={meId}
      canManage={membership.role === "owner" || membership.role === "admin"}
      onInvite={invite}
      onRole={setRole}
      onRemove={remove}
    />
  );
}
