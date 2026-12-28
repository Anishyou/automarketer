"use client";

import { Gauge, KeyRound, Share2, Users } from "lucide-react";
import { SectionList } from "@/components/settings/section";
import { useShellBrand } from "@/components/shell/app-shell";
import { Skeleton } from "@/components/ui/skeleton";

// The settings index (FR-M1): the phone's section list at every width. Social accounts,
// for the shell's current brand, Members, API keys and Usage are the real sections so far.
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
          ]}
        />
      )}
    </div>
  );
}
