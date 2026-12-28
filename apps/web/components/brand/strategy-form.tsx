"use client";

import * as React from "react";
import { Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { FieldDescription, FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { useToast } from "@/components/ui/toast";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { DisabledReason } from "@/components/ui/tooltip";
import { countries } from "@/lib/countries";
import { cn } from "@/lib/utils";
import {
  platforms,
  type Cadence,
  type Day,
  type Objective,
  type Platform,
  type Strategy,
} from "./types";

const objectives: { value: Objective; label: string; caption: string }[] = [
  { value: "awareness", label: "Awareness", caption: "Get known by more people nearby." },
  { value: "traffic", label: "Traffic", caption: "Send people to your website." },
  { value: "engagement", label: "Engagement", caption: "Get likes, comments and shares." },
  { value: "conversions", label: "Conversions", caption: "Get bookings or orders." },
  { value: "leads", label: "Leads", caption: "Get enquiries you can follow up." },
  { value: "sales", label: "Sales", caption: "Sell products online." },
];
const days: { value: Day; label: string; name: string }[] = [
  { value: "mon", label: "Mon", name: "Monday" },
  { value: "tue", label: "Tue", name: "Tuesday" },
  { value: "wed", label: "Wed", name: "Wednesday" },
  { value: "thu", label: "Thu", name: "Thursday" },
  { value: "fri", label: "Fri", name: "Friday" },
  { value: "sat", label: "Sat", name: "Saturday" },
  { value: "sun", label: "Sun", name: "Sunday" },
];
const times = Array.from({ length: 16 }, (_, i) => `${String(i + 7).padStart(2, "0")}:00`);
const mixes = [
  { key: "images", label: "Images", fill: "bg-chart-1" },
  { key: "carousels", label: "Carousels", fill: "bg-chart-2" },
  { key: "videos", label: "Videos", fill: "bg-chart-4" },
] as const;
// The API's limits: names and angles are capped by the inputs, 5 angles by Add angle.
const NAME_MAX = 40;
const ANGLE_MAX = 120;
const ANGLES_MAX = 5;
// Made once: the closed Select keeps every item mounted, so typing in the form skips them.
const NO_COUNTRY = "none";
const countryItems = [{ code: NO_COUNTRY, name: "No country" }, ...countries].map((c) => (
  <SelectItem key={c.code} value={c.code}>
    {c.name}
  </SelectItem>
));
const newCadence: Cadence = { perWeek: 2, auto: true, days: [], time: "18:00" };

export type StrategyErrors = {
  platforms?: string;
  days?: Partial<Record<Platform, string>>;
  fewPillars?: string;
  pillars?: (string | undefined)[];
  languages?: string;
  mix?: string;
};

export const mixTotal = (s: Strategy) => s.mix.images + s.mix.carousels + s.mix.videos;

export function strategyErrors(s: Strategy): StrategyErrors {
  const chosen = Object.entries(s.cadence) as [Platform, Cadence][];
  const days = Object.fromEntries(
    chosen
      .filter(([, c]) => !c.auto && c.days.length === 0)
      .map(([p]) => [p, "Pick at least one day."]),
  );
  // Close to the API's casefold: upper first so "ß" and "SS" meet.
  const key = (name: string) => name.trim().toUpperCase().toLowerCase();
  const pillars = s.pillars.map((p, i) =>
    !p.name.trim()
      ? "Name this pillar."
      : s.pillars.slice(0, i).some((q) => key(q.name) === key(p.name))
        ? "Each pillar needs its own name."
        : p.angles.some((a) => a.trim())
          ? undefined
          : "Add an example angle.",
  );
  const total = mixTotal(s);
  return {
    platforms: chosen.length ? undefined : "Pick at least one platform.",
    fewPillars: s.pillars.length >= 4 ? undefined : "Add at least 4 pillars.",
    days: Object.keys(days).length ? days : undefined,
    pillars: pillars.some(Boolean) ? pillars : undefined,
    languages: s.languages.some((l) => l.on) ? undefined : "Pick at least one language.",
    mix: Object.values(s.mix).some((n) => !Number.isInteger(n) || n < 0 || n > 100)
      ? "Use whole numbers from 0 to 100."
      : total === 100
        ? undefined
        : `Make the mix add up to 100 %. It's ${total} % now.`,
  };
}
export const hasStrategyErrors = (e: StrategyErrors) => Object.values(e).some(Boolean);

// "16 posts every 4 weeks on Instagram, Facebook and Google Business."
export function planSummary(s: Strategy) {
  const chosen = platforms.filter((p) => s.cadence[p.id]);
  if (chosen.length === 0) return "Pick a platform to see your plan.";
  const posts = chosen.reduce((n, p) => n + s.cadence[p.id]!.perWeek * 4, 0);
  const names = chosen.map((p) => p.short);
  const list =
    names.length === 1 ? names[0] : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
  return `${posts} posts every 4 weeks on ${list}.`;
}

function CheckRow({
  id,
  label,
  checked,
  onChange,
}: {
  id: string;
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <div className="flex min-h-11 items-center gap-3">
      <Checkbox id={id} checked={checked} onCheckedChange={(c) => onChange(c === true)} />
      <Label htmlFor={id} className="text-body font-normal">
        {label}
      </Label>
    </div>
  );
}

// Goal, platforms with cadence, pillars, language, country, content mix and autopilot (FR-D1, FR-D2),
// under a live one-line summary of the plan. Controlled; the screen or wizard step owns saving
// and passes errors after a submit.
export function StrategyForm({
  value,
  errors,
  onChange,
}: {
  value: Strategy;
  errors: StrategyErrors;
  onChange: (value: Strategy) => void;
}) {
  const id = React.useId();
  const { show } = useToast();
  const set = (patch: Partial<Strategy>) => onChange({ ...value, ...patch });
  const setCadence = (p: Platform, patch: Partial<Cadence>) =>
    set({ cadence: { ...value.cadence, [p]: { ...value.cadence[p]!, ...patch } } });
  const togglePlatform = (p: Platform, on: boolean) => {
    const cadence = { ...value.cadence };
    if (on) cadence[p] = newCadence;
    else delete cadence[p];
    set({ cadence });
  };
  const setPillar = (i: number, name: string, angles = value.pillars[i].angles) =>
    set({ pillars: value.pillars.map((p, j) => (j === i ? { name, angles } : p)) });
  const total = mixTotal(value);

  return (
    <div className="flex min-w-0 flex-col gap-12">
      <p aria-live="polite" className="text-headline font-normal">
        {planSummary(value)}
      </p>

      <section className="flex flex-col gap-4">
        <h2 className="text-title">Goal</h2>
        <RadioGroup
          aria-label="Main goal"
          value={value.objective}
          onValueChange={(v) => set({ objective: v as Objective })}
          className="md:grid-cols-2 lg:grid-cols-3"
        >
          {objectives.map((o) => (
            <RadioGroupItem key={o.value} value={o.value} title={o.label} description={o.caption} />
          ))}
        </RadioGroup>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="text-title">Platforms</h2>
        <div className="flex flex-col gap-3">
          {platforms.map((p) => {
            const cadence = value.cadence[p.id];
            const row = (
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <div className="flex min-h-11 flex-1 items-center gap-3">
                  <Checkbox
                    id={`${id}-${p.id}`}
                    checked={Boolean(cadence)}
                    onCheckedChange={(c) => togglePlatform(p.id, c === true)}
                  />
                  <span
                    aria-hidden
                    className="flex size-10 shrink-0 items-center justify-center rounded-md bg-secondary"
                  >
                    <p.Icon className="size-5" />
                  </span>
                  <Label htmlFor={`${id}-${p.id}`} className="text-body font-medium">
                    {p.name}
                  </Label>
                </div>
                {cadence && (
                  <div className="flex items-center gap-2">
                    <Label htmlFor={`${id}-${p.id}-per-week`} className="text-body font-normal">
                      Posts per week
                    </Label>
                    <Select
                      value={String(cadence.perWeek)}
                      onValueChange={(v) => setCadence(p.id, { perWeek: Number(v) })}
                    >
                      <SelectTrigger
                        id={`${id}-${p.id}-per-week`}
                        aria-describedby={`${id}-${p.id}-name`}
                        className="w-20"
                      >
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {[1, 2, 3, 4, 5, 6, 7].map((n) => (
                          <SelectItem key={n} value={String(n)}>
                            {n}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <span id={`${id}-${p.id}-name`} className="sr-only">
                      {p.name}
                    </span>
                  </div>
                )}
              </div>
            );
            if (!cadence) return <div key={p.id}>{row}</div>;
            return (
              <Card key={p.id} className="gap-3 p-4 lg:p-4">
                {row}
                <div className="flex min-h-11 items-center gap-3">
                  <Switch
                    id={`${id}-${p.id}-auto`}
                    checked={cadence.auto}
                    onCheckedChange={(auto) => setCadence(p.id, { auto })}
                  />
                  <Label htmlFor={`${id}-${p.id}-auto`} className="text-body font-normal">
                    Let AutoMarketer pick days and times
                  </Label>
                </div>
                {!cadence.auto && (
                  <div className="flex flex-col gap-4 lg:flex-row lg:items-end">
                    <div className="flex min-w-0 flex-col gap-2">
                      <span id={`${id}-${p.id}-days`} className="text-caption font-medium">
                        Days
                      </span>
                      <ToggleGroup
                        type="multiple"
                        aria-labelledby={`${id}-${p.id}-days`}
                        value={cadence.days}
                        onValueChange={(v) =>
                          setCadence(p.id, {
                            days: days.map((d) => d.value).filter((d) => v.includes(d)),
                          })
                        }
                      >
                        {days.map((d) => (
                          <ToggleGroupItem key={d.value} value={d.value} aria-label={d.name}>
                            {d.label}
                          </ToggleGroupItem>
                        ))}
                      </ToggleGroup>
                    </div>
                    <div className="flex flex-col gap-2">
                      <Label htmlFor={`${id}-${p.id}-time`}>Time</Label>
                      <Select
                        value={cadence.time}
                        onValueChange={(time) => setCadence(p.id, { time })}
                      >
                        <SelectTrigger id={`${id}-${p.id}-time`} className="w-28 tabular-nums">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {times.map((t) => (
                            <SelectItem key={t} value={t}>
                              {t}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                  </div>
                )}
                {errors.days?.[p.id] && <FieldError>{errors.days[p.id]}</FieldError>}
              </Card>
            );
          })}
        </div>
        {errors.platforms && <FieldError>{errors.platforms}</FieldError>}
      </section>

      <section className="flex flex-col gap-4">
        <div className="flex items-center justify-between gap-4">
          <div className="flex items-baseline gap-3">
            <h2 className="text-title">Content pillars</h2>
            <span className="text-caption text-muted-foreground">4 to 6</span>
          </div>
          <DisabledReason reason={value.pillars.length >= 6 ? "Up to 6 pillars" : undefined}>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={value.pillars.length >= 6}
              onClick={() => set({ pillars: [...value.pillars, { name: "", angles: [""] }] })}
            >
              <Plus aria-hidden />
              Add pillar
            </Button>
          </DisabledReason>
        </div>
        {errors.fewPillars && <FieldError>{errors.fewPillars}</FieldError>}
        <div className="grid gap-4 md:grid-cols-2">
          {value.pillars.map((pillar, i) => (
            <Card key={i} className="gap-3 p-4 lg:p-4">
              <div className="flex items-end gap-2">
                <div className="flex min-w-0 flex-1 flex-col gap-2">
                  <Label htmlFor={`${id}-pillar-${i}`}>Pillar name</Label>
                  <Input
                    id={`${id}-pillar-${i}`}
                    value={pillar.name}
                    maxLength={NAME_MAX}
                    aria-invalid={Boolean(errors.pillars?.[i]) || undefined}
                    onChange={(e) => setPillar(i, e.target.value)}
                  />
                </div>
                <DisabledReason
                  reason={value.pillars.length <= 4 ? "Keep at least 4 pillars" : undefined}
                >
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    aria-label={`Remove ${pillar.name || "this pillar"}`}
                    disabled={value.pillars.length <= 4}
                    onClick={() => set({ pillars: value.pillars.filter((_, j) => j !== i) })}
                  >
                    <X aria-hidden />
                  </Button>
                </DisabledReason>
              </div>
              {errors.pillars?.[i] && <FieldError>{errors.pillars[i]}</FieldError>}
              {pillar.angles.map((angle, k) => (
                <div key={k} className="flex flex-col gap-2">
                  <Label htmlFor={`${id}-pillar-${i}-angle-${k}`} className="text-muted-foreground">
                    Example angle
                  </Label>
                  <Input
                    id={`${id}-pillar-${i}-angle-${k}`}
                    value={angle}
                    maxLength={ANGLE_MAX}
                    onChange={(e) =>
                      setPillar(
                        i,
                        pillar.name,
                        pillar.angles.map((a, j) => (j === k ? e.target.value : a)),
                      )
                    }
                  />
                </div>
              ))}
              <DisabledReason
                reason={pillar.angles.length >= ANGLES_MAX ? "Up to 5 angles" : undefined}
              >
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="w-fit"
                  disabled={pillar.angles.length >= ANGLES_MAX}
                  onClick={() => setPillar(i, pillar.name, [...pillar.angles, ""])}
                >
                  <Plus aria-hidden />
                  Add angle
                </Button>
              </DisabledReason>
            </Card>
          ))}
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="text-title">Language</h2>
        <div className="flex flex-col">
          {value.languages.map((l, i) => (
            <CheckRow
              key={l.name}
              id={`${id}-lang-${i}`}
              label={l.name}
              checked={l.on}
              onChange={(on) =>
                set({ languages: value.languages.map((x, j) => (j === i ? { ...x, on } : x)) })
              }
            />
          ))}
        </div>
        {errors.languages && <FieldError>{errors.languages}</FieldError>}
      </section>

      <section className="flex flex-col gap-4">
        <h2 id={`${id}-country`} className="text-title">
          Country
        </h2>
        <div className="flex max-w-xl flex-col gap-2">
          <Select
            value={value.country ?? ""}
            onValueChange={(v) => set({ country: v === NO_COUNTRY ? null : v })}
          >
            <SelectTrigger
              aria-labelledby={`${id}-country`}
              aria-describedby={`${id}-country-help`}
              className="max-w-sm"
            >
              <SelectValue placeholder="Choose a country" />
            </SelectTrigger>
            <SelectContent>{countryItems}</SelectContent>
          </Select>
          <FieldDescription id={`${id}-country-help`}>
            {value.country === null
              ? "Without a country, we plan no public holidays and use the northern hemisphere's seasons."
              : "We plan around its public holidays and seasons."}{" "}
            Posts already planned stay as they are until you generate the calendar again.
          </FieldDescription>
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="text-title">Content mix</h2>
        {/* Each segment is named in the legend, so colour is never the only cue. */}
        <div aria-hidden className="flex h-6 gap-0.5 overflow-hidden rounded-full bg-secondary">
          {mixes.map((m) => (
            <div
              key={m.key}
              className={cn(m.fill, "transition-[width] duration-(--duration-base)")}
              style={{ width: `${(value.mix[m.key] / Math.max(total, 100)) * 100}%` }}
            />
          ))}
        </div>
        <ul className="flex flex-wrap gap-x-6 gap-y-1 text-caption">
          {mixes.map((m) => (
            <li key={m.key} className="flex items-center gap-2 tabular-nums">
              <span aria-hidden className={cn("size-2.5 rounded-full", m.fill)} />
              {`${m.label} ${value.mix[m.key]} %`}
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap items-end gap-4">
          {mixes.map((m) => (
            <div key={m.key} className="flex flex-col gap-2">
              <Label htmlFor={`${id}-mix-${m.key}`}>{m.label}</Label>
              <div className="flex items-center gap-2">
                <Input
                  id={`${id}-mix-${m.key}`}
                  type="number"
                  inputMode="numeric"
                  min={0}
                  max={100}
                  className="w-20 tabular-nums"
                  aria-invalid={Boolean(errors.mix) || undefined}
                  value={value.mix[m.key]}
                  onChange={(e) =>
                    set({ mix: { ...value.mix, [m.key]: e.target.valueAsNumber || 0 } })
                  }
                />
                <span className="text-body text-muted-foreground" aria-hidden>
                  %
                </span>
              </div>
            </div>
          ))}
          <p className="pb-2.5 text-caption text-muted-foreground tabular-nums">{`Total ${total} %`}</p>
        </div>
        {errors.mix && <FieldError>{errors.mix}</FieldError>}
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="text-title">Autopilot</h2>
        <div className="flex max-w-xl flex-col gap-2">
          <div className="flex min-h-11 items-center gap-3">
            <Switch
              id={`${id}-autopilot`}
              checked={value.autopilot}
              aria-describedby={`${id}-autopilot-help`}
              onCheckedChange={(autopilot) => {
                set({ autopilot });
                show({ title: autopilot ? "Autopilot on" : "Autopilot off" });
              }}
            />
            <Label htmlFor={`${id}-autopilot`} className="text-body font-normal">
              Post without asking me
            </Label>
          </div>
          <FieldDescription id={`${id}-autopilot-help`}>
            When this is on, we approve a post without warnings 24 hours after we email you about
            it, unless you change or reject it first. It stays off until you turn it on.
          </FieldDescription>
        </div>
      </section>
    </div>
  );
}
