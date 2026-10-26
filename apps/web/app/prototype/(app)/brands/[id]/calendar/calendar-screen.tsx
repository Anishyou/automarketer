"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { formatInTimeZone, fromZonedTime } from "date-fns-tz";
import { ChevronLeft, ChevronRight, CircleAlert } from "lucide-react";
import { useReturnFocus } from "@/app/prototype/return-focus";
import { problemLink } from "@/components/brand/brand-card";
import { platform } from "@/components/brand/types";
import { statusLabel, statusVariant, type Post } from "@/components/post/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";
import { BrandHeader, BrandTitle, type HeaderBrand } from "../brand-header";

type View = "month" | "week";
type Show = "planned" | "empty" | "generating" | "failed";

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

function gridDays(view: View, anchor: string) {
  if (view === "week") return range(monday(anchor), 7);
  const { y, m } = monthOf(anchor);
  const start = monday(keyAt(Date.UTC(y, m, 1)));
  const end = monday(keyAt(Date.UTC(y, m + 1, 0))) + 7 * DAY;
  return range(start, (end - start) / DAY);
}

function shift(view: View, anchor: string, by: number) {
  if (view === "week") return keyAt(msOf(anchor) + by * 7 * DAY);
  const { y, m } = monthOf(anchor, by);
  return keyAt(Date.UTC(y, m, 1));
}

const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const chip = "rounded-md bg-background/90 px-1.5 py-0.5 text-[11px] font-semibold";

export function CalendarScreen({
  brand,
  posts: initial,
  now,
}: {
  brand: HeaderBrand & { timezone: string };
  posts: Post[];
  now: string;
}) {
  const { show: toast } = useToast();
  const router = useRouter();
  const returnFocus = useReturnFocus();
  const tz = brand.timezone;
  const when = (at: string, f = "EEE d MMM, HH:mm") => formatInTimeZone(at, tz, f);
  const dayOf = (at: string) => when(at, "yyyy-MM-dd");
  const today = dayOf(now);

  const [items, setItems] = React.useState(initial);
  const [view, setView] = React.useState<View>("week");
  const [anchor, setAnchor] = React.useState(today);
  const [sheetId, setSheetId] = React.useState<string | null>(null);
  const [sheetOpen, setSheetOpen] = React.useState(false);
  const [moveDay, setMoveDay] = React.useState("");
  const [dragId, setDragId] = React.useState<string | null>(null);
  const [over, setOver] = React.useState<string | null>(null);
  // While generating: how many posts are written so far.
  const [written, setWritten] = React.useState<number | null>(null);
  const [failedId, setFailedId] = React.useState<string | null>(null);
  const [retrying, setRetrying] = React.useState(false);

  const sorted = [...items].sort((a, b) => a.at.localeCompare(b.at));
  const total = initial.length || 12;
  const generating = written !== null;
  const empty = items.length === 0 && !generating;
  const toReview = items.filter((p) => p.status === "needs_review").length;
  const state: Show = generating ? "generating" : failedId ? "failed" : empty ? "empty" : "planned";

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

  const movable = (p: Post) => p.status !== "published" && p.id !== failedId;
  const moveTo = (id: string, day: string) => {
    const p = items.find((x) => x.id === id);
    if (!p || !movable(p) || day < today || day === dayOf(p.at)) return;
    const from = p.at;
    const at = fromZonedTime(`${day}T${when(from, "HH:mm")}:00`, tz).toISOString();
    const set = (to: string) =>
      setItems((cur) => cur.map((x) => (x.id === id ? { ...x, at: to } : x)));
    set(at);
    setMoveDay(day);
    toast({
      title: "Post moved",
      description: `It now goes out ${when(at)}.`,
      action: {
        label: "Undo",
        altText: "Undo",
        onClick: () => {
          set(from);
          setMoveDay(dayOf(from));
        },
      },
    });
  };

  const open = (p: Post) => {
    returnFocus.remember();
    setSheetId(p.id);
    setMoveDay(dayOf(p.at));
    setSheetOpen(true);
  };
  const sheetPost = items.find((p) => p.id === sheetId);

  const retry = (p: Post) => {
    setRetrying(true);
    setTimeout(() => {
      setRetrying(false);
      setFailedId(null);
      toast({ variant: "success", title: "Post written", description: `Ready for ${when(p.at)}.` });
    }, 1200);
  };

  const days = gridDays(view, anchor);
  const byDay = (k: string) => sorted.filter((p) => dayOf(p.at) === k);
  const period =
    view === "month"
      ? dayLabel(anchor, "MMMM yyyy")
      : `${dayLabel(days[0], "d MMM")} to ${dayLabel(days[6], "d MMM yyyy")}`;
  const unit = view === "month" ? "month" : "week";

  const drop = (k: string) => ({
    onDragOver: (e: React.DragEvent) => {
      if (!dragId || k < today) return;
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

  const card = (p: Post, size: View) => {
    const i = sorted.indexOf(p);
    const aspect = size === "week" ? "aspect-[4/5]" : "aspect-square lg:aspect-[4/3]";
    if (generating && i >= written)
      return <Skeleton key={p.id} className={cn("w-full rounded-lg", aspect)} />;
    const failed = p.id === failedId;
    const text = size === "week" ? "flex" : "hidden lg:flex";
    const where = p.platforms.map((id) => platform(id).short).join(" and ");
    const status = failed ? "Couldn't write this post" : statusLabel[p.status];
    return (
      <button
        key={p.id}
        type="button"
        draggable={movable(p)}
        onDragStart={(e) => {
          e.dataTransfer?.setData("text/plain", p.id);
          if (e.dataTransfer) e.dataTransfer.effectAllowed = "move";
          setDragId(p.id);
        }}
        onDragEnd={() => {
          setDragId(null);
          setOver(null);
        }}
        onClick={() => open(p)}
        aria-label={`${when(p.at)}, ${where}, ${status}, ${p.pillar}`}
        className={cn(
          "flex w-full min-w-0 flex-col gap-1.5 rounded-lg text-left transition-opacity",
          movable(p) && "cursor-grab active:cursor-grabbing",
          dragId === p.id && "opacity-40",
        )}
      >
        <span className={cn("relative block w-full overflow-hidden rounded-lg bg-muted", aspect)}>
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
          <span className={cn(chip, "absolute bottom-1 left-1 hidden tabular-nums lg:inline")}>
            {when(p.at, "HH:mm")}
          </span>
          {!failed && (
            <span className={cn(chip, "absolute top-1 right-1 hidden gap-1 px-1 lg:flex")}>
              {p.platforms.map((id) => {
                const P = platform(id).Icon;
                return <P key={id} className="size-3.5" aria-hidden />;
              })}
            </span>
          )}
        </span>
        <span className={cn(text, "min-w-0 flex-col items-start gap-1")}>
          <Badge variant={failed ? "danger" : statusVariant[p.status]}>
            {failed ? "Couldn't write" : statusLabel[p.status]}
          </Badge>
          {size === "week" && (
            <span className="truncate text-caption text-muted-foreground">
              <span className="tabular-nums lg:hidden">{when(p.at, "HH:mm")}, </span>
              {p.pillar}
            </span>
          )}
        </span>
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

  return (
    <div data-toasts="top" className="flex flex-col gap-8">
      <BrandHeader brand={brand} current="calendar" />
      <BrandTitle
        title="Calendar"
        caption={
          items.length === 0 ? (
            "Nothing planned"
          ) : (
            <>
              {`${items.length} posts planned to ${when(sorted.at(-1)!.at, "d MMM")}. `}
              {toReview > 0 && (
                <Link href="/prototype/review" className={cn(problemLink, "font-semibold")}>
                  {`${toReview} to review`}
                </Link>
              )}
            </>
          )
        }
        actions={
          !empty && (
            <Button onClick={generate} loading={generating}>
              Generate the next 4 weeks
            </Button>
          )
        }
      />

      {generating && (
        <div className="flex flex-col gap-2 rounded-xl bg-card p-3">
          <div className="flex items-center justify-between gap-3 text-caption">
            <span className="font-medium">Writing posts for the next 4 weeks</span>
            <span className="tabular-nums">{`${written} of ${total}`}</span>
          </div>
          <Progress value={(written / total) * 100} aria-label="Writing posts" />
        </div>
      )}

      {empty ? (
        <div className="flex flex-col items-start gap-4 rounded-2xl border p-8 lg:p-12">
          <h2 className="text-title">Nothing planned yet</h2>
          <p className="max-w-prose text-body text-muted-foreground">
            We write four weeks of posts from your strategy. Nothing goes out until you approve it.
          </p>
          <Button onClick={generate}>Generate the next 4 weeks</Button>
        </div>
      ) : (
        <Tabs value={view} onValueChange={(v) => setView(v as View)} className="gap-4">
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
              <h2 className="min-w-36 text-center text-headline tabular-nums" aria-live="polite">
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
            <TabsList aria-label="View">
              <TabsTrigger value="month">Month</TabsTrigger>
              <TabsTrigger value="week">Week</TabsTrigger>
            </TabsList>
          </div>
          <p className="-mt-1 text-caption text-muted-foreground">
            <span className="hidden lg:inline">
              Drag a post to another day to move it, or open it to see more.
            </span>
            <span className="lg:hidden">Open a post to see it or move it.</span>
          </p>

          <TabsContent value="month">
            <div className="overflow-hidden rounded-2xl border">
              <div aria-hidden className="grid grid-cols-7 bg-card text-caption font-medium">
                {weekdays.map((d) => (
                  <span key={d} className="px-1 py-2 text-center lg:px-2 lg:text-left">
                    <span className="lg:hidden">{d[0]}</span>
                    <span className="hidden lg:inline">{d}</span>
                  </span>
                ))}
              </div>
              <ol aria-label={period} className="grid grid-cols-7 gap-px border-t bg-border">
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
                    {byDay(k).map((p) => card(p, "month"))}
                  </li>
                ))}
              </ol>
            </div>
          </TabsContent>

          <TabsContent value="week">
            <ol
              aria-label={period}
              className="grid gap-px overflow-hidden rounded-2xl border bg-border lg:grid-cols-7"
            >
              {days.map((k) => {
                const list = byDay(k);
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
                        {list.map((p) => card(p, "week"))}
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
          </TabsContent>
        </Tabs>
      )}

      <Sheet open={sheetOpen && Boolean(sheetPost)} onOpenChange={setSheetOpen}>
        <SheetContent aria-describedby={undefined} onCloseAutoFocus={returnFocus.onCloseAutoFocus}>
          {sheetPost && (
            <>
              <SheetHeader>
                <SheetTitle>{when(sheetPost.at)}</SheetTitle>
              </SheetHeader>
              {sheetPost.id === failedId ? (
                <div className="flex flex-col gap-4">
                  <Banner
                    variant="danger"
                    title="Couldn't write this post"
                    description="The image service didn't answer. Try again, or choose a photo yourself."
                  />
                  <div className="flex flex-wrap gap-2">
                    <Button loading={retrying} onClick={() => retry(sheetPost)}>
                      Try again
                    </Button>
                    <Button variant="secondary" asChild>
                      <Link href={`/prototype/brands/${brand.id}/assets`}>Choose a photo</Link>
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="flex flex-col gap-4">
                  {/* eslint-disable-next-line @next/next/no-img-element -- a local fixture image */}
                  <img
                    src={sheetPost.photo.src}
                    alt={sheetPost.photo.alt}
                    className="aspect-[4/5] max-h-80 w-full rounded-xl bg-muted object-cover"
                  />
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant={statusVariant[sheetPost.status]}>
                      {statusLabel[sheetPost.status]}
                    </Badge>
                    <span className="text-caption text-muted-foreground">
                      {`${sheetPost.pillar}, ${sheetPost.format.toLowerCase()}`}
                    </span>
                  </div>
                  <p className="text-body text-pretty">{sheetPost.caption}</p>
                  <dl className="grid gap-2">
                    <div className="rounded-xl bg-card p-3">
                      <dt className="text-caption text-muted-foreground">When</dt>
                      <dd className="font-semibold">{when(sheetPost.at)}</dd>
                    </div>
                    <div className="rounded-xl bg-card p-3">
                      <dt className="text-caption text-muted-foreground">Where</dt>
                      <dd className="flex flex-wrap items-center gap-x-3 font-semibold">
                        {sheetPost.platforms.map((id) => {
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
                  {movable(sheetPost) && (
                    <form
                      className="flex flex-col gap-2"
                      onSubmit={(e) => {
                        e.preventDefault();
                        // Close first: the modal sheet would block the toast's Undo.
                        setSheetOpen(false);
                        moveTo(sheetPost.id, moveDay);
                      }}
                    >
                      <Label htmlFor="move-day">Move to another day</Label>
                      <div className="flex gap-2">
                        <Input
                          id="move-day"
                          type="date"
                          min={today}
                          value={moveDay}
                          onChange={(e) => setMoveDay(e.target.value)}
                        />
                        <Button
                          type="submit"
                          variant="secondary"
                          disabled={!moveDay || moveDay < today || moveDay === dayOf(sheetPost.at)}
                        >
                          Move post
                        </Button>
                      </div>
                    </form>
                  )}
                  <div className="flex flex-wrap gap-2">
                    <Button asChild>
                      <Link href={`/prototype/posts/${sheetPost.id}`}>Open post</Link>
                    </Button>
                    {sheetPost.status === "needs_review" && (
                      <Button variant="secondary" asChild>
                        <Link href="/prototype/review">Review</Link>
                      </Button>
                    )}
                  </div>
                </div>
              )}
            </>
          )}
        </SheetContent>
      </Sheet>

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
              .filter((p) => p.at > now && p.status !== "needs_review")
              .sort((a, b) => a.at.localeCompare(b.at))[0];
            setFailedId(v === "failed" && slot ? slot.id : null);
            if (v === "failed" && slot) setAnchor(dayOf(slot.at));
          }}
        />
      </PrototypeStates>
    </div>
  );
}
