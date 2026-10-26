import type { Metadata } from "next";
import { usage, usageAtLimit, usageNearLimit, workspaceSettings } from "@/mocks/settings";
import { user } from "@/mocks/users";
import { UsageSettings } from "./usage-settings";

export const metadata: Metadata = { title: "Usage · AutoMarketer" };

export default function UsagePage() {
  return (
    <UsageSettings
      usage={{ normal: usage, near: usageNearLimit, reached: usageAtLimit }}
      timezone={workspaceSettings.timezone}
      email={user.email}
    />
  );
}
