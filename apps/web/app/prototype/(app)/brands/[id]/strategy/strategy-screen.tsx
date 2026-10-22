"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { StrategyForm, hasStrategyErrors, strategyErrors } from "@/components/brand/strategy-form";
import type { Strategy } from "@/components/brand/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { BrandHeader } from "../brand-header";

type Show = "ready" | "loading" | "error";
const shows: { value: Show; label: string }[] = [
  { value: "ready", label: "Ready" },
  { value: "loading", label: "Loading" },
  { value: "error", label: "Load error" },
];

export function StrategyScreen({
  brand,
  strategy: initial,
  now,
}: {
  brand: { id: string; name: string; website: string | null };
  strategy: Strategy;
  now: string;
}) {
  const { show: toast } = useToast();
  const [show, setShow] = React.useState<Show>("ready");
  const [strategy, setStrategy] = React.useState(initial);
  const [showErrors, setShowErrors] = React.useState(false);
  const formRef = React.useRef<HTMLDivElement>(null);
  const errors = showErrors ? strategyErrors(strategy) : {};

  const save = () => {
    if (hasStrategyErrors(strategyErrors(strategy))) {
      setShowErrors(true);
      requestAnimationFrame(() =>
        formRef.current
          ?.querySelector<HTMLElement>("[aria-invalid=true], [data-slot=field-error]")
          ?.scrollIntoView({ block: "center" }),
      );
      return;
    }
    setShowErrors(false);
    setStrategy({ ...strategy, proposed: false, savedAt: now });
    toast({ title: "Strategy saved", variant: "success" });
  };

  const caption = [
    brand.name,
    brand.website ?? "No website",
    strategy.savedAt && !strategy.proposed
      ? `Saved ${formatInTimeZone(strategy.savedAt, "Europe/London", "d MMM")}`
      : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <div className="flex flex-col gap-8 pb-20 lg:pb-0">
      <div className="flex flex-col gap-6">
        <PrototypeStates>
          <PrototypeShow value={show} options={shows} onChange={setShow} />
        </PrototypeStates>
        <BrandHeader
          title="Strategy"
          badge={strategy.proposed && <Badge variant="accent">Proposed</Badge>}
          caption={caption}
          brandId={brand.id}
          current="strategy"
          actions={
            show === "ready" && (
              // Phone: a bar fixed above the tab bar. Desktop: in the header.
              <div className="fixed inset-x-0 bottom-[calc(56px+env(safe-area-inset-bottom))] z-30 border-t bg-background px-4 py-3 supports-[backdrop-filter]:bg-background/80 supports-[backdrop-filter]:backdrop-blur-xl lg:static lg:border-0 lg:bg-transparent lg:p-0 lg:backdrop-blur-none">
                <Button className="w-full lg:w-auto" onClick={save}>
                  Save strategy
                </Button>
              </div>
            )
          }
        />
        {show === "ready" && strategy.proposed && (
          <Banner
            title="We proposed this from your brand profile"
            description="Change anything, then save. Nothing is planned until you do."
          />
        )}
      </div>
      {show === "loading" && (
        <div aria-busy="true" className="flex max-w-3xl flex-col gap-12">
          <span className="sr-only">Loading</span>
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="flex flex-col gap-4">
              <Skeleton className="h-7 w-40" />
              <Skeleton className="h-11 w-full max-w-sm" />
              <Skeleton className="h-4 w-2/3" />
            </div>
          ))}
        </div>
      )}
      {show === "error" && (
        <Banner
          variant="danger"
          title="Couldn't load the strategy"
          description="Check your connection and try again."
          action={
            <Button variant="secondary" size="sm" onClick={() => setShow("ready")}>
              Try again
            </Button>
          }
        />
      )}
      {show === "ready" && (
        <div ref={formRef} className="max-w-3xl">
          <StrategyForm value={strategy} errors={errors} onChange={setStrategy} />
        </div>
      )}
    </div>
  );
}
