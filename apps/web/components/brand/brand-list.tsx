"use client";

import * as React from "react";
import Link from "next/link";
import { Search } from "lucide-react";
import {
  BrandRow,
  FeedRow,
  SettingUpBrandRow,
  SettingUpFeedRow,
  type BrandCardBrand,
} from "@/components/brand/brand-card";
import { focusHeading } from "@/components/post/post-detail";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

type View = "grid" | "list";
// A brand still setting up (no saved profile yet) is listed without links.
export type ListBrand = BrandCardBrand & { workspaceId: string; settingUp?: boolean };

// More brands than this open as a List.
const GRID_MAX = 12;
const count = (n: number) => `${n} ${n === 1 ? "brand" : "brands"}`;

// The brand list (FR-M1): the Wall of feed rows or the List by workspace, with search and "/".
export function BrandList({
  brands,
  workspaces,
  state,
  onRetry,
  basePath,
  tiles = "posts",
}: {
  brands: ListBrand[];
  workspaces: Record<string, string>;
  state: "ready" | "loading" | "error";
  onRetry: () => void;
  basePath: string;
  tiles?: "posts" | "photos";
}) {
  // Until the user picks a tab, the view follows the count.
  const [picked, setPicked] = React.useState<View | null>(null);
  const view = picked ?? (brands.length > GRID_MAX ? "list" : "grid");
  const [query, setQuery] = React.useState("");
  const search = React.useRef<HTMLInputElement>(null);
  const heading = React.useRef<HTMLHeadingElement>(null);

  const q = query.trim().toLowerCase();
  const matches = brands.filter((b) => b.name.toLowerCase().includes(q));
  const groups = Object.entries(workspaces)
    .map(([id, name]) => ({ id, name, brands: matches.filter((b) => b.workspaceId === id) }))
    .filter((g) => g.brands.length > 0);
  const empty = state === "ready" && brands.length === 0;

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

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <h1 ref={heading} className="text-display">
          Brands
        </h1>
        {!empty && (
          <Button asChild className="w-full lg:w-auto">
            <Link href={`${basePath}/onboarding`}>Add brand</Link>
          </Button>
        )}
      </div>

      {state === "error" && (
        <Banner
          variant="danger"
          title="Couldn't load your brands"
          description="Check your connection and try again."
          action={
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                // The Banner unmounts while the list reloads, so focus waits on the h1.
                focusHeading(heading.current);
                onRetry();
              }}
            >
              Try again
            </Button>
          }
        />
      )}

      {state === "loading" && (
        <div aria-busy="true" className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          <span className="sr-only">Loading</span>
          {Array.from({ length: 3 }, (_, i) => (
            <div key={i} className="flex flex-col overflow-hidden rounded-xl bg-card">
              <Skeleton className="aspect-video rounded-none" />
              <div className="flex flex-col gap-3 p-4">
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
            </div>
          ))}
        </div>
      )}

      {empty && (
        <Card className="items-center gap-6 p-12 text-center lg:p-12">
          <div aria-hidden className="size-16 rounded-lg border-2 border-dashed border-input" />
          <p className="text-body">Add a brand to start planning posts.</p>
          <Button asChild>
            <Link href={`${basePath}/onboarding`}>Add your first brand</Link>
          </Button>
        </Card>
      )}

      {state === "ready" && !empty && (
        <Tabs value={view} onValueChange={(v) => setPicked(v as View)} className="gap-8">
          <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:gap-4">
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
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <div className="flex items-center justify-between gap-4 lg:flex-1">
              <p className="text-caption text-muted-foreground tabular-nums">
                {count(matches.length)}
              </p>
              <TabsList aria-label="View">
                <TabsTrigger value="grid">Wall</TabsTrigger>
                <TabsTrigger value="list">List</TabsTrigger>
              </TabsList>
            </div>
          </div>
          {matches.length === 0 ? (
            <div className="flex flex-col items-start gap-4">
              <p className="text-body">{`No brands match "${query.trim()}".`}</p>
              <Button
                variant="secondary"
                onClick={() => {
                  setQuery("");
                  search.current?.focus();
                }}
              >
                Clear search
              </Button>
            </div>
          ) : (
            <>
              <TabsContent value="grid">
                <ul>
                  {matches.map((b) =>
                    b.settingUp ? (
                      <SettingUpFeedRow
                        key={b.id}
                        brand={b}
                        workspaceName={workspaces[b.workspaceId]}
                      />
                    ) : (
                      <FeedRow
                        key={b.id}
                        brand={b}
                        workspaceName={workspaces[b.workspaceId]}
                        basePath={basePath}
                        tiles={tiles}
                      />
                    ),
                  )}
                </ul>
              </TabsContent>
              <TabsContent value="list" className="flex flex-col gap-8">
                {groups.map((g) => (
                  <section
                    key={g.id}
                    aria-labelledby={`ws-${g.id}`}
                    className="flex flex-col gap-3"
                  >
                    <div className="flex items-baseline gap-3">
                      <h2 id={`ws-${g.id}`} className="text-headline">
                        {g.name}
                      </h2>
                      <span className="text-caption text-muted-foreground tabular-nums">
                        {count(g.brands.length)}
                      </span>
                    </div>
                    <Card className="gap-0 p-0 lg:p-0">
                      <ul className="divide-y">
                        {g.brands.map((b) =>
                          b.settingUp ? (
                            <SettingUpBrandRow key={b.id} brand={b} />
                          ) : (
                            <BrandRow key={b.id} brand={b} basePath={basePath} />
                          ),
                        )}
                      </ul>
                    </Card>
                  </section>
                ))}
              </TabsContent>
            </>
          )}
        </Tabs>
      )}
    </div>
  );
}
