"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Bell,
  Building2,
  ChevronLeft,
  Gauge,
  KeyRound,
  MessageSquareText,
  Share2,
  Trash2,
  Users,
} from "lucide-react";
import { SectionList } from "@/components/settings/section";

export { Rows, SettingsHeader } from "@/components/settings/section";

export const BASE = "/prototype/settings";

const sections = [
  {
    key: "workspace",
    label: "Workspace",
    description: "Name, logo and time zone",
    Icon: Building2,
  },
  { key: "members", label: "Members", description: "Who can see and change things", Icon: Users },
  {
    key: "social-accounts",
    label: "Social accounts",
    description: "The accounts we post to",
    Icon: Share2,
  },
  {
    key: "client-links",
    label: "Client links",
    description: "Let a client approve and comment",
    Icon: MessageSquareText,
  },
  { key: "api-keys", label: "API keys", description: "Keys for your own tools", Icon: KeyRound },
  { key: "usage", label: "Usage", description: "What you've used this month", Icon: Gauge },
  { key: "notifications", label: "Notifications", description: "Emails and webhooks", Icon: Bell },
  {
    key: "danger",
    label: "Export and delete",
    description: "Take your data, or delete the workspace",
    Icon: Trash2,
  },
];

// Desktop: the section list on the left and the section on the right; /settings shows Workspace.
// Phone: /settings is the section list; each section has a back link to it.
export function SettingsFrame({
  notes,
  children,
}: {
  notes: Record<string, string | undefined>; // a status that needs the user, per section key
  children: React.ReactNode;
}) {
  const path = usePathname();
  const index = path === BASE;
  const current = index ? "workspace" : path.slice(BASE.length + 1).split("/")[0];

  return (
    <div className="grid gap-6 lg:grid-cols-[14rem_minmax(0,1fr)] lg:gap-12">
      <div className={index ? "flex flex-col gap-6 lg:block" : "hidden lg:block"}>
        <h1 className="text-display lg:hidden">Settings</h1>
        <SectionList
          layout="responsive"
          current={`${BASE}/${current}`}
          sections={sections.map((s) => ({
            href: `${BASE}/${s.key}`,
            label: s.label,
            description: s.description,
            Icon: s.Icon,
            note: notes[s.key],
          }))}
        />
      </div>
      <div className={index ? "hidden min-w-0 lg:block" : "min-w-0"}>
        {!index && (
          <Link
            href={BASE}
            className="-ml-2 mb-2 inline-flex h-11 items-center gap-1 rounded-full px-2 text-body font-medium text-link lg:hidden"
          >
            <ChevronLeft className="size-4" aria-hidden />
            Settings
          </Link>
        )}
        <div className="flex max-w-3xl flex-col gap-6">{children}</div>
      </div>
    </div>
  );
}
