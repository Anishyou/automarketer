import type { Metadata } from "next";
import { ApiWorkspace } from "./api-workspace";

export const metadata: Metadata = { title: "Workspace settings · AutoMarketer" };

export default function WorkspacePage() {
  return <ApiWorkspace />;
}
