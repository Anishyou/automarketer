"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { formatInTimeZone } from "date-fns-tz";
import type { Refusal, SlotEditing } from "@/components/brand/add-post-sheet";
import { CalendarScreen as Screen, type CalendarItem } from "@/components/brand/calendar-screen";
import type { CalendarSlot, Strategy } from "@/components/brand/types";
import type { Post } from "@/components/post/types";
import {
  PrototypeShow,
  PrototypeStates,
  PrototypeSwitch,
} from "@/components/prototype/prototype-states";
import { useToast } from "@/components/ui/toast";
import type { HeaderBrand } from "../brand-header";

type Show = "planned" | "ideas" | "empty" | "generating" | "failed";

// How adding, removing and a new idea end, as the API would answer. A refusal that only some of
// them can get leaves the others working.
type Action = "add" | "remove" | "idea";
const ANSWERS: { value: string; label: string; to?: Action[]; refusal?: Omit<Refusal, "ok"> }[] = [
  { value: "works", label: "Work" },
  { value: "slow", label: "Take 10 seconds" },
  {
    value: "failed",
    label: "New idea fails",
    to: ["idea"],
    refusal: { status: 0, code: "failed" },
  },
  {
    value: "skipped",
    label: "New idea is skipped",
    to: ["idea"],
    refusal: { status: 0, code: "skipped" },
  },
  {
    value: "written",
    label: "Post already written",
    to: ["remove", "idea"],
    refusal: { status: 409, code: "slot_has_post" },
  },
  {
    value: "started",
    label: "Time has passed",
    to: ["remove", "idea"],
    refusal: { status: 409, code: "slot_started" },
  },
  {
    value: "gone",
    label: "Post is gone",
    to: ["remove", "idea"],
    refusal: { status: 404, code: "calendar_slot_not_found" },
  },
  {
    value: "unsaved",
    label: "Strategy not saved",
    to: ["add", "idea"],
    refusal: { status: 409, code: "strategy_not_saved" },
  },
  {
    value: "changed",
    label: "Strategy changed",
    to: ["add"],
    refusal: { status: 422, code: "unknown_pillar" },
  },
  { value: "forbidden", label: "Not allowed", refusal: { status: 403, code: "forbidden" } },
  { value: "offline", label: "No connection", refusal: { status: 0 } },
];
const GAP = 2 * 60 * 60 * 1000; // the least time between two slots of one platform
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

// The calendar on the posts fixture: generating writes one post every 250 ms, moves and retries
// succeed, and the Prototype states pill shows the other states. "Ideas, not written yet" keeps
// this week's posts and plans ideas after them, which can be removed or get a new idea (FR-D4).
export function CalendarScreen({
  brand,
  posts,
  ideas,
  strategy,
  now,
}: {
  brand: HeaderBrand & { timezone: string };
  posts: Post[];
  ideas: CalendarSlot[];
  strategy: Strategy | undefined;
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

  const [withIdeas, setWithIdeas] = React.useState(false);
  const [answer, setAnswer] = React.useState("works");
  const [canEdit, setCanEdit] = React.useState(true);
  const added = React.useRef(0);

  // The refusal chosen in the pill, or null, after the time the API or the job would take.
  const respond = async (action: Action, ms: number): Promise<Refusal | null> => {
    const { to, refusal } = ANSWERS.find((a) => a.value === answer)!;
    await wait(answer === "slow" ? 10_000 : ms);
    return refusal && (!to || to.includes(action)) ? { ok: false, ...refusal } : null;
  };
  // What the calendar shows once it is read again after a refusal.
  const reread = (id: string, { code }: Refusal) =>
    setItems((cur) =>
      cur.flatMap((x) =>
        x.id !== id
          ? [x]
          : code === "calendar_slot_not_found"
            ? []
            : code === "slot_has_post" && x.kind === "slot"
              ? [{ ...x, postId: "written", postStatus: "needs_review" }]
              : [x],
      ),
    );
  const slotEditing: SlotEditing | undefined = strategy && {
    strategy,
    onAdd: async (slot) => {
      const refusal = await respond("add", 600);
      if (refusal) return refusal;
      const near = items.some(
        (x) =>
          (x.kind === "post" ? x.platforms : [x.platform]).includes(slot.platform) &&
          Math.abs(Date.parse(x.at) - Date.parse(slot.at)) < GAP,
      );
      if (near) return { ok: false, status: 409, code: "slot_too_close" };
      const id = `added-${++added.current}`;
      setItems((cur) => [...cur, { kind: "slot", id, brandId: brand.id, whyNow: "", ...slot }]);
      return { ok: true, value: id };
    },
    onRemove: async (id) => {
      const refusal = await respond("remove", 600);
      if (refusal) reread(id, refusal);
      else setItems((cur) => cur.filter((x) => x.id !== id));
      return refusal ?? { ok: true, value: null };
    },
    onNewIdea: async (id) => {
      const refusal = await respond("idea", 2500);
      if (refusal) reread(id, refusal);
      else
        setItems((cur) =>
          cur.map((x) => {
            if (x.id !== id || x.kind !== "slot") return x;
            // The next of its pillar's angles.
            const angles = strategy.pillars.find((p) => p.name === x.pillar)!.angles;
            return { ...x, idea: angles[(angles.indexOf(x.idea) + 1) % angles.length] };
          }),
        );
      return refusal ?? { ok: true, value: null };
    },
  };

  const total = initial.length || 12;
  const generating = written !== null;
  const state: Show = generating
    ? "generating"
    : failedId
      ? "failed"
      : items.length === 0
        ? "empty"
        : withIdeas
          ? "ideas"
          : "planned";

  const generate = () => {
    setFailedId(null);
    setWithIdeas(false);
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
      canMove={canEdit}
      slotEditing={canEdit ? slotEditing : undefined}
      failedId={failedId}
      retrying={retrying}
      onRetryPost={retry}
    >
      <PrototypeStates hint="See the calendar in each state, and how adding a post, removing one or asking for a new idea ends.">
        <PrototypeShow
          value={state}
          options={[
            { value: "planned", label: "Posts planned" },
            ...(ideas.length > 0
              ? [{ value: "ideas" as const, label: "Ideas, not written yet" }]
              : []),
            { value: "empty", label: "Nothing planned" },
            { value: "generating", label: "Generating" },
            { value: "failed", label: "A post couldn't be written" },
          ]}
          onChange={(v) => {
            const planned = ideas.map((s): CalendarItem => ({
              kind: "slot",
              id: `idea-${s.at}`,
              ...s,
            }));
            setWithIdeas(v === "ideas");
            setItems(
              v === "empty"
                ? []
                : v === "ideas"
                  ? [...initial.filter((p) => p.at < "2026-10-26"), ...planned]
                  : initial,
            );
            setWritten(v === "generating" ? 0 : null);
            const slot = initial
              .filter((p) => p.at > now && p.kind === "post" && p.status !== "needs_review")
              .sort((a, b) => a.at.localeCompare(b.at))[0];
            setFailedId(v === "failed" && slot ? slot.id : null);
          }}
        />
        {slotEditing && (
          <>
            <PrototypeShow label="Changes" value={answer} options={ANSWERS} onChange={setAnswer} />
            <PrototypeSwitch
              label="View only"
              checked={!canEdit}
              onChange={(on) => setCanEdit(!on)}
            />
          </>
        )}
      </PrototypeStates>
    </Screen>
  );
}
