import type { Metadata } from "next";
import { ApiNotifications } from "./api-notifications";

export const metadata: Metadata = { title: "Notifications · AutoMarketer" };

export default function NotificationsPage() {
  return <ApiNotifications />;
}
