"use client";

import * as React from "react";
import { Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { FieldDescription, FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { useToast } from "@/components/ui/toast";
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
const days: { value: Day; label: string }[] = [
  { value: "mon", label: "Mon" },
  { value: "tue", label: "Tue" },
  { value: "wed", label: "Wed" },
  { value: "thu", label: "Thu" },
  { value: "fri", label: "Fri" },
  { value: "sat", label: "Sat" },
  { value: "sun", label: "Sun" },
];
const times = Array.from({ length: 16 }, (_, i) => `${String(i + 7).padStart(2, "0")}:00`);
const mixes = [
  { key: "images", label: "Images" },
  { key: "carousels", label: "Carousels" },
  { key: "videos", label: "Videos" },
] as const;
const newCadence: Cadence = { perWeek: 2, auto: true, days: [], time: "18:00" };

export type StrategyErrors = {
  platforms?: string;
  days?: Partial<Record<Platform, string>>;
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
  const pillars = s.pillars.map((p) => (p.name.trim() ? undefined : "Name this pillar."));
  const total = mixTotal(s);
  return {
    platforms: chosen.length ? undefined : "Pick at least one platform.",
    days: Object.keys(days).length ? days : undefined,
    pillars: pillars.some(Boolean) ? pillars : undefined,
    languages: s.languages.some((l) => l.on) ? undefined : "Pick at least one language.",
    mix: total === 100 ? undefined : `Make the mix add up to 100 %. It's ${total} % now.`,
  };
}
export const hasStrategyErrors = (e: StrategyErrors) => Object.values(e).some(Boolean);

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

// Goal, platforms with cadence, pillars, language, content mix and autopilot (FR-D1, FR-D2).
// Controlled; the screen or wizard step owns saving and passes errors after a submit.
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
  const objective = objectives.find((o) => o.value === value.objective)!;
  const total = mixTotal(value);

  return (
    <div className="flex min-w-0 flex-col gap-12">
      <section className="flex flex-col gap-4">
        <h2 className="text-title">Goal</h2>
        <div className="flex max-w-sm flex-col gap-2">
          <Label htmlFor={`${id}-goal`}>Main goal</Label>
          <Select value={value.objective} onValueChange={(v) => set({ objective: v as Objective })}>
            <SelectTrigger id={`${id}-goal`} aria-describedby={`${id}-goal-caption`}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {objectives.map((o) => (
                <SelectItem key={o.value} value={o.value}>
                  {o.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <FieldDescription id={`${id}-goal-caption`}>{objective.caption}</FieldDescription>
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="text-title">Platforms</h2>
        <div className="flex flex-col gap-2">
          {platforms.map((p) => {
            const cadence = value.cadence[p.id];
            return (
              <div key={p.id} className="flex flex-col gap-2">
                <CheckRow
                  id={`${id}-${p.id}`}
                  label={p.name}
                  checked={Boolean(cadence)}
                  onChange={(on) => togglePlatform(p.id, on)}
                />
                {cadence && (
                  <Card className="gap-3 bg-background p-4 lg:p-4">
                    <div className="flex max-w-sm flex-col gap-2">
                      <Label htmlFor={`${id}-${p.id}-per-week`}>Posts per week</Label>
                      <Select
                        value={String(cadence.perWeek)}
                        onValueChange={(v) => setCadence(p.id, { perWeek: Number(v) })}
                      >
                        <SelectTrigger
                          id={`${id}-${p.id}-per-week`}
                          aria-describedby={`${id}-${p.id}-name`}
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
                    <CheckRow
                      id={`${id}-${p.id}-auto`}
                      label="Let AutoMarketer pick days and times"
                      checked={cadence.auto}
                      onChange={(auto) => setCadence(p.id, { auto })}
                    />
                    {!cadence.auto && (
                      <>
                        <div className="grid grid-cols-2 gap-x-4 lg:grid-cols-4">
                          {days.map((d) => (
                            <CheckRow
                              key={d.value}
                              id={`${id}-${p.id}-${d.value}`}
                              label={d.label}
                              checked={cadence.days.includes(d.value)}
                              onChange={(on) =>
                                setCadence(p.id, {
                                  days: on
                                    ? days
                                        .map((x) => x.value)
                                        .filter((x) => x === d.value || cadence.days.includes(x))
                                    : cadence.days.filter((x) => x !== d.value),
                                })
                              }
                            />
                          ))}
                        </div>
                        {errors.days?.[p.id] && <FieldError>{errors.days[p.id]}</FieldError>}
                        <div className="flex max-w-sm flex-col gap-2">
                          <Label htmlFor={`${id}-${p.id}-time`}>Time</Label>
                          <Select
                            value={cadence.time}
                            onValueChange={(time) => setCadence(p.id, { time })}
                          >
                            <SelectTrigger id={`${id}-${p.id}-time`}>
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
                      </>
                    )}
                  </Card>
                )}
              </div>
            );
          })}
        </div>
        {errors.platforms && <FieldError>{errors.platforms}</FieldError>}
      </section>

      <section className="flex flex-col gap-4">
        <div className="flex flex-col gap-1">
          <h2 className="text-title">Content pillars</h2>
          <p className="text-caption text-muted-foreground">
            4 to 6 themes your posts rotate through.
          </p>
        </div>
        {value.pillars.map((pillar, i) => (
          <Card key={i} className="gap-3 lg:p-4">
            <div className="flex items-end gap-2">
              <div className="flex min-w-0 flex-1 flex-col gap-2">
                <Label htmlFor={`${id}-pillar-${i}`}>Pillar name</Label>
                <Input
                  id={`${id}-pillar-${i}`}
                  value={pillar.name}
                  aria-invalid={Boolean(errors.pillars?.[i]) || undefined}
                  onChange={(e) => setPillar(i, e.target.value)}
                />
              </div>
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
            <Button
              type="button"
              variant="secondary"
              size="sm"
              className="w-fit"
              onClick={() => setPillar(i, pillar.name, [...pillar.angles, ""])}
            >
              <Plus aria-hidden />
              Add angle
            </Button>
          </Card>
        ))}
        <Button
          type="button"
          variant="secondary"
          className="w-fit"
          disabled={value.pillars.length >= 6}
          onClick={() => set({ pillars: [...value.pillars, { name: "", angles: [""] }] })}
        >
          <Plus aria-hidden />
          Add pillar
        </Button>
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
        <h2 className="text-title">Content mix</h2>
        <div className="grid max-w-md grid-cols-3 gap-4">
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
                  className="tabular-nums"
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
        </div>
        <p className="text-caption text-muted-foreground tabular-nums">{`Total ${total} %`}</p>
        {errors.mix && <FieldError>{errors.mix}</FieldError>}
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="text-title">Autopilot</h2>
        <div className="flex max-w-xl items-start gap-3">
          <Switch
            id={`${id}-autopilot`}
            className="mt-0.5"
            checked={value.autopilot}
            aria-describedby={`${id}-autopilot-help`}
            onCheckedChange={(autopilot) => {
              set({ autopilot });
              show({ title: autopilot ? "Autopilot on" : "Autopilot off" });
            }}
          />
          <div className="flex flex-col gap-1">
            <Label htmlFor={`${id}-autopilot`}>Autopilot</Label>
            <FieldDescription id={`${id}-autopilot-help`}>
              Plan new posts every Monday so there are always 2 weeks ahead. You still approve every
              post.
            </FieldDescription>
          </div>
        </div>
      </section>
    </div>
  );
}
