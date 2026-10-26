"use client";

import * as React from "react";
import Link from "next/link";
import { formatInTimeZone } from "date-fns-tz";
import { BrandMark } from "@/components/brand/brand-mark";
import { platform, type Platform } from "@/components/brand/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";

export type ReviewPost = {
  id: string;
  brand: { id: string; name: string; logo: string | null; colour: string | null; timezone: string };
  at: string;
  platforms: Platform[];
  photo: { src: string; alt: string };
  caption: string;
  hashtags: string[];
  pillar: string;
  why: string;
};

type Status = "waiting" | "approved" | "rejected";
type Show = "queue" | "done";

const when = (p: ReviewPost, f: string) => formatInTimeZone(p.at, p.brand.timezone, f);
const where = (p: ReviewPost) => p.platforms.map((id) => platform(id).short).join(", ");
const kbd =
  "hidden rounded border border-current/25 px-1 text-[11px] leading-4 font-semibold opacity-70 lg:inline";

export function ReviewQueue({ posts }: { posts: ReviewPost[] }) {
  const { show: toast } = useToast();
  const [status, setStatus] = React.useState<Record<string, Status>>({});
  const [captions, setCaptions] = React.useState<Record<string, string>>({});
  const [currentId, setCurrentId] = React.useState<string | undefined>(posts[0]?.id);
  const [editing, setEditing] = React.useState(false);
  const [draft, setDraft] = React.useState("");
  const [brandFilter, setBrandFilter] = React.useState<string>("all");
  const heading = React.useRef<HTMLHeadingElement>(null);

  const brands = [...new Map(posts.map((p) => [p.brand.id, p.brand])).values()];
  const listed = posts.filter((p) => brandFilter === "all" || p.brand.id === brandFilter);
  const waiting = listed.filter((p) => (status[p.id] ?? "waiting") === "waiting");
  const current = listed.find((p) => p.id === currentId) ?? waiting[0];
  const caption = (p: ReviewPost) => captions[p.id] ?? p.caption;

  const goTo = (id: string | undefined) => {
    setEditing(false);
    setCurrentId(id);
  };
  // After a decision, move to the next post still waiting, wrapping round the list.
  const advanceFrom = (id: string, next: Record<string, Status>) => {
    const i = listed.findIndex((p) => p.id === id);
    const rest = [...listed.slice(i + 1), ...listed.slice(0, i)];
    goTo(rest.find((p) => (next[p.id] ?? "waiting") === "waiting")?.id);
  };
  const decide = (p: ReviewPost, s: Exclude<Status, "waiting">) => {
    const next = { ...status, [p.id]: s };
    setStatus(next);
    toast({
      title: s === "approved" ? "Approved" : "Rejected",
      description:
        s === "approved"
          ? `Goes out ${when(p, "EEE d MMM, HH:mm")} on ${where(p)}.`
          : "We'll write a new version for this slot.",
      variant: s === "approved" ? "success" : "default",
      action: {
        label: "Undo",
        altText: "Undo",
        onClick: () => {
          setStatus((cur) => ({ ...cur, [p.id]: "waiting" }));
          goTo(p.id);
        },
      },
    });
    advanceFrom(p.id, next);
  };
  const startEdit = (p: ReviewPost) => {
    setDraft(caption(p));
    setEditing(true);
  };
  const saveEdit = (p: ReviewPost) => {
    setCaptions((c) => ({ ...c, [p.id]: draft.trim() }));
    setEditing(false);
    toast({ title: "Caption saved", description: "Approve it when you're happy." });
  };

  // A, E, R act on the current post; J and K move. Off while typing.
  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target;
      if (!current || editing || e.metaKey || e.ctrlKey || e.altKey) return;
      if (
        t instanceof Element &&
        t.closest("input, textarea, select, [contenteditable=true], [role=dialog]")
      )
        return;
      const i = listed.findIndex((p) => p.id === current.id);
      const k = e.key.toLowerCase();
      if (k === "a" && (status[current.id] ?? "waiting") === "waiting") decide(current, "approved");
      else if (k === "r" && (status[current.id] ?? "waiting") === "waiting")
        decide(current, "rejected");
      else if (k === "e") startEdit(current);
      else if (k === "j" && i < listed.length - 1) goTo(listed[i + 1].id);
      else if (k === "k" && i > 0) goTo(listed[i - 1].id);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const [show, setShow] = React.useState<Show>("queue");
  const allDone = show === "done" || (listed.length > 0 && waiting.length === 0);
  const s = current ? (status[current.id] ?? "waiting") : "waiting";

  return (
    // data-toasts="top": the phone action bar and desktop actions sit low, so toasts go up top.
    // --tab-bar keeps the shell's bar; --bottom-bar adds the phone action bar so the pill clears it.
    <div data-toasts="top" className="[--tab-bar:var(--bottom-bar)]">
      <div className="flex flex-col gap-6 [--bottom-bar:calc(var(--tab-bar)+70px)] lg:[--bottom-bar:var(--tab-bar)]">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <h1 ref={heading} tabIndex={-1} className="text-display focus:outline-none">
              Review
            </h1>
            <p className="mt-1 text-body text-muted-foreground" aria-live="polite">
              {allDone
                ? "Nothing waiting"
                : `${waiting.length} ${waiting.length === 1 ? "post" : "posts"} waiting for you`}
            </p>
          </div>
          <div role="group" aria-label="Brand" className="flex w-max rounded-lg bg-secondary p-1">
            {[{ id: "all", name: "All brands" }, ...brands].map((b) => (
              <button
                key={b.id}
                type="button"
                aria-pressed={brandFilter === b.id}
                onClick={() => {
                  setBrandFilter(b.id);
                  goTo(undefined);
                }}
                className="h-9 rounded-md px-3 text-caption font-medium text-muted-foreground aria-pressed:bg-background aria-pressed:text-foreground aria-pressed:shadow-sm"
              >
                {b.name}
              </button>
            ))}
          </div>
        </div>

        {allDone ? (
          <div className="flex flex-col items-start gap-4 rounded-2xl border p-8 lg:p-12">
            <h2 className="text-title">You&apos;re all caught up</h2>
            <p className="max-w-prose text-body text-muted-foreground">
              Every post this week has a decision. New posts for next week arrive on Monday morning.
            </p>
            <div className="flex gap-2">
              <Button asChild>
                <Link href="/prototype/brands">Back to brands</Link>
              </Button>
              <Button variant="secondary" asChild>
                <Link href="/prototype/brands/nori-kitchen/calendar">Open the calendar</Link>
              </Button>
            </div>
          </div>
        ) : (
          current && (
            <div className="grid gap-6 lg:grid-cols-[16rem_minmax(0,1fr)]">
              <ol
                aria-label="Queue"
                className="flex gap-2 overflow-x-auto lg:flex-col lg:overflow-visible"
              >
                {listed.map((p) => {
                  const ps = status[p.id] ?? "waiting";
                  return (
                    <li key={p.id} className="shrink-0">
                      <button
                        type="button"
                        aria-current={p.id === current.id ? "true" : undefined}
                        onClick={() => goTo(p.id)}
                        className="flex w-56 items-center gap-3 rounded-xl p-2 text-left transition-colors hover:bg-accent aria-[current=true]:bg-primary-subtle lg:w-full"
                      >
                        <span className="relative size-14 shrink-0 overflow-hidden rounded-lg bg-muted">
                          {/* eslint-disable-next-line @next/next/no-img-element -- a local fixture image */}
                          <img
                            src={p.photo.src}
                            alt=""
                            className={cn(
                              "size-full object-cover",
                              ps !== "waiting" && "opacity-40",
                            )}
                          />
                        </span>
                        <span className="flex min-w-0 flex-col">
                          <span className="truncate text-body font-semibold">{p.brand.name}</span>
                          <span className="truncate text-caption text-muted-foreground">
                            {when(p, "EEE HH:mm")}, {where(p)}
                          </span>
                          {ps !== "waiting" && (
                            <Badge
                              variant={ps === "approved" ? "success" : "neutral"}
                              className="mt-1 w-max"
                            >
                              {ps === "approved" ? "Approved" : "Rejected"}
                            </Badge>
                          )}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ol>

              <article
                aria-labelledby="post-title"
                className="grid overflow-hidden rounded-2xl border lg:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]"
              >
                <div className="aspect-[4/5] bg-muted lg:aspect-auto lg:min-h-[32rem]">
                  {/* eslint-disable-next-line @next/next/no-img-element -- a local fixture image */}
                  <img
                    src={current.photo.src}
                    alt={current.photo.alt}
                    className="size-full object-cover"
                  />
                </div>
                <div className="flex flex-col gap-5 p-5 pb-28 lg:p-7">
                  <div className="flex items-center gap-3">
                    <BrandMark
                      name={current.brand.name}
                      logo={current.brand.logo}
                      colour={current.brand.colour}
                      size={40}
                      className="rounded-full"
                    />
                    <div className="flex min-w-0 flex-col">
                      <h2 id="post-title" className="truncate text-headline font-bold">
                        {current.brand.name}
                      </h2>
                      <span className="text-caption text-muted-foreground">{current.pillar}</span>
                    </div>
                    {s !== "waiting" && (
                      <Badge variant={s === "approved" ? "success" : "neutral"} className="ml-auto">
                        {s === "approved" ? "Approved" : "Rejected"}
                      </Badge>
                    )}
                  </div>

                  {editing ? (
                    <form
                      className="flex flex-col gap-3"
                      onSubmit={(e) => {
                        e.preventDefault();
                        saveEdit(current);
                      }}
                    >
                      <label htmlFor="caption" className="text-caption font-medium">
                        Caption
                      </label>
                      <Textarea
                        id="caption"
                        autoFocus
                        rows={6}
                        value={draft}
                        onChange={(e) => setDraft(e.target.value)}
                        onKeyDown={(e) => e.key === "Escape" && setEditing(false)}
                      />
                      <div className="flex gap-2">
                        <Button type="submit" disabled={draft.trim() === ""}>
                          Save changes
                        </Button>
                        <Button type="button" variant="secondary" onClick={() => setEditing(false)}>
                          Cancel
                        </Button>
                      </div>
                    </form>
                  ) : (
                    <div className="flex flex-col gap-2">
                      <p className="max-w-[60ch] text-body text-pretty">{caption(current)}</p>
                      <p className="text-caption text-muted-foreground">
                        {current.hashtags.map((h) => `#${h}`).join(" ")}
                      </p>
                    </div>
                  )}

                  <dl className="grid gap-2 sm:grid-cols-2">
                    <div className="rounded-xl bg-card p-3">
                      <dt className="text-caption text-muted-foreground">Goes out</dt>
                      <dd className="font-semibold">{when(current, "EEE d MMM, HH:mm")}</dd>
                    </div>
                    <div className="rounded-xl bg-card p-3">
                      <dt className="text-caption text-muted-foreground">Where</dt>
                      <dd className="flex flex-wrap items-center gap-x-3 font-semibold">
                        {current.platforms.map((id) => {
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
                    <div className="rounded-xl bg-primary-subtle p-3 sm:col-span-2">
                      <dt className="text-caption font-semibold text-link">Why this slot</dt>
                      <dd>{current.why}</dd>
                    </div>
                  </dl>

                  {!editing && (
                    <div className="fixed inset-x-0 bottom-(--tab-bar) z-30 flex gap-2 border-t bg-background/95 p-3 backdrop-blur lg:static lg:mt-auto lg:border-0 lg:bg-transparent lg:p-0">
                      <Button
                        className="flex-1 gap-2 lg:flex-none"
                        disabled={s !== "waiting"}
                        onClick={() => decide(current, "approved")}
                      >
                        Approve <span className={kbd}>A</span>
                      </Button>
                      <Button
                        variant="secondary"
                        className="flex-1 gap-2 lg:flex-none"
                        onClick={() => startEdit(current)}
                      >
                        Edit <span className={kbd}>E</span>
                      </Button>
                      <Button
                        variant="destructive"
                        className="flex-1 gap-2 lg:flex-none"
                        disabled={s !== "waiting"}
                        onClick={() => decide(current, "rejected")}
                      >
                        Reject <span className={kbd}>R</span>
                      </Button>
                    </div>
                  )}
                </div>
              </article>
            </div>
          )
        )}

        <PrototypeStates hint="See the queue with posts waiting, or once every post has a decision.">
          <PrototypeShow
            value={show}
            options={[
              { value: "queue", label: "3 posts waiting" },
              { value: "done", label: "All caught up" },
            ]}
            onChange={(v) => {
              setShow(v);
              if (v === "queue") {
                setStatus({});
                setBrandFilter("all");
                goTo(posts[0]?.id);
              }
            }}
          />
        </PrototypeStates>
      </div>
    </div>
  );
}
