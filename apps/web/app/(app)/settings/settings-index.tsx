"use client";

import {
  Bell,
  Building2,
  Gauge,
  KeyRound,
  MessageSquareText,
  Share2,
  Trash2,
  Users,
} from "lucide-react";
import { SectionList } from "@/components/settings/section";
import { useShellBrand } from "@/components/shell/app-shell";
import { Skeleton } from "@/components/ui/skeleton";

// The settings index (FR-M1): the phone's section list at every width. Social accounts
// is for the shell's current brand, the others for its workspace.
export function SettingsIndex() {
  const { brand, loading } = useShellBrand();
  return (
    <div className="flex max-w-3xl flex-col gap-6">
      <h1 className="text-display">Settings</h1>
      {loading ? (
        <div
          aria-busy="true"
          className="flex min-h-16 items-center gap-3 rounded-2xl border px-4 py-3"
        >
          <span className="sr-only">Loading</span>
          <Skeleton className="size-5" />
          <Skeleton className="h-5 w-40" />
        </div>
      ) : (
        <SectionList
          layout="list"
          sections={[
            {
              href: "/settings/workspace",
              label: "Workspace",
              description: "Name, time zone and banned words",
              Icon: Building2,
            },
            {
              href: `/settings/social-accounts${brand ? `?brand=${encodeURIComponent(brand.id)}` : ""}`,
              label: "Social accounts",
              description: "The accounts we post to",
              Icon: Share2,
            },
            {
              href: "/settings/members",
              label: "Members",
              description: "Who can see this workspace, and what they can do",
              Icon: Users,
            },
            {
              href: "/settings/client-links",
              label: "Client links",
              description: "Let a client approve and comment without an account",
              Icon: MessageSquareText,
            },
            {
              href: "/settings/api-keys",
              label: "API keys",
              description: "Keys for your own tools",
              Icon: KeyRound,
            },
            {
              href: "/settings/usage",
              label: "Usage",
              description: "What you've used, and the monthly budget",
              Icon: Gauge,
            },
            {
              href: "/settings/notifications",
              label: "Notifications",
              description: "The review digest and who gets it",
              Icon: Bell,
            },
            {
              href: "/settings/data",
              label: "Export and delete",
              description: "Take your data, or delete the workspace",
              Icon: Trash2,
            },
          ]}
        />
      )}
    </div>
  );
}
