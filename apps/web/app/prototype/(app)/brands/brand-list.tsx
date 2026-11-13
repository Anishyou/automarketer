"use client";

import * as React from "react";
import { BrandList as Screen, type ListBrand } from "@/components/brand/brand-list";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";

type Show = "three" | "none" | "forty" | "loading" | "error";

const shows: { value: Show; label: string }[] = [
  { value: "three", label: "3 brands" },
  { value: "none", label: "No brands" },
  { value: "forty", label: "40 brands" },
  { value: "loading", label: "Loading" },
  { value: "error", label: "Load error" },
];

export function BrandList({
  brands,
  agency,
  workspaces,
}: {
  brands: ListBrand[];
  agency: ListBrand[];
  workspaces: Record<string, string>;
}) {
  const [show, setShow] = React.useState<Show>("three");
  const list = show === "forty" ? agency : show === "three" ? brands : [];
  const state = show === "loading" ? "loading" : show === "error" ? "error" : "ready";

  return (
    <div className="flex flex-col gap-6">
      {/* A new Show remounts the list, so its search and view start over. */}
      <Screen
        key={show}
        brands={list}
        workspaces={workspaces}
        state={state}
        onRetry={() => setShow("three")}
        basePath="/prototype"
      />
      <PrototypeStates hint="Pick a state to see how the list looks with no brands, 40 brands, while loading or when loading fails.">
        <PrototypeShow value={show} options={shows} onChange={setShow} />
      </PrototypeStates>
    </div>
  );
}
