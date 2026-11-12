import * as React from "react";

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
