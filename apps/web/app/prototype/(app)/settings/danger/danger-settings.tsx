"use client";

import * as React from "react";
import { addDays } from "date-fns";
import {
  DataSettings,
  DeletionBanner,
  deletionDay,
  GRACE_DAYS,
} from "@/components/settings/data-settings";
import { useToast } from "@/components/ui/toast";

// The shared screen on fixtures: the export stays in preparation, the deletion can be cancelled.
export function DangerSettings({
  workspaceName,
  brandCount,
  email,
  now,
  timezone,
}: {
  workspaceName: string;
  brandCount: number;
  email: string;
  now: string;
  timezone: string;
}) {
  const { show: toast } = useToast();
  const [exporting, setExporting] = React.useState(false);
  const [scheduled, setScheduled] = React.useState(false);
  const goneOn = addDays(new Date(now), GRACE_DAYS).toISOString();
  return (
    <>
      {scheduled && (
        <DeletionBanner
          workspaceName={workspaceName}
          deleteAfter={goneOn}
          timezone={timezone}
          onCancel={async () => {
            setScheduled(false);
            toast({ title: "Deletion cancelled", variant: "success" });
          }}
        />
      )}
      <DataSettings
        workspaceName={workspaceName}
        brandCount={brandCount}
        exported={exporting ? { status: "preparing", expiresAt: null, url: null } : null}
        timezone={timezone}
        deleting={scheduled}
        onExport={async () => {
          setExporting(true);
          toast({
            title: "Export started",
            description: `We'll email ${email} a link when it's ready.`,
          });
        }}
        onDelete={async () => {
          setScheduled(true);
          toast({
            title: "Workspace deletion scheduled",
            description: `You can cancel until ${deletionDay(goneOn, timezone)}.`,
          });
          return true;
        }}
      />
    </>
  );
}
