import type { Metadata } from "next";
import { usage, usageAtLimit, usageNearLimit, workspaceSettings } from "@/mocks/settings";
import { user } from "@/mocks/users";
import { PrototypeUsage } from "./prototype-usage";

export const metadata: Metadata = { title: "Usage · AutoMarketer" };

export default function UsagePage() {
  return (
    <PrototypeUsage
      usage={{ normal: usage, near: usageNearLimit, reached: usageAtLimit }}
      timezone={workspaceSettings.timezone}
      email={user.email}
    />
  );
}
