"use client";

import * as React from "react";
import Link from "next/link";
import { formatInTimeZone, fromZonedTime } from "date-fns-tz";
import { ChevronLeft, ChevronRight, CircleAlert, Plus } from "lucide-react";
import { statusLabel, statusVariant, type Post, type ReviewStatus } from "@/components/post/types";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { FieldDescription } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useToast } from "@/components/ui/toast";
import { DisabledReason } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import {
  AddPostSheet,
  AHEAD,
  needsStrategy,
  refusalCopy,
  type NewSlot,
  type Refusal,
  type SlotEditing,
} from "./add-post-sheet";
import { problemLink } from "./brand-card";
import { BrandHeader, BrandTitle, type HeaderBrand } from "./brand-header";
import { zoneName } from "./calendar-preview";
import { useReturnFocus } from "./return-focus";
import { platform, type CalendarSlot } from "./types";

export type CalendarView = "month" | "week";
export type CalendarLoad = "ready" | "loading" | "error";
// A post (photo, status, caption) or a planned slot (idea, why now) with no photo or status.
export type CalendarItem =
  ({ kind: "post" } & Post) | ({ kind: "slot"; id: string } & CalendarSlot);
// What a generation shows: its line, count and percent. Cards from `written` on, or without it
// every card after today, are skeletons.
export type CalendarGenerating = {
  title: string;
  count: string;
  value: number;
  label: string;
  written?: number;
};

// Days are "yyyy-MM-dd" keys in the brand's timezone; grid maths runs on UTC midnights.
const DAY = 86_400_000;
const keyAt = (ms: number) => new Date(ms).toISOString().slice(0, 10);
const msOf = (key: string) => Date.parse(`${key}T00:00:00Z`);
const monday = (key: string) => msOf(key) - ((new Date(msOf(key)).getUTCDay() + 6) % 7) * DAY;
const dayLabel = (key: string, f: string) => formatInTimeZone(msOf(key), "UTC", f);
const range = (start: number, n: number) =>
  Array.from({ length: n }, (_, i) => keyAt(start + i * DAY));
const monthOf = (key: string, by = 0) => {
  const d = new Date(msOf(key));
  return { y: d.getUTCFullYear(), m: d.getUTCMonth() + by };
};
export const addDays = (key: string, n: number) => keyAt(msOf(key) + n * DAY);

function gridDays(view: CalendarView, anchor: string) {
  if (view === "week") return range(monday(anchor), 7);
  const { y, m } = monthOf(anchor);
  const start = monday(keyAt(Date.UTC(y, m, 1)));
  const end = monday(keyAt(Date.UTC(y, m + 1, 0))) + 7 * DAY;
  return range(start, (end - start) / DAY);
}

function shift(view: CalendarView, anchor: string, by: number) {
  if (view === "week") return keyAt(msOf(anchor) + by * 7 * DAY);
  const { y, m } = monthOf(anchor, by);
  return keyAt(Date.UTC(y, m, 1));
}

const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const chip = "rounded-md bg-background/90 px-1.5 py-0.5 text-[11px] font-semibold";
// What the Sheet says of a slot's post. One waiting for review links to Review, the others to
// their post page.
const postLine: Record<ReviewStatus, string> = {
  draft: "This post is being written.",
  generating: "This post is being written.",
  needs_review: "This post is written.",
  approved: "This post is approved.",
  rejected: "This post was rejected.",
  skipped: "This post was skipped, so it won't go out.",
  scheduled: "This post is scheduled.",
  publishing: "This post is going out now.",
  published: "This post is published.",
  exported: "This post is exported for you to post by hand.",
  failed: "This post couldn't be published.",
};
// The workspace's automatic post writing (FR-E1): the Switch row's value and its change.
export type CalendarAutoWrite = {
  on: boolean;
  heldUntil: string | null; // the brand's posts wait for its photos until then
  canChange: boolean;
  onChange: (on: boolean) => void;
};
const platformsOf = (item: CalendarItem) =>
  item.kind === "post" ? item.platforms : [item.platform];

// The brand calendar (FR-D4, FR-H7). Items, loading and generation come in as props; without
// `onMove` nothing can be moved. An `onMove` that returns a promise shows "Post moved" only once
// it resolves true (its own toasts tell a failure). `canMove` false keeps everything in place.
// `onRange` hears the grid's days as [from, to) on every change.
// `onWritePosts` and `autoWrite` are the real app's Write posts button and Switch row (the
// prototype passes neither). `slotEditing` adds Add post, and New idea and Remove post on a slot
// that can still change (FR-D4); it is left out for a viewer. `children` is the prototype's
// Prototype states pill.
export function CalendarScreen({
  brand,
  basePath,
  timezone: tz,
  now,
  defaultView = "week",
  items,
  planned = items,
  load = "ready",
  gridLoad = "ready",
  onRetry,
  onRange,
  generating,
  onGenerate,
  weeks = 4,
  onWritePosts,
  writing = false,
  autoWrite,
  onMove,
  canMove = true,
  slotEditing,
  failedId = null,
  retrying = false,
  onRetryPost,
  children,
}: {
  brand: HeaderBrand;
  basePath: string;
  timezone: string;
  now: string;
  defaultView?: CalendarView;
  items: CalendarItem[]; // in the grid
  planned?: CalendarItem[]; // everything planned, for the caption and the empty state
  load?: CalendarLoad; // the whole calendar
  gridLoad?: CalendarLoad; // the days shown
  onRetry?: () => void;
  onRange?: (from: string, to: string) => void;
  generating: CalendarGenerating | null;
  onGenerate: () => void;
  weeks?: number; // what onGenerate plans
  onWritePosts?: () => void;
  writing?: boolean; // a Write posts request is running
  autoWrite?: CalendarAutoWrite;
  onMove?: (id: string, at: string) => void | Promise<boolean>;
  canMove?: boolean; // false: the viewer may not move, add or change anything
  slotEditing?: SlotEditing;
  failedId?: string | null; // a post that couldn't be written
  retrying?: boolean;
  onRetryPost?: (item: CalendarItem) => void;
  children?: React.ReactNode;
}) {
  const { show: toast } = useToast();
  const returnFocus = useReturnFocus();
  const when = (at: string, f = "EEE d MMM, HH:mm") => formatInTimeZone(at, tz, f);
  const dayOf = (at: string) => when(at, "yyyy-MM-dd");
  const today = dayOf(now);

  const [view, setView] = React.useState<CalendarView>(defaultView);
  const [anchor, setAnchor] = React.useState(today);
  const [sheetId, setSheetId] = React.useState<string | null>(null);
  const [sheetOpen, setSheetOpen] = React.useState(false);
  const [moveDay, setMoveDay] = React.useState("");
  const [dragId, setDragId] = React.useState<string | null>(null);
  const [over, setOver] = React.useState<string | null>(null);
  const [addOpen, setAddOpen] = React.useState(false);
  const [addDay, setAddDay] = React.useState(today); // set as it opens, so a refetch can't move it
  const [removing, setRemoving] = React.useState<CalendarItem | null>(null);
  const [ideasFor, setIdeasFor] = React.useState<string[]>([]); // slots whose new idea is written
  // How the open slot's New idea ended: its refusal, or null for a new idea.
  const [ideaResult, setIdeaResult] = React.useState<{ id: string; refusal: Refusal | null }>();
  const [changing, setChanging] = React.useState<CalendarItem | null>(null);
  // A post that couldn't be written is brought into view.
  const [shownFailed, setShownFailed] = React.useState(failedId);
  if (failedId !== shownFailed) {
    setShownFailed(failedId);
    const failed = items.find((p) => p.id === failedId);
    if (failed) setAnchor(dayOf(failed.at));
  }

  // Generating from the empty state removes the button that had focus: hand focus to the progress.
  const progressRef = React.useRef<HTMLDivElement>(null);
  const isGenerating = Boolean(generating);
  React.useEffect(() => {
    if (isGenerating && (!document.activeElement || document.activeElement === document.body))
      progressRef.current?.focus();
  }, [isGenerating]);

  // A finished Write posts request gives focus back to its button, when focus was there or fell
  // to the body while the button was disabled.
  const writeRef = React.useRef<HTMLButtonElement>(null);
  const wasWriting = React.useRef(writing);
  React.useEffect(() => {
    const active = document.activeElement;
    if (
      wasWriting.current &&
      !writing &&
      (!active || active === document.body || active === writeRef.current)
    )
      writeRef.current?.focus();
    wasWriting.current = writing;
  }, [writing]);

  const sorted = [...items].sort((a, b) => a.at.localeCompare(b.at));
  const last = [...planned].sort((a, b) => a.at.localeCompare(b.at)).at(-1);
  const empty = load === "ready" && planned.length === 0 && !generating;
  const toReview = planned.filter((p) => p.kind === "post" && p.status === "needs_review").length;

  const days = gridDays(view, anchor);
  const from = days[0];
  const to = addDays(days[days.length - 1], 1);
  React.useEffect(() => onRange?.(from, to), [from, to, onRange]);

  const nowMs = Date.parse(now);
  const lastDay = dayOf(new Date(nowMs + AHEAD).toISOString());
  // A slot with a post moves with its post, in Review; a slot whose time has passed stays.
  const locked = (p: CalendarItem) =>
    p.kind !== "slot" ? null : p.postId ? "written" : Date.parse(p.at) <= nowMs ? "passed" : null;
  const movable = (p: CalendarItem) =>
    Boolean(onMove) &&
    (p.kind === "post" ? p.status !== "published" && p.id !== failedId : !locked(p));
  const slotsBlocked = !canMove
    ? "Ask someone who can edit it."
    : generating
      ? "Wait until the calendar is planned"
      : undefined;
  const blocked = (p: CalendarItem) => (p.kind === "slot" || !canMove ? slotsBlocked : undefined);
  const draggable = (p: CalendarItem) => movable(p) && !blocked(p);
  // The instant on `day` at the item's brand-zone time, while it is from now to a year ahead.
  const targetAt = (p: CalendarItem, day: string) => {
    if (day === dayOf(p.at)) return null;
    const at = fromZonedTime(`${day}T${when(p.at, "HH:mm")}:00`, tz);
    const ms = at.getTime();
    return ms > nowMs && ms - nowMs <= AHEAD ? at.toISOString() : null;
  };

  // After a move, an Undo or a rollback, focus follows the card to its day, the period heading
  // when it is gone. The items may arrive a render after the answer, so focus follows the card
  // until the user clicks or types, or puts focus somewhere else than the body (the card
  // remounting on its day drops it there).
  // An added post's day may still have to load: focus waits on the heading (`added`).
  const focusAfter = React.useRef<{ id: string; fresh: boolean; added?: boolean } | null>(null);
  const [focusTick, setFocusTick] = React.useState(0);
  const cardRefs = React.useRef(new Map<string, HTMLButtonElement>());
  const headingRef = React.useRef<HTMLHeadingElement>(null);
  React.useEffect(() => {
    const f = focusAfter.current;
    if (!f) return;
    const el = cardRefs.current.get(f.id);
    const active = document.activeElement;
    if (el && active === el) return;
    const waiting = f.added && active === headingRef.current;
    if (!f.fresh && active && active !== document.body && !waiting) {
      focusAfter.current = null; // the user went on
      return;
    }
    f.fresh = false;
    if (el) el.focus();
    else if (!items.some((p) => p.id === f.id)) {
      headingRef.current?.focus();
      if (!f.added) focusAfter.current = null;
    }
  }, [focusTick, items]);
  React.useEffect(() => {
    const done = () => (focusAfter.current = null);
    document.addEventListener("pointerdown", done, true);
    document.addEventListener("keydown", done, true);
    return () => {
      document.removeEventListener("pointerdown", done, true);
      document.removeEventListener("keydown", done, true);
    };
  }, []);
  const sent = (id: string, result: void | Promise<boolean>, then?: () => void) => {
    const follow = () => {
      focusAfter.current = { id, fresh: true };
      setFocusTick((n) => n + 1);
    };
    if (!(result instanceof Promise)) {
      then?.();
      return follow();
    }
    void result.then((ok) => {
      if (ok) then?.();
      follow();
    });
  };

  const moveTo = (id: string, day: string) => {
    const p = items.find((x) => x.id === id);
    const at = p && draggable(p) ? targetAt(p, day) : null;
    if (!p || !at) return;
    const was = p.at;
    setMoveDay(day);
    sent(id, onMove!(id, at), () =>
      toast({
        title: "Post moved",
        description:
          p.kind === "slot" ? `It's now planned for ${when(at)}.` : `It now goes out ${when(at)}.`,
        action: {
          label: "Undo",
          altText: "Undo",
          onClick: () => {
            setMoveDay(dayOf(was));
            sent(id, onMove!(id, was));
          },
        },
      }),
    );
  };

  const open = (p: CalendarItem) => {
    returnFocus.remember();
    setSheetId(p.id);
    setMoveDay(dayOf(p.at));
    setIdeaResult(undefined);
    setSheetOpen(true);
  };
  const listed = items.find((p) => p.id === sheetId);
  // A slot that went while it was changing stays in the Sheet while it closes.
  const sheetItem = listed ?? (changing?.id === sheetId ? changing : undefined);

  const sheetPost = sheetItem?.kind === "slot" ? sheetItem.postId : null;
  const postStatus = (sheetItem?.kind === "slot" && sheetItem.postStatus) || "needs_review";

  // What is open and listed when an answer arrives, which may be long after the press.
  const live = React.useRef({ items, addOpen, sheet: null as string | null });
  React.useEffect(() => {
    live.current = { items, addOpen, sheet: sheetOpen ? sheetId : null };
  });
  const addFocus = useReturnFocus();
  const add = async (slot: NewSlot) => {
    const answer = await slotEditing!.onAdd(slot);
    const wasOpen = live.current.addOpen;
    if (answer.ok) {
      const id = answer.value;
      if (wasOpen) {
        setAddOpen(false);
        setAnchor(dayOf(slot.at));
        focusAfter.current = { id, fresh: true, added: true };
        setFocusTick((n) => n + 1);
      }
      toast({
        variant: "success",
        title: "Post added",
        description: `It's planned for ${when(slot.at)}.`,
        action: { label: "Undo", altText: "Undo", onClick: () => sent(id, takeOut(id)) },
      });
    } else if (!wasOpen) toast({ variant: "error", ...refusalCopy("add", answer) });
    return answer;
  };

  const gone = React.useRef(new Set<string>()); // removed here: a late new idea says nothing
  const takeOut = async (id: string) => {
    const answer = await slotEditing!.onRemove(id);
    if (answer.ok) gone.current.add(id);
    else toast({ variant: "error", ...refusalCopy("remove", answer) });
    return answer.ok;
  };
  const remove = (p: CalendarItem) => {
    setRemoving(p);
    setChanging(p);
    const done = takeOut(p.id).then((ok) => {
      setRemoving((cur) => (cur === p ? null : cur));
      // Close first, as a move does: the modal sheet would cover the toast.
      if (live.current.sheet === p.id) setSheetOpen(false);
      return ok;
    });
    sent(p.id, done, () =>
      toast({
        title: "Post removed",
        description: `Nothing goes out on ${platformsOf(p)
          .map((id) => platform(id).short)
          .join(" and ")} ${when(p.at)}.`,
      }),
    );
  };

  const newIdea = async (p: CalendarItem) => {
    setChanging(p);
    setIdeaResult(undefined);
    setIdeasFor((cur) => [...cur, p.id]);
    const answer = await slotEditing!.onNewIdea(p.id);
    setIdeasFor((cur) => cur.filter((id) => id !== p.id));
    if (gone.current.has(p.id)) return;
    const refusal = answer.ok ? null : answer;
    // The Sheet tells it, unless it closed meanwhile or its slot has gone.
    if (live.current.sheet === p.id) {
      if (refusal?.code !== "calendar_slot_not_found") return setIdeaResult({ id: p.id, refusal });
      setSheetOpen(false);
      sent(p.id, undefined);
    }
    if (refusal) return toast({ variant: "error", ...refusalCopy("idea", refusal) });
    const at = live.current.items.find((x) => x.id === p.id)?.at ?? p.at;
    toast({ variant: "success", title: "New idea ready", description: `For ${when(at)}.` });
  };
  // New idea is disabled while it runs, so the Sheet holds focus; it goes back to the button if
  // that is still there.
  const sheetRef = React.useRef<HTMLDivElement>(null);
  const ideaRef = React.useRef<HTMLButtonElement>(null);
  const removeRef = React.useRef<HTMLButtonElement>(null);
  const ideaBusy = sheetOpen && ideasFor.includes(sheetId ?? "");
  const wasIdeaBusy = React.useRef(false);
  React.useEffect(() => {
    const active = document.activeElement;
    if (
      wasIdeaBusy.current &&
      !ideaBusy &&
      (!active ||
        [document.body, ideaRef.current, sheetRef.current].includes(active as HTMLElement))
    )
      (ideaRef.current ?? sheetRef.current)?.focus();
    wasIdeaBusy.current = ideaBusy;
  }, [ideaBusy]);

  const period =
    view === "month"
      ? dayLabel(anchor, "MMMM yyyy")
      : `${dayLabel(days[0], "d MMM")} to ${dayLabel(days[6], "d MMM yyyy")}`;
  const unit = view === "month" ? "month" : "week";
  // Add post opens on the shown period's first empty day from tomorrow on, or else its first day.
  const shownFrom = view === "month" ? `${anchor.slice(0, 7)}-01` : from;
  const tomorrow = addDays(today, 1);
  const firstDay = shownFrom < tomorrow ? tomorrow : shownFrom > lastDay ? lastDay : shownFrom;
  const taken = new Set(items.map((p) => dayOf(p.at)));
  const emptyDay = days.find((k) => k >= firstDay && k <= lastDay && !taken.has(k)) ?? firstDay;

  const drop = (k: string) => ({
    onDragOver: (e: React.DragEvent) => {
      const p = items.find((x) => x.id === dragId);
      if (!p || !targetAt(p, k)) return;
      e.preventDefault();
      setOver(k);
    },
    onDragLeave: () => setOver((o) => (o === k ? null : o)),
    onDrop: (e: React.DragEvent) => {
      e.preventDefault();
      const id = e.dataTransfer?.getData("text/plain") || dragId;
      if (id) moveTo(id, k);
      setOver(null);
      setDragId(null);
    },
  });

  const card = (p: CalendarItem, size: CalendarView) => {
    const i = sorted.indexOf(p);
    const aspect = size === "week" ? "aspect-[4/5]" : "aspect-square lg:aspect-[4/3]";
    const pending =
      generating?.written === undefined ? dayOf(p.at) > today : i >= generating.written;
    if (generating && pending)
      return <Skeleton key={p.id} className={cn("w-full rounded-lg", aspect)} />;
    const failed = p.id === failedId;
    const text = size === "week" ? "flex" : "hidden lg:flex";
    const where = platformsOf(p)
      .map((id) => platform(id).short)
      .join(" and ");
    const status =
      p.kind === "slot" ? null : failed ? "Couldn't write this post" : statusLabel[p.status];
    const lock = locked(p);
    const ideaComing = ideasFor.includes(p.id);
    const time = (
      <span
        className={cn(
          chip,
          "hidden tabular-nums lg:inline",
          p.kind === "post" && "absolute bottom-1 left-1",
        )}
      >
        {when(p.at, "HH:mm")}
      </span>
    );
    const icons = (
      <span
        className={cn(
          chip,
          "hidden gap-1 px-1 lg:flex",
          p.kind === "post" && "absolute top-1 right-1",
        )}
      >
        {platformsOf(p).map((id) => {
          const P = platform(id).Icon;
          return <P key={id} className="size-3.5" aria-hidden />;
        })}
      </span>
    );
    return (
      <button
        key={p.id}
        ref={(el) => {
          if (el) cardRefs.current.set(p.id, el);
          else cardRefs.current.delete(p.id);
        }}
        type="button"
        draggable={draggable(p)}
        onDragStart={(e) => {
          if (!draggable(p)) return;
          e.dataTransfer?.setData("text/plain", p.id);
          if (e.dataTransfer) e.dataTransfer.effectAllowed = "move";
          setDragId(p.id);
        }}
        onDragEnd={() => {
          setDragId(null);
          setOver(null);
        }}
        onClick={() => open(p)}
        aria-label={[
          when(p.at),
          where,
          status,
          p.pillar,
          lock && (lock === "written" ? "post written" : "time passed"),
          ideaComing && "writing a new idea",
        ]
          .filter(Boolean)
          .join(", ")}
        className={cn(
          "flex w-full min-w-0 flex-col gap-1.5 rounded-lg text-left transition-opacity",
          draggable(p) && "cursor-grab active:cursor-grabbing",
          dragId === p.id && "opacity-40",
        )}
      >
        <span className={cn("relative block w-full overflow-hidden rounded-lg bg-muted", aspect)}>
          {p.kind === "slot" ? (
            // No photo yet: the planned idea, as plain text.
            <span className="flex size-full flex-col gap-1 p-1.5 lg:p-2">
              <span className="flex items-center justify-between gap-1">
                {time}
                {icons}
              </span>
              <span
                className={cn(
                  "line-clamp-4 text-caption text-pretty break-words",
                  ideaComing && "text-muted-foreground",
                )}
              >
                {ideaComing ? "Writing a new idea" : p.idea}
              </span>
            </span>
          ) : (
            <>
              {failed ? (
                <span className="grid size-full place-items-center rounded-lg border border-dashed border-destructive bg-background text-destructive">
                  <CircleAlert className="size-5" aria-hidden />
                </span>
              ) : (
                // eslint-disable-next-line @next/next/no-img-element -- a local fixture image
                <img src={p.photo.src} alt="" className="size-full object-cover" />
              )}
              {(p.status === "needs_review" || p.status === "failed") && !failed && (
                <span
                  className={cn(
                    "absolute inset-0 rounded-lg ring-2 ring-inset",
                    p.status === "needs_review" ? "ring-primary" : "ring-destructive",
                  )}
                />
              )}
              {time}
              {!failed && icons}
            </>
          )}
        </span>
        {(p.kind === "post" || size === "week") && (
          <span className={cn(text, "min-w-0 flex-col items-start gap-1")}>
            {p.kind === "post" && (
              <Badge variant={failed ? "danger" : statusVariant[p.status]}>
                {failed ? "Couldn't write" : statusLabel[p.status]}
              </Badge>
            )}
            {size === "week" && (
              <span className="truncate text-caption text-muted-foreground">
                <span className="tabular-nums lg:hidden">{when(p.at, "HH:mm")}, </span>
                {p.pillar}
              </span>
            )}
          </span>
        )}
      </button>
    );
  };

  const dateChip = (k: string, f: string, muted = false) => (
    <time
      dateTime={k}
      className={cn(
        "w-max rounded-full px-1.5 text-caption tabular-nums",
        muted && "text-muted-foreground",
        k === today && "bg-foreground font-semibold text-background",
      )}
    >
      {dayLabel(k, f)}
    </time>
  );
  // While the days load, each one holds a skeleton card.
  const cards = (k: string, size: CalendarView) =>
    gridLoad === "loading"
      ? [
          <Skeleton
            key="loading"
            className={cn(
              "w-full rounded-lg",
              size === "week" ? "aspect-[4/5]" : "aspect-square lg:aspect-[4/3]",
            )}
          />,
        ]
      : sorted.filter((p) => dayOf(p.at) === k).map((p) => card(p, size));
  const loadError = (
    <Banner
      variant="danger"
      title="Couldn't load the calendar"
      description="Check your connection and try again."
      action={
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Try again
        </Button>
      }
    />
  );

  const views = (
    <TabsList aria-label="View">
      <TabsTrigger value="month">Month</TabsTrigger>
      <TabsTrigger value="week">Week</TabsTrigger>
    </TabsList>
  );

  return (
    <div data-toasts="top" className="flex flex-col gap-8">
      <BrandHeader basePath={basePath} brand={brand} current="calendar" />
      <BrandTitle
        title="Calendar"
        caption={
          load !== "ready" ? undefined : !last ? (
            "Nothing planned"
          ) : (
            <>
              {`${planned.length} posts planned to ${when(last.at, "d MMM")}. `}
              {toReview > 0 && (
                <Link href={`${basePath}/review`} className={cn(problemLink, "font-semibold")}>
                  {`${toReview} to review`}
                </Link>
              )}
            </>
          )
        }
        actions={
          load === "ready" &&
          !empty && (
            <>
              {onWritePosts && (
                <DisabledReason
                  reason={generating ? "Wait until the calendar is planned" : undefined}
                >
                  <Button
                    ref={writeRef}
                    variant="secondary"
                    onClick={onWritePosts}
                    loading={writing}
                    disabled={Boolean(generating)}
                  >
                    Write posts
                  </Button>
                </DisabledReason>
              )}
              <Button onClick={onGenerate} loading={Boolean(generating)}>
                {`Generate the next ${weeks} weeks`}
              </Button>
            </>
          )
        }
      />

      {autoWrite && load === "ready" && !empty && (
        <div className="flex max-w-xl flex-col gap-2">
          <div className="flex min-h-11 items-center gap-3">
            <DisabledReason
              reason={autoWrite.canChange ? undefined : "Ask an owner or admin to change this"}
            >
              <Switch
                id="auto-write"
                checked={autoWrite.on}
                disabled={!autoWrite.canChange}
                aria-describedby="auto-write-help"
                onCheckedChange={autoWrite.onChange}
              />
            </DisabledReason>
            {/* The DisabledReason span breaks the Label's peer-disabled dimming, so it dims here. */}
            <Label
              htmlFor="auto-write"
              className={cn("text-body font-normal", !autoWrite.canChange && "opacity-50")}
            >
              Write posts automatically
            </Label>
          </div>
          <FieldDescription id="auto-write-help">
            We write each post 8 days before it goes out, for every brand in this workspace. Nothing
            is posted until you approve it.
          </FieldDescription>
          {autoWrite.on && autoWrite.heldUntil && Date.parse(autoWrite.heldUntil) > nowMs && (
            <p className="text-caption">
              {`We're waiting for photos before we write this brand's posts, until ${when(autoWrite.heldUntil)} at the latest. Use Write posts to write them now.`}
            </p>
          )}
        </div>
      )}

      {generating && (
        <div
          ref={progressRef}
          tabIndex={-1}
          className="flex flex-col gap-2 rounded-xl bg-card p-3 focus:outline-none"
        >
          <div role="status" className="flex items-center justify-between gap-3 text-caption">
            <span className="font-medium">{generating.title}</span>
            <span className="tabular-nums">{generating.count}</span>
          </div>
          <Progress value={generating.value} aria-label={generating.label} />
        </div>
      )}

      {load === "error" ? (
        loadError
      ) : load === "loading" ? (
        <div aria-busy="true" className="flex flex-col gap-4">
          <span className="sr-only">Loading</span>
          <Skeleton className="h-11 w-full max-w-md rounded-lg" />
          <Skeleton className="h-96 w-full rounded-2xl" />
        </div>
      ) : empty ? (
        <div className="flex flex-col items-start gap-4 rounded-2xl border p-8 lg:p-12">
          {/* The heading that takes focus when the last post is removed. */}
          <h2 ref={headingRef} tabIndex={-1} className="text-title focus:outline-none">
            Nothing planned yet
          </h2>
          <p className="max-w-prose text-body text-muted-foreground">
            {`We write ${weeks} weeks of posts from your strategy. Nothing goes out until you approve it.`}
          </p>
          <Button onClick={onGenerate}>{`Generate the next ${weeks} weeks`}</Button>
        </div>
      ) : (
        <Tabs value={view} onValueChange={(v) => setView(v as CalendarView)} className="gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-1">
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Previous ${unit}`}
                onClick={() => setAnchor(shift(view, anchor, -1))}
              >
                <ChevronLeft aria-hidden />
              </Button>
              <h2
                ref={headingRef}
                tabIndex={-1}
                className="min-w-36 text-center text-headline tabular-nums focus:outline-none"
                aria-live="polite"
              >
                {period}
              </h2>
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Next ${unit}`}
                onClick={() => setAnchor(shift(view, anchor, 1))}
              >
                <ChevronRight aria-hidden />
              </Button>
              <Button
                variant="secondary"
                size="sm"
                className="ml-2"
                onClick={() => setAnchor(today)}
              >
                Today
              </Button>
            </div>
            {slotEditing?.strategy ? (
              <div className="flex items-center justify-between gap-3 max-sm:w-full">
                {views}
                <DisabledReason reason={slotsBlocked}>
                  <Button
                    variant="secondary"
                    disabled={Boolean(slotsBlocked)}
                    onClick={() => {
                      addFocus.remember();
                      setAddDay(emptyDay);
                      setAddOpen(true);
                    }}
                  >
                    <Plus aria-hidden />
                    Add post
                  </Button>
                </DisabledReason>
              </div>
            ) : (
              views
            )}
          </div>
          <p className="-mt-1 text-caption text-muted-foreground">
            {onMove ? (
              <>
                <span className="hidden lg:inline">
                  Drag a post to another day to move it, or open it to see more.
                </span>
                <span className="lg:hidden">Open a post to see it or move it.</span>
              </>
            ) : (
              "Open a post to see its idea."
            )}
          </p>

          <TabsContent value="month">
            {gridLoad === "error" ? (
              loadError
            ) : (
              <div className="overflow-hidden rounded-2xl border">
                <div aria-hidden className="grid grid-cols-7 bg-card text-caption font-medium">
                  {weekdays.map((d) => (
                    <span key={d} className="px-1 py-2 text-center lg:px-2 lg:text-left">
                      <span className="lg:hidden">{d[0]}</span>
                      <span className="hidden lg:inline">{d}</span>
                    </span>
                  ))}
                </div>
                <ol
                  aria-label={period}
                  aria-busy={gridLoad === "loading" || undefined}
                  className="grid grid-cols-7 gap-px border-t bg-border"
                >
                  {days.map((k) => (
                    <li
                      key={k}
                      {...drop(k)}
                      className={cn(
                        "flex min-h-16 min-w-0 flex-col gap-1 bg-background p-1 transition-colors lg:min-h-24 lg:p-1.5",
                        monthOf(k).m !== monthOf(anchor).m && "bg-card",
                        over === k && "bg-primary-subtle",
                      )}
                    >
                      {dateChip(k, "d", monthOf(k).m !== monthOf(anchor).m)}
                      {cards(k, "month")}
                    </li>
                  ))}
                </ol>
              </div>
            )}
          </TabsContent>

          <TabsContent value="week">
            {gridLoad === "error" ? (
              loadError
            ) : (
              <ol
                aria-label={period}
                aria-busy={gridLoad === "loading" || undefined}
                className="grid gap-px overflow-hidden rounded-2xl border bg-border lg:grid-cols-7"
              >
                {days.map((k) => {
                  const list = cards(k, "week");
                  return (
                    <li
                      key={k}
                      {...drop(k)}
                      className={cn(
                        "flex min-w-0 flex-col gap-2 bg-background p-3 transition-colors lg:min-h-80 lg:p-2",
                        over === k && "bg-primary-subtle",
                      )}
                    >
                      {dateChip(k, "EEE d")}
                      {list.length > 0 ? (
                        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-1">
                          {list}
                        </div>
                      ) : (
                        <span className="px-1.5 text-caption text-muted-foreground lg:hidden">
                          Nothing planned
                        </span>
                      )}
                    </li>
                  );
                })}
              </ol>
            )}
          </TabsContent>
        </Tabs>
      )}

      {slotEditing?.strategy && (
        <AddPostSheet
          open={addOpen}
          onOpenChange={setAddOpen}
          // After an add, focus is on its way to the new card.
          onCloseAutoFocus={(e) =>
            focusAfter.current ? e.preventDefault() : addFocus.onCloseAutoFocus(e)
          }
          strategy={slotEditing.strategy}
          strategyHref={`${basePath}/brands/${brand.id}/strategy`}
          onAdd={add}
          day={addDay}
          today={today}
          lastDay={lastDay}
          now={nowMs}
          tz={tz}
        />
      )}

      <Sheet open={sheetOpen && Boolean(listed)} onOpenChange={setSheetOpen}>
        <SheetContent
          ref={sheetRef}
          aria-describedby={undefined}
          onCloseAutoFocus={returnFocus.onCloseAutoFocus}
        >
          {sheetItem && (
            <>
              <SheetHeader>
                <SheetTitle>{when(sheetItem.at)}</SheetTitle>
              </SheetHeader>
              {sheetItem.id === failedId ? (
                <div className="flex flex-col gap-4">
                  <Banner
                    variant="danger"
                    title="Couldn't write this post"
                    description="The image service didn't answer. Try again, or choose a photo yourself."
                  />
                  <div className="flex flex-wrap gap-2">
                    <Button loading={retrying} onClick={() => onRetryPost?.(sheetItem)}>
                      Try again
                    </Button>
                    <Button variant="secondary" asChild>
                      <Link href={`${basePath}/brands/${brand.id}/assets`}>Choose a photo</Link>
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="flex flex-col gap-4">
                  {sheetItem.kind === "post" ? (
                    <>
                      {/* eslint-disable-next-line @next/next/no-img-element -- a local fixture image */}
                      <img
                        src={sheetItem.photo.src}
                        alt={sheetItem.photo.alt}
                        className="aspect-[4/5] max-h-80 w-full rounded-xl bg-muted object-cover"
                      />
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant={statusVariant[sheetItem.status]}>
                          {statusLabel[sheetItem.status]}
                        </Badge>
                        <span className="text-caption text-muted-foreground">
                          {`${sheetItem.pillar}, ${sheetItem.format.toLowerCase()}`}
                        </span>
                      </div>
                      <p className="text-body text-pretty">{sheetItem.caption}</p>
                    </>
                  ) : (
                    <>
                      <p className="text-body font-medium text-pretty break-words">
                        {sheetItem.idea}
                      </p>
                      <span className="text-caption text-muted-foreground">
                        {`${sheetItem.pillar}, ${sheetItem.format.toLowerCase()}`}
                      </span>
                      {sheetItem.whyNow && (
                        <p className="text-body text-pretty break-words">{`Why now: ${sheetItem.whyNow}`}</p>
                      )}
                      {slotEditing && !locked(sheetItem) && (
                        <div className="flex flex-col items-start gap-2">
                          <DisabledReason reason={slotsBlocked}>
                            <Button
                              ref={ideaRef}
                              variant="secondary"
                              loading={ideaBusy}
                              disabled={Boolean(slotsBlocked) || removing?.id === sheetItem.id}
                              aria-describedby="new-idea-help"
                              onClick={() => void newIdea(sheetItem)}
                            >
                              New idea
                            </Button>
                          </DisabledReason>
                          <FieldDescription id="new-idea-help" role="status">
                            {ideaBusy
                              ? "Writing a new idea. You can close this while we do."
                              : ideaResult?.id === sheetItem.id && !ideaResult.refusal
                                ? "New idea ready."
                                : "Replaces the idea above with a new one."}
                          </FieldDescription>
                        </div>
                      )}
                      {ideaResult?.id === sheetItem.id && ideaResult.refusal && (
                        <Banner
                          variant="danger"
                          {...refusalCopy("idea", ideaResult.refusal)}
                          action={
                            needsStrategy(ideaResult.refusal) && (
                              <Button variant="secondary" size="sm" asChild>
                                <Link href={`${basePath}/brands/${brand.id}/strategy`}>
                                  Go to strategy
                                </Link>
                              </Button>
                            )
                          }
                        />
                      )}
                    </>
                  )}
                  <dl className="grid gap-2">
                    <div className="rounded-xl bg-card p-3">
                      <dt className="text-caption text-muted-foreground">When</dt>
                      <dd className="font-semibold">
                        {/* A slot names its zone: the brand's may not be the viewer's (FR-H7). */}
                        {sheetItem.kind === "slot"
                          ? `${when(sheetItem.at)} ${zoneName(tz)}`
                          : when(sheetItem.at)}
                      </dd>
                    </div>
                    <div className="rounded-xl bg-card p-3">
                      <dt className="text-caption text-muted-foreground">Where</dt>
                      <dd className="flex flex-wrap items-center gap-x-3 font-semibold">
                        {platformsOf(sheetItem).map((id) => {
                          const P = platform(id);
                          return (
                            <span key={id} className="inline-flex items-center gap-1">
                              <P.Icon className="size-4 text-muted-foreground" aria-hidden />
                              {P.short}
                            </span>
                          );
                        })}
                      </dd>
                    </div>
                  </dl>
                  {locked(sheetItem) === "written" ? (
                    <div className="flex flex-col items-start gap-2">
                      <p className="text-body text-muted-foreground">{postLine[postStatus]}</p>
                      <Button variant="secondary" asChild>
                        {postStatus === "needs_review" ? (
                          <Link href={`${basePath}/review`}>Change its time in Review</Link>
                        ) : (
                          <Link href={`${basePath}/posts/${sheetPost}`}>Open post</Link>
                        )}
                      </Button>
                    </div>
                  ) : locked(sheetItem) === "passed" ? (
                    <p className="text-body text-muted-foreground">This time has passed.</p>
                  ) : (
                    movable(sheetItem) && (
                      <form
                        className="flex flex-col gap-2"
                        onSubmit={(e) => {
                          e.preventDefault();
                          // Close first: the modal sheet would block the toast's Undo.
                          setSheetOpen(false);
                          moveTo(sheetItem.id, moveDay);
                        }}
                      >
                        {/* The field comes after the Label, so peer-disabled can't dim it. */}
                        <Label
                          htmlFor="move-day"
                          className={cn(blocked(sheetItem) && "opacity-50")}
                        >
                          Move to another day
                        </Label>
                        <div className="flex gap-2">
                          <Input
                            id="move-day"
                            type="date"
                            min={today}
                            max={lastDay}
                            value={moveDay}
                            disabled={Boolean(blocked(sheetItem))}
                            onChange={(e) => setMoveDay(e.target.value)}
                          />
                          <DisabledReason reason={blocked(sheetItem)}>
                            <Button
                              type="submit"
                              variant="secondary"
                              disabled={
                                Boolean(blocked(sheetItem)) ||
                                !moveDay ||
                                !targetAt(sheetItem, moveDay)
                              }
                            >
                              Move post
                            </Button>
                          </DisabledReason>
                        </div>
                      </form>
                    )
                  )}
                  {slotEditing && sheetItem.kind === "slot" && !locked(sheetItem) && (
                    <AlertDialog>
                      <DisabledReason reason={slotsBlocked}>
                        <AlertDialogTrigger asChild>
                          <Button
                            ref={removeRef}
                            variant="destructive"
                            className="w-fit"
                            loading={removing?.id === sheetItem.id}
                            disabled={Boolean(slotsBlocked)}
                          >
                            Remove post
                          </Button>
                        </AlertDialogTrigger>
                      </DisabledReason>
                      <AlertDialogContent
                        // The trigger is disabled while the removal runs: the Sheet holds focus.
                        onCloseAutoFocus={(e) => {
                          e.preventDefault();
                          if (live.current.sheet !== sheetItem.id) return;
                          const button = removeRef.current;
                          (button && !button.disabled ? button : sheetRef.current)?.focus();
                        }}
                      >
                        <AlertDialogHeader>
                          <AlertDialogTitle>Remove this post?</AlertDialogTitle>
                          <AlertDialogDescription>
                            Its idea leaves the calendar. You can&apos;t undo this.
                          </AlertDialogDescription>
                        </AlertDialogHeader>
                        <AlertDialogFooter>
                          <AlertDialogCancel>Cancel</AlertDialogCancel>
                          <AlertDialogAction
                            variant="destructive"
                            onClick={() => remove(sheetItem)}
                          >
                            Remove post
                          </AlertDialogAction>
                        </AlertDialogFooter>
                      </AlertDialogContent>
                    </AlertDialog>
                  )}
                  {sheetItem.kind === "post" && (
                    <div className="flex flex-wrap gap-2">
                      <Button asChild>
                        <Link href={`${basePath}/posts/${sheetItem.id}`}>Open post</Link>
                      </Button>
                      {sheetItem.status === "needs_review" && (
                        <Button variant="secondary" asChild>
                          <Link href={`${basePath}/review`}>Review</Link>
                        </Button>
                      )}
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </SheetContent>
      </Sheet>

      {children}
    </div>
  );
}
