"use client";

import * as React from "react";
import Link from "next/link";
import { Search, Store } from "lucide-react";
import { BrandCard, type BrandCardBrand } from "@/components/brand/brand-card";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";

type Show = "three" | "none" | "forty" | "loading" | "error";
type ListBrand = BrandCardBrand & { workspaceId: string };

const PAGE = 24;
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
  const [query, setQuery] = React.useState("");
  const [page, setPage] = React.useState(0);
  const search = React.useRef<HTMLInputElement>(null);
  const grid = React.useRef<HTMLDivElement>(null);

  const list = show === "forty" ? agency : show === "three" ? brands : [];
  const q = query.trim().toLowerCase();
  const matches = list.filter((b) => b.name.toLowerCase().includes(q));
  const shown = matches.slice(page * PAGE, (page + 1) * PAGE);
  const ready = show === "three" || show === "forty";

  // "/" focuses search, unless the user is typing in a field.
  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.key !== "/" || t.closest("input, textarea, [contenteditable=true]")) return;
      e.preventDefault();
      search.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const go = (next: number) => {
    setPage(next);
    // Focus the first card's name once the new page renders.
    requestAnimationFrame(() =>
      grid.current?.querySelector<HTMLElement>("[data-brand-link]")?.focus(),
    );
  };

  return (
    <div className="flex flex-col gap-6">
      <PrototypeStates>
        <PrototypeShow
          value={show}
          options={shows}
          onChange={(v) => {
            setShow(v);
            setQuery("");
            setPage(0);
          }}
        />
      </PrototypeStates>
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <h1 className="text-display">Brands</h1>
        {show !== "none" && (
          <Button asChild className="w-full lg:w-auto">
            <Link href="/prototype/onboarding">Add brand</Link>
          </Button>
        )}
      </div>

      {show === "error" && (
        <Banner
          variant="danger"
          title="Couldn't load your brands"
          description="Check your connection and try again."
          action={
            <Button variant="secondary" size="sm" onClick={() => setShow("three")}>
              Try again
            </Button>
          }
        />
      )}

      {show === "loading" && (
        <div aria-busy="true" className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          <span className="sr-only">Loading</span>
          {Array.from({ length: 6 }, (_, i) => (
            <div key={i} className="flex flex-col gap-3 rounded-lg bg-card p-4">
              <div className="flex items-center gap-3">
                <Skeleton className="size-10" />
                <div className="flex flex-1 flex-col gap-2">
                  <Skeleton className="h-5 w-2/3" />
                  <Skeleton className="h-4 w-1/2" />
                </div>
              </div>
              <Skeleton className="h-4 w-3/4" />
              <Skeleton className="h-4 w-1/2" />
              <Skeleton className="h-4 w-2/3" />
            </div>
          ))}
        </div>
      )}

      {show === "none" && (
        <div className="flex flex-col items-center gap-4 py-16 text-center">
          <Store className="size-8 text-muted-foreground" aria-hidden />
          <p className="text-body">Add a brand to start planning posts.</p>
          <Button asChild>
            <Link href="/prototype/onboarding">Add your first brand</Link>
          </Button>
        </div>
      )}

      {ready && (
        <>
          <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:gap-4">
            <div className="relative w-full lg:max-w-sm">
              <Search
                className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
                aria-hidden
              />
              <Input
                ref={search}
                aria-label="Search brands"
                placeholder="Search brands"
                className="pl-10"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setPage(0);
                }}
              />
            </div>
            <p className="text-caption text-muted-foreground">
              {`${matches.length} ${matches.length === 1 ? "brand" : "brands"}`}
            </p>
          </div>
          {matches.length === 0 ? (
            <div className="flex flex-col items-start gap-4">
              <p className="text-body">{`No brands match "${query.trim()}".`}</p>
              <Button variant="secondary" onClick={() => setQuery("")}>
                Clear search
              </Button>
            </div>
          ) : (
            <div ref={grid} className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              {shown.map((b) => (
                <BrandCard
                  key={b.id}
                  brand={b}
                  workspaceName={workspaces[b.workspaceId]}
                  basePath="/prototype"
                />
              ))}
            </div>
          )}
          {matches.length > PAGE && (
            <div className="flex items-center justify-between gap-4 lg:justify-center">
              <Button variant="secondary" disabled={page === 0} onClick={() => go(page - 1)}>
                Previous
              </Button>
              <span className="text-caption text-muted-foreground tabular-nums">
                {`${page * PAGE + 1}–${Math.min((page + 1) * PAGE, matches.length)} of ${matches.length}`}
              </span>
              <Button
                variant="secondary"
                disabled={(page + 1) * PAGE >= matches.length}
                onClick={() => go(page + 1)}
              >
                Next
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
