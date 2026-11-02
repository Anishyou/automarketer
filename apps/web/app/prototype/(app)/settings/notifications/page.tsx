import type { Metadata } from "next";
import { NOW } from "@/mocks/now";
import { members, notificationPrefs, webhooks, workspaceSettings } from "@/mocks/settings";
import { NotificationsSettings } from "./notifications-settings";

export const metadata: Metadata = { title: "Notifications · AutoMarketer" };

export default function NotificationsPage() {
  return (
    <NotificationsSettings
      prefs={notificationPrefs}
      members={members.filter((m) => !m.invited)}
      webhooks={webhooks}
      now={NOW}
      timezone={workspaceSettings.timezone}
    />
  );
}
