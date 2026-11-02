import type { Metadata } from "next";
import { brands } from "@/mocks/brands";
import { NOW } from "@/mocks/now";
import { workspaceSettings } from "@/mocks/settings";
import { user } from "@/mocks/users";
import { DangerSettings } from "./danger-settings";

export const metadata: Metadata = { title: "Export and delete · AutoMarketer" };

export default function DangerPage() {
  return (
    <DangerSettings
      workspaceName={workspaceSettings.name}
      brandCount={brands.filter((b) => b.workspaceId === workspaceSettings.id).length}
      email={user.email}
      now={NOW}
      timezone={workspaceSettings.timezone}
    />
  );
}
