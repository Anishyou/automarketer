import type { Metadata } from "next";
import { workspaceSettings } from "@/mocks/settings";
import { PrototypeWorkspace } from "./prototype-workspace";

export const metadata: Metadata = { title: "Workspace settings · AutoMarketer" };

export default function WorkspacePage() {
  return <PrototypeWorkspace workspace={workspaceSettings} />;
}
