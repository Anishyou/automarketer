import { formatInTimeZone, fromZonedTime } from "date-fns-tz";
import { Badge } from "@/components/ui/badge";
import { platform, type CalendarSlot } from "./types";

const DAY = 24 * 60 * 60 * 1000;

// "London time" for Europe/London, "UTC" for UTC.
export const zoneName = (timezone: string) =>
  timezone === "UTC" ? "UTC" : `${timezone.split("/").at(-1)!.replaceAll("_", " ")} time`;

// The first `weeks` weeks of proposed slots as an agenda: a date block, the idea, where and why now.
// Times are in the brand's timezone.
export function CalendarPreview({
  slots,
  start,
  timezone,
  weeks: count = 4,
}: {
  slots: CalendarSlot[];
  start: string; // the day the plan starts, ISO
  timezone: string;
  weeks?: number;
}) {
  // Weeks start at local midnight, so a clock change inside the plan moves no boundary.
  const first = Date.parse(`${formatInTimeZone(start, timezone, "yyyy-MM-dd")}T00:00:00Z`);
  const midnight = (w: number) =>
    fromZonedTime(new Date(first + w * 7 * DAY).toISOString().slice(0, 10), timezone).getTime();
  const weeks = Array.from({ length: count }, (_, w) => {
    const from = midnight(w);
    const to = midnight(w + 1);
    return {
      label: `Week of ${formatInTimeZone(from, timezone, "d MMM")}`,
      slots: slots.filter((s) => Date.parse(s.at) >= from && Date.parse(s.at) < to),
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
                <li key={s.id ?? s.at} className="flex gap-4">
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
                    {s.whyNow && (
                      <p className="text-caption text-muted-foreground">{`Why now: ${s.whyNow}`}</p>
                    )}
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
