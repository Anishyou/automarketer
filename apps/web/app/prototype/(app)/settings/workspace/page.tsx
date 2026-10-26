import type { Metadata } from "next";
import { workspaceSettings } from "@/mocks/settings";
import { WorkspaceSettings } from "./workspace-settings";

export const metadata: Metadata = { title: "Workspace settings · AutoMarketer" };

export default function WorkspacePage() {
  return <WorkspaceSettings workspace={workspaceSettings} />;
}
