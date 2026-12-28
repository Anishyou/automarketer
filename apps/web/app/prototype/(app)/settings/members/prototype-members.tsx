"use client";

import * as React from "react";
import { MembersSettings } from "@/components/settings/members-settings";
import type { Member } from "@/components/settings/types";

// The shared screen on fixtures: invites, roles and removals change this list only.
export function PrototypeMembers({
  members: initial,
  workspaceName,
  meId,
}: {
  members: Member[];
  workspaceName: string;
  meId: string;
}) {
  const [members, setMembers] = React.useState(initial);
  return (
    <MembersSettings
      members={members}
      workspaceName={workspaceName}
      meId={meId}
      onInvite={async (email, role) => {
        setMembers((list) => [
          ...list,
          { id: `inv-${list.length}`, name: email, email, role, invited: true },
        ]);
        return null;
      }}
      onRole={async (m, role) => {
        setMembers((list) => list.map((x) => (x.id === m.id ? { ...x, role } : x)));
        return true;
      }}
      onRemove={async (m) => {
        setMembers((list) => list.filter((x) => x.id !== m.id));
        return true;
      }}
    />
  );
}
