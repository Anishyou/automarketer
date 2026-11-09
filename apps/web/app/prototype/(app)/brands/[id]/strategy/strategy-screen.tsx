"use client";

import * as React from "react";
import { StrategyScreen as Screen, type StrategyLoad } from "@/components/brand/strategy-screen";
import type { Strategy } from "@/components/brand/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import type { HeaderBrand } from "../brand-header";

const shows: { value: StrategyLoad; label: string }[] = [
  { value: "ready", label: "Ready" },
  { value: "loading", label: "Loading" },
  { value: "error", label: "Load error" },
];

// The strategy screen on a fixture: a save succeeds at once and stamps `now`.
export function StrategyScreen({
  brand,
  strategy: initial,
  now,
}: {
  brand: HeaderBrand;
  strategy: Strategy;
  now: string;
}) {
  const [show, setShow] = React.useState<StrategyLoad>("ready");
  const [strategy, setStrategy] = React.useState(initial);

  return (
    <Screen
      brand={brand}
      basePath="/prototype"
      timezone="Europe/London"
      load={show}
      onRetry={() => setShow("ready")}
      value={strategy}
      onChange={setStrategy}
      save={async (s) => {
        setStrategy({ ...s, proposed: false, savedAt: now });
        return "saved";
      }}
    >
      <PrototypeStates hint="Pick a state to see the strategy while loading or when loading fails.">
        <PrototypeShow value={show} options={shows} onChange={setShow} />
      </PrototypeStates>
    </Screen>
  );
}
