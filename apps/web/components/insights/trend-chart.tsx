import * as React from "react";

export type TrendPoint = { label: string; value: number };

const W = 100;
const H = 40;

// A plain SVG line: this period in cobalt over the previous one in grey. The picture is hidden
// from screen readers; the summary line and the table say the same thing in words.
export function TrendChart({
  title,
  column,
  summary,
  current,
  previous,
  format,
}: {
  title: string;
  column: string;
  summary: string;
  current: TrendPoint[];
  previous: number[]; // same length as current, oldest first; empty when there is nothing earlier
  format: (n: number) => string;
}) {
  const top = Math.max(1, ...current.map((p) => p.value), ...previous) * 1.05;
  // Round the axis up to a half step of its magnitude (5,049 -> 5,500) so the labels read cleanly.
  const mag = 10 ** Math.floor(Math.log10(top));
  const max = (Math.ceil((top / mag) * 2) / 2) * mag;
  const line = (values: number[]) =>
    values
      .map(
        (v, i) => `${((i / Math.max(1, values.length - 1)) * W).toFixed(2)},${H - (v / max) * H}`,
      )
      .join(" ");
  const now = line(current.map((p) => p.value));
  // Weekly rows past two weeks keep the table short.
  const step = current.length > 14 ? 7 : 1;
  const rows: { label: string; value: number }[] = [];
  for (let end = current.length; end > 0; end -= step) {
    const chunk = current.slice(Math.max(0, end - step), end);
    rows.unshift({
      label: step === 1 ? chunk[0].label : `${chunk[0].label} to ${chunk.at(-1)!.label}`,
      value: chunk.reduce((s, p) => s + p.value, 0),
    });
  }

  return (
    <figure className="flex flex-col gap-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-2">
        <h2 className="text-headline">{title}</h2>
        <div className="flex gap-4 text-caption text-muted-foreground">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-4 rounded-full bg-chart-1" aria-hidden />
            This period
          </span>
          {previous.length > 0 && (
            <span className="inline-flex items-center gap-1.5">
              <span className="w-4 border-t-2 border-dashed border-chart-3" aria-hidden />
              Previous period
            </span>
          )}
        </div>
      </div>
      <figcaption className="text-body text-muted-foreground">{summary}</figcaption>
      <div className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3" aria-hidden>
        <div className="flex h-44 flex-col justify-between text-right text-caption text-muted-foreground tabular-nums lg:h-60">
          <span>{format(Math.round(max))}</span>
          <span>{format(Math.round(max / 2))}</span>
          <span>0</span>
        </div>
        <div className="relative h-44 lg:h-60">
          <div className="absolute inset-0 flex flex-col justify-between">
            {[0, 1, 2].map((i) => (
              <div key={i} className="border-t border-border" />
            ))}
          </div>
          <svg
            viewBox={`0 0 ${W} ${H}`}
            preserveAspectRatio="none"
            className="absolute inset-0 size-full overflow-visible"
          >
            <polygon points={`0,${H} ${now} ${W},${H}`} className="fill-chart-1/10" />
            {previous.length > 0 && (
              <polyline
                points={line(previous)}
                fill="none"
                strokeWidth={1.5}
                strokeDasharray="4 4"
                vectorEffect="non-scaling-stroke"
                className="stroke-chart-3"
              />
            )}
            <polyline
              points={now}
              fill="none"
              strokeWidth={2.5}
              strokeLinejoin="round"
              vectorEffect="non-scaling-stroke"
              className="stroke-chart-1"
            />
          </svg>
        </div>
        <div className="col-start-2 mt-2 flex justify-between text-caption text-muted-foreground">
          <span>{current[0]?.label}</span>
          <span>{current.at(-1)?.label}</span>
        </div>
      </div>
      <details className="group">
        <summary className="inline-flex min-h-11 cursor-pointer items-center rounded-sm text-body font-medium text-link lg:min-h-0">
          Show as a table
        </summary>
        <table className="mt-2 w-full text-body">
          <caption className="sr-only">{title}</caption>
          <thead>
            <tr className="text-caption text-muted-foreground">
              <th scope="col" className="py-2 text-left font-medium">
                {step === 1 ? "Day" : "Week"}
              </th>
              <th scope="col" className="py-2 text-right font-medium">
                {column}
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.label} className="border-t">
                <th scope="row" className="py-2 text-left font-normal">
                  {r.label}
                </th>
                <td className="py-2 text-right tabular-nums">{format(r.value)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
