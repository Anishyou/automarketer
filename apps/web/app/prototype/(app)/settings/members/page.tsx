import type { Metadata } from "next";
import { members, workspaceSettings } from "@/mocks/settings";
import { user } from "@/mocks/users";
import { PrototypeMembers } from "./prototype-members";

export const metadata: Metadata = { title: "Members · AutoMarketer" };

export default function MembersPage() {
  return (
    <PrototypeMembers members={members} workspaceName={workspaceSettings.name} meId={user.id} />
  );
}
