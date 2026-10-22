import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { platform, type CalendarSlot } from "./types";

const WEEK = 7 * 24 * 60 * 60 * 1000;

// The first 4 weeks of proposed slots, one card per week, times in the brand's timezone.
export function CalendarPreview({
  slots,
  start,
  timezone,
}: {
  slots: CalendarSlot[];
  start: string; // the Monday the plan starts, ISO
  timezone: string;
}) {
  const weeks = [0, 1, 2, 3].map((w) => {
    const from = Date.parse(start) + w * WEEK;
    return {
      label: `Week ${w + 1} · ${formatInTimeZone(from, timezone, "d MMM")} – ${formatInTimeZone(from + WEEK - 1, timezone, "d MMM")}`,
      slots: slots.filter((s) => Date.parse(s.at) >= from && Date.parse(s.at) < from + WEEK),
    };
  });

  return (
    <div className="flex flex-col gap-8">
      {weeks.map((week) => (
        <section key={week.label} className="flex flex-col gap-3">
          <h2 className="text-headline">{week.label}</h2>
          <Card className="gap-0 py-0 lg:py-0">
            {week.slots.map((s, i) => {
              const p = platform(s.platform);
              return (
                <React.Fragment key={s.at}>
                  {i > 0 && <Separator />}
                  <div className="flex flex-col gap-2 py-4 lg:flex-row lg:gap-4">
                    <div className="flex shrink-0 items-baseline gap-2 lg:w-30 lg:flex-col lg:gap-0">
                      <span className="text-body font-medium">
                        {formatInTimeZone(s.at, timezone, "EEE d MMM")}
                      </span>
                      <span className="text-caption text-muted-foreground tabular-nums">
                        {formatInTimeZone(s.at, timezone, "HH:mm")}
                      </span>
                    </div>
                    <div className="flex min-w-0 flex-col gap-1">
                      <div className="flex flex-wrap items-center gap-2 text-caption">
                        <p.Icon className="size-4 text-muted-foreground" aria-hidden />
                        <span>{p.short}</span>
                        <Badge>{s.pillar}</Badge>
                        <span className="text-muted-foreground">{s.format}</span>
                      </div>
                      <p className="text-body">{s.idea}</p>
                      <p className="text-caption text-muted-foreground">{`Why now: ${s.whyNow}`}</p>
                    </div>
                  </div>
                </React.Fragment>
              );
            })}
            {week.slots.length === 0 && (
              <p className="py-4 text-body text-muted-foreground">No posts this week.</p>
            )}
          </Card>
        </section>
      ))}
    </div>
  );
}
