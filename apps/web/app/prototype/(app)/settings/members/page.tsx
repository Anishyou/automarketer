import type { Metadata } from "next";
import { members, workspaceSettings } from "@/mocks/settings";
import { user } from "@/mocks/users";
import { MembersSettings } from "./members-settings";

export const metadata: Metadata = { title: "Members · AutoMarketer" };

export default function MembersPage() {
  return (
    <MembersSettings members={members} workspaceName={workspaceSettings.name} meId={user.id} />
  );
}
