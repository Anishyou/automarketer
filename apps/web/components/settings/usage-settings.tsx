"use client";

import * as React from "react";
import { Rows, SettingsHeader } from "@/components/settings/section";
import type { UsageGroup, UsageMeter } from "@/components/settings/types";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Field, FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { usd } from "@/lib/money";
import { cn } from "@/lib/utils";

// Near the limit from here.
const NEAR = 80;
const pct = (m: UsageMeter) => Math.min(100, Math.floor((m.used / m.limit) * 100));
const amount = (m: UsageMeter, n: number) =>
  m.money ? (Number.isInteger(n) ? `$${n}` : usd(n)) : n.toLocaleString("en-GB");
const list = (words: string[]) =>
  words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;

// Usage against each limit (FR-L3): a Banner per group near or at a limit, the meters, and the
// monthly budget when `budget` is given (its `onSave` answers the error to show, or null).
export function UsageSettings({
  lead,
  groups,
  action,
  budget,
}: {
  lead: string;
  groups: UsageGroup[];
  action?: React.ReactNode; // in the Banners
  budget?: { value: number; max: number; onSave: (usd: number) => Promise<string | null> };
}) {
  return (
    <>
      <SettingsHeader title="Usage" lead={lead} />

      {groups.map((g) => {
        const full = g.meters.filter((m) => pct(m) >= 100);
        const near = g.meters.filter((m) => pct(m) >= NEAR && pct(m) < 100);
        if (full.length > 0)
          return (
            <Banner
              key={g.label}
              variant="danger"
              title={`You've reached ${g.period} limit for ${list(full.map((m) => m.label.toLowerCase()))}`}
              description={`New work of that kind waits until ${g.resets}.${g.raise ? ` ${g.raise}` : ""}`}
              action={action}
            />
          );
        return (
          near.length > 0 && (
            <Banner
              key={g.label}
              variant="warning"
              title={`You're close to ${g.period} limits`}
              description={`${list(near.map((m) => m.label))} ${near.length === 1 ? "is" : "are"} over ${NEAR}%. When a limit is reached, new work waits until ${g.resets}.`}
              action={action}
            />
          )
        );
      })}

      {groups.map((g) => (
        <Rows key={g.label} label={g.label}>
          {g.meters.map((m) => {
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
      ))}

      {budget && <Budget key={budget.value} {...budget} />}
    </>
  );
}

function Budget({
  value,
  max,
  onSave,
}: {
  value: number;
  max: number;
  onSave: (usd: number) => Promise<string | null>;
}) {
  const [draft, setDraft] = React.useState(String(value));
  const [error, setError] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);
  const save = async () => {
    const n = Number(draft);
    if (!/^\d+(\.\d{1,2})?$/.test(draft.trim()) || n < 1 || n > max)
      return setError(`Enter an amount from $1 to $${max}.`);
    setSaving(true);
    setError(await onSave(n));
    setSaving(false);
  };
  return (
    <form
      noValidate
      className="flex flex-col gap-4 rounded-2xl border p-4"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <Field>
        <Label htmlFor="budget">Monthly budget in US dollars</Label>
        <Input
          id="budget"
          inputMode="decimal"
          autoComplete="off"
          value={draft}
          aria-invalid={error !== null}
          aria-describedby={error ? "budget-help budget-error" : "budget-help"}
          onChange={(e) => {
            setDraft(e.target.value);
            setError(null);
          }}
        />
        <p id="budget-help" className="text-caption text-muted-foreground">
          {`When it's spent, writing and image making wait for the next month. At most $${max}.`}
        </p>
        {error && <FieldError id="budget-error">{error}</FieldError>}
      </Field>
      <Button type="submit" className="w-full sm:w-max" loading={saving}>
        Save budget
      </Button>
    </form>
  );
}
