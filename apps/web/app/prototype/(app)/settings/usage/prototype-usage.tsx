"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import type { Usage } from "@/components/settings/types";
import { UsageSettings } from "@/components/settings/usage-settings";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";

type Show = "normal" | "near" | "reached";

export function PrototypeUsage({
  usage: byShow,
  timezone,
  email,
}: {
  usage: Record<Show, Usage>;
  timezone: string;
  email: string;
}) {
  const { show: toast } = useToast();
  const [show, setShow] = React.useState<Show>("normal");
  const usage = byShow[show];
  const resets = formatInTimeZone(usage.resetsAt, timezone, "d MMM");
  return (
    <>
      <UsageSettings
        lead={`Your ${usage.plan} plan. Usage starts again on ${resets}.`}
        groups={[
          {
            label: "Usage this month",
            period: "this month's",
            resets,
            raise: "Ask for a higher limit to keep going.",
            meters: usage.meters,
          },
        ]}
        action={
          <Button
            variant="secondary"
            size="sm"
            className="w-max"
            onClick={() =>
              toast({
                title: "Request sent",
                description: `We'll reply to ${email} within one working day.`,
              })
            }
          >
            Ask for a higher limit
          </Button>
        }
      />
      <PrototypeStates hint="See usage early in the month, close to the plan's limits, or with a limit reached.">
        <PrototypeShow
          value={show}
          options={[
            { value: "normal", label: "Plenty left" },
            { value: "near", label: "Quota near limit" },
            { value: "reached", label: "Limit reached" },
          ]}
          onChange={setShow}
        />
      </PrototypeStates>
    </>
  );
}
