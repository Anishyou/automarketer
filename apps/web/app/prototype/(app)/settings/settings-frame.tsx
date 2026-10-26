"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Bell,
  Building2,
  ChevronLeft,
  ChevronRight,
  Gauge,
  KeyRound,
  Share2,
  Trash2,
  Users,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";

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
        <nav aria-label="Settings" className="lg:sticky lg:top-22">
          <ul className="flex flex-col divide-y overflow-hidden rounded-2xl border lg:gap-1 lg:divide-y-0 lg:rounded-none lg:border-0">
            {sections.map((s) => (
              <li key={s.key}>
                <Link
                  href={`${BASE}/${s.key}`}
                  aria-current={s.key === current ? "page" : undefined}
                  className="flex min-h-16 items-center gap-3 px-4 py-3 transition-colors hover:bg-accent lg:min-h-11 lg:rounded-xl lg:px-3 lg:py-2 lg:aria-[current=page]:bg-primary-subtle lg:aria-[current=page]:font-semibold"
                >
                  <s.Icon className="size-5 shrink-0 text-muted-foreground" aria-hidden />
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="text-body font-medium">{s.label}</span>
                    <span className="text-caption text-muted-foreground lg:hidden">
                      {s.description}
                    </span>
                  </span>
                  {notes[s.key] && (
                    <>
                      <Badge variant="warning" className="lg:hidden">
                        {notes[s.key]}
                      </Badge>
                      <span className="hidden size-2 shrink-0 rounded-full bg-warning lg:block">
                        <span className="sr-only">{notes[s.key]}</span>
                      </span>
                    </>
                  )}
                  <ChevronRight
                    className="size-4 shrink-0 text-muted-foreground lg:hidden"
                    aria-hidden
                  />
                </Link>
              </li>
            ))}
          </ul>
        </nav>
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

// The section's h1, what it is for, and its one primary action.
export function SettingsHeader({
  title,
  lead,
  action,
}: {
  title: string;
  lead: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
      <div>
        <h1 tabIndex={-1} className="text-display focus:outline-none">
          {title}
        </h1>
        <p className="mt-1 text-body text-muted-foreground">{lead}</p>
      </div>
      {action}
    </div>
  );
}

// A bordered panel of rows, the feed wall's "this is a thing".
export function Rows({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <ul aria-label={label} className="flex flex-col divide-y rounded-2xl border">
      {children}
    </ul>
  );
}
