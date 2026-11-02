import { formatInTimeZone } from "date-fns-tz";
import { Badge } from "@/components/ui/badge";
import { platform, type CalendarSlot } from "./types";

const WEEK = 7 * 24 * 60 * 60 * 1000;

// The first 4 weeks of proposed slots as an agenda: a date block, the idea, where and why now.
// Times are in the brand's timezone.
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
      label: `Week of ${formatInTimeZone(from, timezone, "d MMM")}`,
      slots: slots.filter((s) => Date.parse(s.at) >= from && Date.parse(s.at) < from + WEEK),
    };
  });

  return (
    <div className="flex flex-col divide-y">
      {weeks.map((week) => (
        <section key={week.label} className="flex flex-col gap-4 py-6 first:pt-0 last:pb-0">
          <div className="flex items-baseline justify-between gap-4">
            <h2 className="text-headline">{week.label}</h2>
            <span className="text-caption text-muted-foreground tabular-nums">
              {`${week.slots.length} ${week.slots.length === 1 ? "post" : "posts"}`}
            </span>
          </div>
          {week.slots.length === 0 && (
            <p className="text-body text-muted-foreground">No posts this week.</p>
          )}
          <ul className="flex flex-col gap-4">
            {week.slots.map((s) => {
              const p = platform(s.platform);
              const time = formatInTimeZone(s.at, timezone, "HH:mm");
              return (
                <li key={s.at} className="flex gap-4">
                  <div className="flex size-12 shrink-0 flex-col items-center justify-center rounded-lg bg-card lg:size-14">
                    <span className="text-caption text-muted-foreground">
                      {formatInTimeZone(s.at, timezone, "EEE")}
                    </span>
                    <span className="text-title tabular-nums">
                      {formatInTimeZone(s.at, timezone, "d")}
                    </span>
                  </div>
                  <div className="flex min-w-0 flex-1 flex-col gap-1">
                    <div className="flex flex-col lg:flex-row lg:items-baseline lg:justify-between lg:gap-4">
                      <p className="text-body font-medium">{s.idea}</p>
                      <span className="text-caption text-muted-foreground tabular-nums lg:text-body">
                        {time}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-caption">
                      <span className="flex items-center gap-1.5">
                        <p.Icon className="size-4 text-muted-foreground" aria-hidden />
                        {p.short}
                      </span>
                      <span className="text-muted-foreground">{s.format}</span>
                      <Badge>{s.pillar}</Badge>
                    </div>
                    <p className="text-caption text-muted-foreground">{`Why now: ${s.whyNow}`}</p>
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}
