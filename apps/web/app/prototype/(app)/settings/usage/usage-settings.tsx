"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import type { Usage, UsageMeter } from "@/components/settings/types";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";
import { Rows, SettingsHeader } from "../settings-frame";

type Show = "normal" | "near" | "reached";

// Near the limit from here.
const NEAR = 80;
const pct = (m: UsageMeter) => Math.min(100, Math.round((m.used / m.limit) * 100));
const amount = (m: UsageMeter, n: number) =>
  m.money ? `$${n.toFixed(n % 1 ? 2 : 0)}` : n.toLocaleString("en-GB");
const list = (words: string[]) =>
  words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;

export function UsageSettings({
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
  const full = usage.meters.filter((m) => pct(m) >= 100);
  const near = usage.meters.filter((m) => pct(m) >= NEAR && pct(m) < 100);
  const ask = (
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
  );

  return (
    <>
      <SettingsHeader
        title="Usage"
        lead={`Your ${usage.plan} plan. Usage starts again on ${resets}.`}
      />

      {full.length > 0 ? (
        <Banner
          variant="danger"
          title={`You've reached this month's limit for ${list(full.map((m) => m.label.toLowerCase()))}`}
          description={`New work of that kind waits until ${resets}. Ask for a higher limit to keep going.`}
          action={ask}
        />
      ) : (
        near.length > 0 && (
          <Banner
            variant="warning"
            title="You're close to this month's limits"
            description={`${list(near.map((m) => m.label))} ${near.length === 1 ? "is" : "are"} over ${NEAR}%. When a limit is reached, new work waits until ${resets}.`}
            action={ask}
          />
        )
      )}

      <Rows label="Usage this month">
        {usage.meters.map((m) => {
          const p = pct(m);
          return (
            <li key={m.id} className="flex flex-col gap-2 p-4">
              <div className="flex items-baseline justify-between gap-3">
                <span id={`meter-${m.id}`} className="text-body font-medium">
                  {m.label}
                </span>
                <span className="text-body tabular-nums">
                  {`${amount(m, m.used)} of ${amount(m, m.limit)}`}
                </span>
              </div>
              <Progress
                value={p}
                aria-labelledby={`meter-${m.id}`}
                className={cn(
                  p >= 100
                    ? "[&>[data-slot=progress-indicator]]:bg-destructive"
                    : p >= NEAR && "[&>[data-slot=progress-indicator]]:bg-warning",
                )}
              />
              <span className="text-caption text-muted-foreground">
                {p >= 100 ? "Limit reached. " : p >= NEAR ? `${p}% used. ` : ""}
                {m.description}
              </span>
            </li>
          );
        })}
      </Rows>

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
