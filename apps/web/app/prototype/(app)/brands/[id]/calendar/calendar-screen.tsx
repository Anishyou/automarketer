"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { formatInTimeZone } from "date-fns-tz";
import { CalendarScreen as Screen, type CalendarItem } from "@/components/brand/calendar-screen";
import type { Post } from "@/components/post/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { useToast } from "@/components/ui/toast";
import type { HeaderBrand } from "../brand-header";

type Show = "planned" | "empty" | "generating" | "failed";

// The calendar on the posts fixture: generating writes one post every 250 ms, moves and retries
// succeed, and the Prototype states pill shows the other states.
export function CalendarScreen({
  brand,
  posts,
  now,
}: {
  brand: HeaderBrand & { timezone: string };
  posts: Post[];
  now: string;
}) {
  const { show: toast } = useToast();
  const router = useRouter();
  const tz = brand.timezone;
  const when = (at: string) => formatInTimeZone(at, tz, "EEE d MMM, HH:mm");
  const initial = React.useMemo(
    () => posts.map((p): CalendarItem => ({ kind: "post", ...p })),
    [posts],
  );

  const [items, setItems] = React.useState(initial);
  // While generating: how many posts are written so far.
  const [written, setWritten] = React.useState<number | null>(null);
  const [failedId, setFailedId] = React.useState<string | null>(null);
  const [retrying, setRetrying] = React.useState(false);

  const total = initial.length || 12;
  const generating = written !== null;
  const state: Show = generating
    ? "generating"
    : failedId
      ? "failed"
      : items.length === 0
        ? "empty"
        : "planned";

  const generate = () => {
    setFailedId(null);
    setItems(initial);
    setWritten(0);
  };
  React.useEffect(() => {
    if (written === null) return;
    if (written < total) {
      const t = setTimeout(() => setWritten(written + 1), 250);
      return () => clearTimeout(t);
    }
    setWritten(null);
    if (initial.length === 0)
      toast({
        variant: "error",
        title: "Couldn't write posts",
        description: "There are no photos to post yet. Add a few, then try again.",
        action: {
          label: "Add photos",
          altText: "Add photos",
          onClick: () => router.push(`/prototype/brands/${brand.id}/assets`),
        },
      });
    else
      toast({
        variant: "success",
        title: "Next 4 weeks planned",
        description: `${initial.length} posts written. The ones marked Needs review wait for you.`,
      });
  }, [written, total, initial, toast, router, brand.id]);

  const retry = (p: CalendarItem) => {
    setRetrying(true);
    setTimeout(() => {
      setRetrying(false);
      setFailedId(null);
      toast({ variant: "success", title: "Post written", description: `Ready for ${when(p.at)}.` });
    }, 1200);
  };

  return (
    <Screen
      brand={brand}
      basePath="/prototype"
      timezone={tz}
      now={now}
      items={items}
      generating={
        generating
          ? {
              title: "Writing posts for the next 4 weeks",
              count: `${written} of ${total}`,
              value: (written / total) * 100,
              label: "Writing posts",
              written,
            }
          : null
      }
      onGenerate={generate}
      onMove={(id, at) => setItems((cur) => cur.map((x) => (x.id === id ? { ...x, at } : x)))}
      failedId={failedId}
      retrying={retrying}
      onRetryPost={retry}
    >
      <PrototypeStates hint="See the calendar with posts planned, with nothing planned, while it writes posts, or with a post it couldn't write.">
        <PrototypeShow
          value={state}
          options={[
            { value: "planned", label: "Posts planned" },
            { value: "empty", label: "Nothing planned" },
            { value: "generating", label: "Generating" },
            { value: "failed", label: "A post couldn't be written" },
          ]}
          onChange={(v) => {
            setItems(v === "empty" ? [] : initial);
            setWritten(v === "generating" ? 0 : null);
            const slot = initial
              .filter((p) => p.at > now && p.kind === "post" && p.status !== "needs_review")
              .sort((a, b) => a.at.localeCompare(b.at))[0];
            setFailedId(v === "failed" && slot ? slot.id : null);
          }}
        />
      </PrototypeStates>
    </Screen>
  );
}
