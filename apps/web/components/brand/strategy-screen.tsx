"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { BrandHeader, BrandTitle, type HeaderBrand } from "./brand-header";
import { StrategyForm, hasStrategyErrors, strategyErrors } from "./strategy-form";
import type { PillarSuggestion, Strategy, StrategySave } from "./types";

export type StrategyLoad = "ready" | "loading" | "error";

// What a failed save says. A 422 means the values, not the connection.
export const saveFailed = (outcome: Exclude<StrategySave, "saved">) => ({
  variant: "error" as const,
  title: "Couldn't save the strategy",
  description:
    outcome === "invalid"
      ? "Some of it is outside what we can plan. Check each section and try again."
      : "Check your connection and try again.",
});

export function StrategySkeleton() {
  return (
    <div aria-busy="true" className="flex max-w-3xl flex-col gap-12">
      <span className="sr-only">Loading</span>
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className="flex flex-col gap-4">
          <Skeleton className="h-7 w-40" />
          <Skeleton className="h-16 w-full rounded-lg" />
          <Skeleton className="h-4 w-2/3" />
        </div>
      ))}
    </div>
  );
}

export function StrategyLoadError({ onRetry }: { onRetry: () => void }) {
  return (
    <Banner
      variant="danger"
      title="Couldn't load the strategy"
      description="Check your connection and try again."
      action={
        <Button type="button" variant="secondary" size="sm" onClick={onRetry}>
          Try again
        </Button>
      }
    />
  );
}

// Pillars being suggested from the brand profile (FR-D2), or the way on when that failed.
export function PillarSuggestionBanner({
  suggestion,
  onRetry,
}: {
  suggestion: PillarSuggestion;
  onRetry?: () => void;
}) {
  if (!suggestion) return null;
  if (suggestion === "failed")
    return (
      <Banner
        variant="warning"
        title="Couldn't suggest pillars"
        description="Add at least 4 yourself, or try again."
        action={
          <Button type="button" variant="secondary" size="sm" onClick={onRetry}>
            Try again
          </Button>
        }
      />
    );
  return (
    <Banner
      title="Suggesting content pillars"
      description="We're writing them from your brand profile."
      action={
        <Progress value={suggestion.progress} aria-label="Suggesting pillars" className="lg:w-40" />
      }
    />
  );
}

// The strategy screen (FR-M1, FR-D1, FR-D2). The strategy is controlled and saving is an async
// callback, so the prototype simulates it and the real page calls the API; the screen validates
// and toasts the save. `children` is the prototype's Prototype states pill.
export function StrategyScreen({
  brand,
  basePath,
  timezone,
  load,
  onRetry,
  value,
  onChange,
  save,
  suggestion = null,
  onSuggest,
  canEdit = true,
  children,
}: {
  brand: HeaderBrand;
  basePath: string;
  timezone: string; // for the saved date
  load: StrategyLoad;
  onRetry: () => void;
  value: Strategy | null; // null only while not ready
  onChange: (value: Strategy) => void;
  save: (value: Strategy) => Promise<StrategySave>;
  suggestion?: PillarSuggestion;
  onSuggest?: () => void;
  canEdit?: boolean; // false: the strategy is shown, and nothing in it can be changed
  children?: React.ReactNode;
}) {
  const { show: toast } = useToast();
  const [showErrors, setShowErrors] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const formRef = React.useRef<HTMLFieldSetElement>(null);
  const ready = load === "ready" && value !== null;
  const errors = showErrors && value ? strategyErrors(value) : {};

  const submit = async () => {
    if (!value) return;
    if (hasStrategyErrors(strategyErrors(value))) {
      setShowErrors(true);
      requestAnimationFrame(() =>
        formRef.current
          ?.querySelector<HTMLElement>("[aria-invalid=true], [data-slot=field-error]")
          ?.scrollIntoView({ block: "center" }),
      );
      return;
    }
    setShowErrors(false);
    setSaving(true);
    const outcome = await save(value);
    setSaving(false);
    toast(
      outcome === "saved" ? { title: "Strategy saved", variant: "success" } : saveFailed(outcome),
    );
  };

  return (
    // Phone: the save bar sits above the tab bar, and the pill above both.
    <div className="flex flex-col gap-8 pb-20 [--bottom-bar:calc(124px+env(safe-area-inset-bottom))] lg:pb-0 lg:[--bottom-bar:0px]">
      <BrandHeader basePath={basePath} brand={brand} current="strategy" />
      <div className="flex max-w-3xl flex-col gap-6">
        <BrandTitle
          title="Strategy"
          badge={ready && value.proposed && <Badge variant="accent">Proposed</Badge>}
          caption={
            ready && value.savedAt && !value.proposed
              ? `Saved ${formatInTimeZone(value.savedAt, timezone, "d MMM")}`
              : undefined
          }
          actions={
            ready &&
            canEdit && (
              // Phone: a bar fixed above the tab bar. Desktop: beside the title.
              <div className="fixed inset-x-0 bottom-[calc(56px+env(safe-area-inset-bottom))] z-30 border-t bg-background px-4 py-3 supports-[backdrop-filter]:bg-background/80 supports-[backdrop-filter]:backdrop-blur-xl lg:static lg:border-0 lg:bg-transparent lg:p-0 lg:backdrop-blur-none">
                <Button className="w-full lg:w-auto" loading={saving} onClick={submit}>
                  Save strategy
                </Button>
              </div>
            )
          }
        />
        {ready && !canEdit && (
          <Banner
            title="You can't change this strategy"
            description="Ask someone who can edit it."
          />
        )}
        {ready && canEdit && value.proposed && (
          <Banner
            title="We proposed this from your brand profile"
            description="Change anything, then save. Nothing is planned until you do."
          />
        )}
        {ready && canEdit && <PillarSuggestionBanner suggestion={suggestion} onRetry={onSuggest} />}
      </div>
      {load === "loading" && <StrategySkeleton />}
      {load === "error" && <StrategyLoadError onRetry={onRetry} />}
      {ready && (
        // Locked while saving, so nothing typed meanwhile is lost when the saved strategy returns.
        <fieldset ref={formRef} disabled={saving || !canEdit} className="max-w-3xl min-w-0">
          <StrategyForm value={value} errors={errors} onChange={onChange} />
        </fieldset>
      )}
      {children}
    </div>
  );
}
