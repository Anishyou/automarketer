"use client";

import * as React from "react";
import type { HeaderBrand } from "@/components/brand/brand-header";
import { LearningsScreen } from "@/components/insights/learnings-screen";
import type { BrandLearnings, Learning } from "@/components/insights/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";

type Show = "learnings" | "empty";
const shows: { value: Show; label: string }[] = [
  { value: "learnings", label: "With learnings" },
  { value: "empty", label: "No learnings yet" },
];
const none: BrandLearnings = {
  brandId: "",
  updatedAt: null,
  nextUpdate: "2026-10-26T06:00:00Z",
  current: [],
  history: [],
};

export function PrototypeLearnings({
  brand,
  timezone,
  data,
  now,
}: {
  brand: HeaderBrand;
  timezone: string;
  data: BrandLearnings | null;
  now: string;
}) {
  const [show, setShow] = React.useState<Show>("learnings");
  const [shown, setShown] = React.useState(data ?? none);
  return (
    <>
      <LearningsScreen
        basePath="/prototype"
        brand={brand}
        timezone={timezone}
        data={show === "empty" ? none : shown}
        canEdit
        onChange={async (id, patch) => {
          const current = shown.current.map((l): Learning =>
            l.id === id ? { ...l, ...patch } : l,
          );
          setShown({ ...shown, current });
          return true;
        }}
        onRemove={async (id) => {
          const gone = shown.current.find((l) => l.id === id)!;
          setShown({
            ...shown,
            current: shown.current.filter((l) => l.id !== id),
            history: [
              { id, text: gone.text, from: gone.since, to: now, why: "Removed by you." },
              ...shown.history,
            ],
          });
          return true;
        }}
      />
      <PrototypeStates hint="See the learnings, or the page before the first weekly update.">
        <PrototypeShow value={show} options={shows} onChange={setShow} />
      </PrototypeStates>
    </>
  );
}
