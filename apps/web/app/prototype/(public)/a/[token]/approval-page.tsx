"use client";

import * as React from "react";
import Link from "next/link";
import { CircleCheck, Clock, Info, Link2Off, Minus, PencilLine, Plus, Undo2 } from "lucide-react";
import { PostPreview, whereText, type ApprovalPost } from "@/components/approval/post-preview";
import { BrandMark } from "@/components/brand/brand-mark";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { ApprovalState } from "@/mocks/approvals";

export type ApprovalLink = {
  token: string;
  state: ApprovalState;
  brandId: string;
  post: ApprovalPost;
  // changed: the caption the email showed; post.caption is the one that reads now.
  emailCaption: string | null;
  changedBy: string | null;
  at: string | null;
  undoUntil: string;
};

type View = ApprovalState | "undone" | "unknown";

const views: { value: View; label: string }[] = [
  { value: "approved", label: "Approved" },
  { value: "skipped", label: "Skipped" },
  { value: "undone", label: "Undone" },
  { value: "already-approved", label: "Already approved" },
  { value: "changed", label: "Post changed" },
  { value: "expired", label: "Link expired" },
  { value: "used", label: "Link already used" },
  { value: "unknown", label: "Link doesn't work" },
];

const UNKNOWN = "not-a-real-token";

// The brand's colour band with its mark overlapping it, as on the photo request page.
function Masthead({ brand }: { brand: ApprovalPost["brand"] }) {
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

export function ApprovalPage({ links, initial }: { links: ApprovalLink[]; initial: string }) {
  const [token, setToken] = React.useState(initial);
  const link = links.find((l) => l.token === token) ?? null;
  const [picked, setPicked] = React.useState<View | null>(null);
  const view: View = link ? (picked ?? link.state) : "unknown";
  const heading = React.useRef<HTMLHeadingElement>(null);

  // A decision swaps the page: start it at the top, focus on its h1.
  const swapped = React.useRef(false);
  React.useEffect(() => {
    if (!swapped.current) {
      swapped.current = true;
      return;
    }
    if (document.scrollingElement) document.scrollingElement.scrollTop = 0;
    heading.current?.focus({ preventScroll: true });
  }, [view, token]);

  const choose = (v: View) => {
    const next = v === "unknown" ? UNKNOWN : (links.find((l) => l.state === v) ?? links[0]).token;
    setToken(next);
    setPicked(v === "undone" ? v : null);
    window.history.replaceState(null, "", `/prototype/a/${next}`);
  };

  const head = (icon: React.ReactNode, title: string, ...lines: string[]) => (
    <div className="flex flex-col items-start gap-4">
      {icon}
      <h1 ref={heading} tabIndex={-1} className="text-display focus:outline-none">
        {title}
      </h1>
      {lines.map((l) => (
        <p key={l} className="text-body text-muted-foreground">
          {l}
        </p>
      ))}
    </div>
  );
  const icon = "size-12 text-muted-foreground";
  const toApp = (label: string, href = "/prototype/review") => (
    <Button asChild size="lg" className="flex-1">
      <Link href={href}>{label}</Link>
    </Button>
  );

  let body: React.ReactNode;
  let bar: React.ReactNode;
  if (!link) {
    body = head(
      <div aria-hidden className="size-16 rounded-lg border-2 border-dashed border-input" />,
      "This link doesn't work",
      "Check you opened the whole link from the email, or find your posts in AutoMarketer.",
    );
    bar = toApp("Review in AutoMarketer");
  } else {
    const { post } = link;
    const where = whereText(post.platforms);
    const undo = (
      <Button variant="secondary" size="lg" className="flex-1" onClick={() => setPicked("undone")}>
        <Undo2 aria-hidden />
        Undo
      </Button>
    );
    const preview = <PostPreview post={post} />;
    switch (view) {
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
              onClick={() => setPicked("skipped")}
            >
              Skip
            </Button>
            <Button size="lg" className="flex-1" onClick={() => setPicked("approved")}>
              Approve
            </Button>
          </>
        );
        break;
      case "already-approved":
        body = (
          <>
            {head(
              <Info className={icon} aria-hidden />,
              "You already approved this post",
              `You approved it on ${link.at}. It goes out ${post.goesOut} on ${where}, so there's nothing else to do.`,
            )}
            {preview}
          </>
        );
        bar = toApp("Open the calendar", `/prototype/brands/${link.brandId}/calendar`);
        break;
      case "changed":
        body = (
          <>
            {head(
              <PencilLine className="size-12 text-warning" aria-hidden />,
              "This post changed after we emailed you",
              `${link.changedBy} edited the caption on ${link.at}. Check the new version before it goes out.`,
            )}
            <section aria-labelledby="changes" className="flex flex-col gap-3">
              <h2 id="changes" className="text-headline">
                What changed
              </h2>
              <div className="flex flex-col gap-2">
                <p className="text-caption text-muted-foreground">In the email</p>
                <p className="flex items-start gap-2 rounded-md bg-destructive-subtle p-3 text-body break-words">
                  <Minus className="mt-1 size-4 shrink-0" aria-hidden />
                  <span className="sr-only">Removed</span>
                  <span className="min-w-0">{link.emailCaption}</span>
                </p>
              </div>
              <div className="flex flex-col gap-2">
                <p className="text-caption text-muted-foreground">Now</p>
                <p className="flex items-start gap-2 rounded-md bg-success-subtle p-3 text-body break-words">
                  <Plus className="mt-1 size-4 shrink-0" aria-hidden />
                  <span className="sr-only">Added</span>
                  <span className="min-w-0">{post.caption}</span>
                </p>
              </div>
            </section>
            {preview}
          </>
        );
        bar = (
          <>
            <Button
              variant="secondary"
              size="lg"
              className="flex-1"
              onClick={() => setPicked("skipped")}
            >
              Skip
            </Button>
            <Button size="lg" className="flex-[2]" onClick={() => setPicked("approved")}>
              Approve this version
            </Button>
          </>
        );
        break;
      case "expired":
        body = head(
          <Clock className={icon} aria-hidden />,
          "This link has expired",
          `Approve links work for 7 days, and this one ended on ${link.at}.`,
          "The post is still waiting for you in AutoMarketer, so you can approve it there.",
        );
        bar = toApp("Review in AutoMarketer");
        break;
      case "used":
        body = head(
          <Link2Off className={icon} aria-hidden />,
          "This link has already been used",
          `Each link works once. This post was skipped on ${link.at}, so it won't go out.`,
          "To change that, open it in AutoMarketer.",
        );
        bar = toApp("Open in AutoMarketer");
        break;
    }
  }

  // The pill sits 16 px above the action bar.
  return (
    <div className="flex min-h-dvh flex-col [--bottom-bar:calc(76px+env(safe-area-inset-bottom))]">
      {link && <Masthead brand={link.post.brand} />}
      <main className="mx-auto flex w-full max-w-md flex-1 flex-col gap-8 px-4 pt-6 pb-40">
        {body}
        <p className="text-caption text-muted-foreground">Sent with AutoMarketer</p>
        <div className="fixed inset-x-0 bottom-0 z-30 border-t bg-background px-4 pt-4 pb-[calc(16px+env(safe-area-inset-bottom))] supports-[backdrop-filter]:bg-background/80 supports-[backdrop-filter]:backdrop-blur-xl">
          <div className="mx-auto flex w-full max-w-md gap-2">{bar}</div>
        </div>
        <PrototypeStates hint="Open each page an Approve or Skip link from the email can land on.">
          <PrototypeShow value={view} options={views} onChange={choose} />
        </PrototypeStates>
      </main>
    </div>
  );
}
