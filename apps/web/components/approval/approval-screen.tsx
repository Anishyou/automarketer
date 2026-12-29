"use client";

import * as React from "react";
import Link from "next/link";
import {
  CircleAlert,
  CircleCheck,
  Clock,
  Info,
  Link2Off,
  Minus,
  PencilLine,
  Plus,
  Undo2,
} from "lucide-react";
import { BrandMark } from "@/components/brand/brand-mark";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { PostPreview, whereText, type ApprovalPost } from "./post-preview";
import type { ApprovalAction, ApprovalChange, ApprovalScreenView, OpenInAppReason } from "./types";

// The brand's colour band with its mark overlapping it, as on the photo request page.
export function Masthead({ brand }: { brand: ApprovalPost["brand"] }) {
  return (
    <div className="flex flex-col">
      <div
        className={cn("h-24 ring-1 ring-border ring-inset", !brand.colour && "bg-card")}
        style={brand.colour ? { backgroundColor: brand.colour } : undefined}
      />
      <div className="mx-auto -mt-8 w-full max-w-md px-4">
        <BrandMark
          name={brand.name}
          logo={brand.logo}
          colour={brand.colour}
          size={64}
          className="ring-4 ring-background"
        />
      </div>
    </div>
  );
}

const openInAppLine = (reason: OpenInAppReason, at: string | null, by: string | null) => {
  switch (reason) {
    case "rewriting":
      return by
        ? `${by} asked for a new version on ${at}, so there's nothing to approve yet.`
        : "A new version is being written, so there's nothing to approve yet.";
    case "blocked":
      return "Something in it has to be fixed before it can go out, so it can't be approved from here.";
    case "past":
      return `Its time (${at}) has passed, so it can't be approved from here.`;
    case "failed":
      return "It couldn't be published. Open it in AutoMarketer to see why.";
  }
};

const changedLine = (changes: ApprovalChange[], at: string | null, by: string | null) => {
  if (!by) return `We wrote a new version on ${at}. Check it before it goes out.`;
  if (changes.some((c) => c.field === "caption"))
    return `${by} edited the caption on ${at}. Check the new version before it goes out.`;
  return `${by} changed this post on ${at}. Check the new version before it goes out.`;
};

function Change({ change }: { change: ApprovalChange }) {
  if (change.field === "photo") return <p className="text-body">The photo changed.</p>;
  if (change.field === "other")
    return (
      <p className="text-body">Other parts of this post changed. Check them in AutoMarketer.</p>
    );
  const label = change.field === "starts_at" ? "Goes out " : "";
  return (
    <>
      <div className="flex flex-col gap-2">
        <p className="text-caption text-muted-foreground">In your message</p>
        <p className="flex items-start gap-2 rounded-md bg-destructive-subtle p-3 text-body break-words">
          <Minus className="mt-1 size-4 shrink-0" aria-hidden />
          <span className="sr-only">Removed</span>
          <span className="min-w-0">{`${label}${change.before}`}</span>
        </p>
      </div>
      <div className="flex flex-col gap-2">
        <p className="text-caption text-muted-foreground">Now</p>
        <p className="flex items-start gap-2 rounded-md bg-success-subtle p-3 text-body break-words">
          <Plus className="mt-1 size-4 shrink-0" aria-hidden />
          <span className="sr-only">Added</span>
          <span className="min-w-0">{`${label}${change.after}`}</span>
        </p>
      </div>
    </>
  );
}

// Loading: the heading and the preview in their final shape.
export function Loading({ children }: { children?: React.ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <div className="h-24 bg-card ring-1 ring-border ring-inset" />
      <main
        aria-busy="true"
        className="mx-auto flex w-full max-w-md flex-1 flex-col gap-8 px-4 pt-6 pb-40"
      >
        <span className="sr-only">Loading</span>
        <div className="flex flex-col items-start gap-4">
          <Skeleton className="size-12 rounded-full" />
          <Skeleton className="h-10 w-3/4" />
          <Skeleton className="h-5 w-full" />
          <Skeleton className="h-5 w-2/3" />
        </div>
        <div className="flex flex-col overflow-hidden rounded-2xl border">
          <Skeleton className="aspect-[4/5] rounded-none" />
          <div className="flex flex-col gap-3 p-4 sm:p-6">
            <Skeleton className="h-6 w-1/2" />
            <Skeleton className="h-5 w-full" />
            <Skeleton className="h-5 w-5/6" />
          </div>
        </div>
        {children}
      </main>
    </div>
  );
}

// The page an Approve or Skip link from the approval email or a WhatsApp message lands on (FR-G7). Data comes in as
// `view`; decisions go out through onDecide (with the version on screen) and onUndo. `children`
// (the prototype's states pill) render last in main.
export function ApprovalScreen({
  view,
  reviewHref,
  onDecide,
  onUndo,
  onRetry,
  children,
}: {
  view: ApprovalScreenView;
  reviewHref: string;
  onDecide: (action: ApprovalAction, version: number) => Promise<void> | void;
  onUndo: () => Promise<void> | void;
  onRetry: () => void;
  children?: React.ReactNode;
}) {
  const heading = React.useRef<HTMLHeadingElement>(null);
  const [busy, setBusy] = React.useState(false);
  const key =
    view.kind === "link" ? `${view.link.state}:${view.link.post.caption}` : (view.kind as string);

  // A decision swaps the page: start it at the top, focus on its h1.
  const swapped = React.useRef(false);
  React.useEffect(() => {
    if (!swapped.current) {
      swapped.current = true;
      return;
    }
    if (document.scrollingElement) document.scrollingElement.scrollTop = 0;
    heading.current?.focus({ preventScroll: true });
  }, [key]);

  // While a decision is on its way, the buttons wait for it.
  const run = (act: () => Promise<void> | void) => {
    const pending = act();
    if (!pending) return;
    setBusy(true);
    void pending.finally(() => setBusy(false));
  };

  const head = (icon: React.ReactNode, title: string, ...lines: string[]) => (
    <div className="flex flex-col items-start gap-4">
      {icon}
      <h1 ref={heading} tabIndex={-1} className="text-display focus:outline-none">
        {title}
      </h1>
      {lines.map((l) => (
        <p key={l} className="text-body text-muted-foreground break-words">
          {l}
        </p>
      ))}
    </div>
  );
  const icon = "size-12 text-muted-foreground";
  const toApp = (label: string, href = reviewHref) => (
    <Button asChild size="lg" className="flex-1">
      <Link href={href}>{label}</Link>
    </Button>
  );

  if (view.kind === "loading") return <Loading>{children}</Loading>;

  let brand: ApprovalPost["brand"] | null = null;
  let body: React.ReactNode;
  let bar: React.ReactNode;
  if (view.kind === "unknown") {
    body = head(
      <div aria-hidden className="size-16 rounded-lg border-2 border-dashed border-input" />,
      "This link doesn't work",
      "Check you opened the whole link from the message, or find your posts in AutoMarketer.",
    );
    bar = toApp("Review in AutoMarketer");
  } else if (view.kind === "load-error") {
    body = head(
      <CircleAlert className={icon} aria-hidden />,
      "Couldn't reach AutoMarketer",
      "Check your connection and try again.",
    );
    bar = (
      <Button size="lg" className="flex-1" onClick={onRetry}>
        Try again
      </Button>
    );
  } else if (view.kind === "expired") {
    brand = view.brand;
    body = head(
      <Clock className={icon} aria-hidden />,
      "This link has expired",
      `Approve links work for 7 days, and this one ended on ${view.endedOn}.`,
      ...(view.waiting
        ? ["The post is still waiting for you in AutoMarketer, so you can approve it there."]
        : []),
    );
    bar = toApp("Review in AutoMarketer");
  } else {
    const { link } = view;
    const { post } = link;
    brand = post.brand;
    const where = whereText(post.platforms);
    const decide = (action: ApprovalAction) => () => run(() => onDecide(action, link.version));
    const undo = (
      <Button
        variant="secondary"
        size="lg"
        className="flex-1"
        disabled={busy}
        onClick={() => run(onUndo)}
      >
        <Undo2 aria-hidden />
        Undo
      </Button>
    );
    const preview = <PostPreview post={post} />;
    switch (link.state) {
      case "approved":
        body = (
          <>
            {head(
              <CircleCheck className="size-12 text-success" aria-hidden />,
              "Post approved",
              `Goes out ${post.goesOut} on ${where}.`,
              `Changed your mind? You can undo this until ${link.undoUntil}.`,
            )}
            {preview}
          </>
        );
        bar = undo;
        break;
      case "skipped":
        body = (
          <>
            {head(
              <Minus className={icon} aria-hidden />,
              "Post skipped",
              `It won't go out on ${post.goesOut}.`,
              `Changed your mind? You can undo this until ${link.undoUntil}.`,
            )}
            {preview}
          </>
        );
        bar = undo;
        break;
      case "undone":
        body = (
          <>
            {head(
              <Undo2 className={icon} aria-hidden />,
              "Undone",
              "Nothing is decided for this post yet. It's waiting for your OK again.",
            )}
            {preview}
          </>
        );
        bar = (
          <>
            <Button
              variant="secondary"
              size="lg"
              className="flex-1"
              disabled={busy}
              onClick={decide("skip")}
            >
              Skip
            </Button>
            <Button size="lg" className="flex-1" disabled={busy} onClick={decide("approve")}>
              Approve
            </Button>
          </>
        );
        break;
      case "already_approved":
        body = (
          <>
            {head(
              <Info className={icon} aria-hidden />,
              "You already approved this post",
              link.passed
                ? `You approved it on ${link.at}.`
                : `You approved it on ${link.at}. It goes out ${post.goesOut} on ${where}, so there's nothing else to do.`,
            )}
            {preview}
          </>
        );
        bar = toApp("Open the calendar", link.calendarHref);
        break;
      case "changed":
        body = (
          <>
            {head(
              <PencilLine className="size-12 text-warning" aria-hidden />,
              "This post changed after we sent it to you",
              changedLine(link.changes, link.at, link.by),
            )}
            {link.changes.length > 0 && (
              <section aria-labelledby="changes" className="flex flex-col gap-3">
                <h2 id="changes" className="text-headline">
                  What changed
                </h2>
                {link.changes.map((c) => (
                  <Change key={c.field} change={c} />
                ))}
              </section>
            )}
            {preview}
          </>
        );
        bar = (
          <>
            <Button
              variant="secondary"
              size="lg"
              className="flex-1"
              disabled={busy}
              onClick={decide("skip")}
            >
              Skip
            </Button>
            <Button size="lg" className="flex-[2]" disabled={busy} onClick={decide("approve")}>
              Approve this version
            </Button>
          </>
        );
        break;
      case "used":
        body =
          link.decision === "skip"
            ? head(
                <Link2Off className={icon} aria-hidden />,
                "This link has already been used",
                `Each link works once. This post was skipped on ${link.at}, so it won't go out.`,
              )
            : head(
                <Link2Off className={icon} aria-hidden />,
                "This link has already been used",
                `Each link works once. This post was approved on ${link.at}.`,
                "To change that, open it in AutoMarketer.",
              );
        bar =
          link.decision === "skip"
            ? toApp("Open the calendar", link.calendarHref)
            : toApp("Open in AutoMarketer");
        break;
      case "open_in_app":
        body = head(
          <Info className={icon} aria-hidden />,
          "This post needs a look in AutoMarketer",
          openInAppLine(link.reason ?? "blocked", link.at, link.by),
        );
        bar = toApp("Review in AutoMarketer");
        break;
    }
  }

  // The pill sits 16 px above the action bar.
  return (
    <div className="flex min-h-dvh flex-col [--bottom-bar:calc(76px+env(safe-area-inset-bottom))]">
      {brand && <Masthead brand={brand} />}
      <main className="mx-auto flex w-full max-w-md flex-1 flex-col gap-8 px-4 pt-6 pb-40">
        {body}
        <p className="text-caption text-muted-foreground">Sent with AutoMarketer</p>
        <div className="fixed inset-x-0 bottom-0 z-30 border-t bg-background px-4 pt-4 pb-[calc(16px+env(safe-area-inset-bottom))] supports-[backdrop-filter]:bg-background/80 supports-[backdrop-filter]:backdrop-blur-xl">
          <div className="mx-auto flex w-full max-w-md gap-2">{bar}</div>
        </div>
        {children}
      </main>
    </div>
  );
}
