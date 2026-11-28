import * as React from "react";
import Link from "next/link";
import { ChevronRight, type LucideIcon } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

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

export type SettingsSection = {
  href: string;
  label: string;
  description: string;
  Icon: LucideIcon;
  note?: string; // a status that needs the user
};

// The settings section list. `responsive` is a bordered list on a phone and a rail on desktop;
// `list` is the phone's bordered list at every width.
export function SectionList({
  sections,
  current,
  layout,
}: {
  sections: SettingsSection[];
  current?: string; // the href that gets aria-current="page"
  layout: "responsive" | "list";
}) {
  const rail = layout === "responsive";
  return (
    <nav aria-label="Settings" className={cn(rail && "lg:sticky lg:top-22")}>
      <ul
        className={cn(
          "flex flex-col divide-y overflow-hidden rounded-2xl border",
          rail && "lg:gap-1 lg:divide-y-0 lg:rounded-none lg:border-0",
        )}
      >
        {sections.map((s) => (
          <li key={s.href}>
            <Link
              href={s.href}
              aria-current={s.href === current ? "page" : undefined}
              className={cn(
                "flex min-h-16 items-center gap-3 px-4 py-3 transition-colors hover:bg-accent",
                rail &&
                  "lg:min-h-11 lg:rounded-xl lg:px-3 lg:py-2 lg:aria-[current=page]:bg-primary-subtle lg:aria-[current=page]:font-semibold",
              )}
            >
              <s.Icon className="size-5 shrink-0 text-muted-foreground" aria-hidden />
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="text-body font-medium">{s.label}</span>
                <span className={cn("text-caption text-muted-foreground", rail && "lg:hidden")}>
                  {s.description}
                </span>
              </span>
              {s.note &&
                (rail ? (
                  <>
                    <Badge variant="warning" className="lg:hidden">
                      {s.note}
                    </Badge>
                    <span className="hidden size-2 shrink-0 rounded-full bg-warning lg:block">
                      <span className="sr-only">{s.note}</span>
                    </span>
                  </>
                ) : (
                  <Badge variant="warning">{s.note}</Badge>
                ))}
              <ChevronRight
                className={cn("size-4 shrink-0 text-muted-foreground", rail && "lg:hidden")}
                aria-hidden
              />
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
