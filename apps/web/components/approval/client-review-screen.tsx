"use client";

import * as React from "react";
import { flushSync } from "react-dom";
import { CircleAlert, CircleCheck, Clock } from "lucide-react";
import { Loading, Masthead } from "@/components/approval/approval-screen";
import { focusHeading } from "@/components/post/post-detail";
import { PostPreview, type ApprovalPost } from "@/components/approval/post-preview";
import { Button } from "@/components/ui/button";
import { Field, FieldError } from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";

export type ClientComment = { body: string; at: string }; // `at` already formatted

export type ClientPost = {
  id: string;
  version: number; // the one on screen: approving and commenting send it
  approved: boolean;
  canApprove: boolean; // false while the team still has to fix something
  comments: ClientComment[];
  post: ApprovalPost;
};

export type ClientReviewView =
  | { kind: "loading" }
  | { kind: "load-error" }
  | { kind: "unknown" }
  | { kind: "expired" }
  | { kind: "ready"; name: string; brand: string; endsOn: string; posts: ClientPost[] };

const COMMENT_MAX = 1000;

// The page a client review link opens (FR-G5): the brand's posts in review, each with Approve and
// a comment, for someone without an account. Both callbacks answer whether it worked; the caller
// says why it didn't and gives the changed posts. `children` (the prototype's states pill) render
// last in main.
export function ClientReviewScreen({
  view,
  onApprove,
  onComment,
  onRetry,
  children,
}: {
  view: ClientReviewView;
  onApprove: (post: ClientPost) => Promise<boolean>;
  onComment: (post: ClientPost, body: string) => Promise<boolean>;
  onRetry: () => void;
  children?: React.ReactNode;
}) {
  const list = React.useRef<HTMLElement>(null);
  const left = React.useRef<number | null>(null); // where the post just approved was
  const count = view.kind === "ready" ? view.posts.filter((p) => !p.approved).length : 0;
  // Its card is gone: the focus goes to the one that took its place, else to the heading.
  React.useEffect(() => {
    if (left.current === null) return;
    const next = list.current?.querySelectorAll<HTMLElement>("[data-comment]");
    const at = Math.min(left.current, count - 1);
    left.current = null;
    if (next?.[at]) next[at].focus();
    else focusHeading();
  }, [count]);

  if (view.kind === "loading") return <Loading>{children}</Loading>;

  const head = (icon: React.ReactNode, title: string, line: string) => (
    <div className="flex flex-col items-start gap-4">
      {icon}
      <h1 className="text-display">{title}</h1>
      <p className="text-body text-muted-foreground">{line}</p>
    </div>
  );
  const icon = "size-12 text-muted-foreground";
  let body: React.ReactNode;
  if (view.kind === "unknown")
    body = head(
      <div aria-hidden className="size-16 rounded-lg border-2 border-dashed border-input" />,
      "This link doesn't work",
      "Check you opened the whole link, or ask whoever sent it for a new one.",
    );
  else if (view.kind === "expired")
    body = head(
      <Clock className={icon} aria-hidden />,
      "This link has expired",
      "Ask whoever sent it for a new one.",
    );
  else if (view.kind === "load-error")
    body = (
      <>
        {head(
          <CircleAlert className={icon} aria-hidden />,
          "Couldn't load the posts",
          "Check your connection and try again.",
        )}
        <Button size="lg" onClick={onRetry}>
          Try again
        </Button>
      </>
    );
  else {
    const waiting = view.posts.filter((p) => !p.approved);
    const approved = view.posts.filter((p) => p.approved);
    body = (
      <>
        <div className="flex flex-col gap-2">
          <h1 className="text-display">Review {view.brand}&apos;s posts</h1>
          <p className="text-body text-muted-foreground">
            {`Hi ${view.name}. ${
              waiting.length === 0
                ? "Nothing is waiting for you right now. New posts will show here."
                : "Approve what looks right, or leave a comment and the team will take care of it."
            }`}
          </p>
        </div>
        {waiting.length > 0 && (
          <section ref={list} aria-label="Waiting for you" className="flex flex-col gap-8">
            {waiting.map((p, i) => (
              <Waiting
                key={p.id}
                item={p}
                onApprove={async (post) => {
                  left.current = i;
                  const done = await onApprove(post);
                  if (!done) left.current = null;
                  return done;
                }}
                onComment={onComment}
              />
            ))}
          </section>
        )}
        {approved.length > 0 && (
          <section aria-labelledby="approved" className="flex flex-col gap-4">
            <h2 id="approved" className="text-title">
              Approved
            </h2>
            {approved.map((p) => (
              <PostPreview key={p.id} post={p.post}>
                <p className="flex items-center gap-2 font-semibold">
                  <CircleCheck className="size-5 text-success" aria-hidden />
                  Approved
                </p>
                <Comments items={p.comments} />
              </PostPreview>
            ))}
          </section>
        )}
        <p className="text-caption text-muted-foreground">
          {`This link works until ${view.endsOn}. Anyone who has it can approve these posts, so keep it to yourself.`}
        </p>
      </>
    );
  }
  return (
    <div className="flex min-h-dvh flex-col">
      {view.kind === "ready" && (
        <Masthead
          brand={view.posts[0]?.post.brand ?? { name: view.brand, logo: null, colour: null }}
        />
      )}
      <main className="mx-auto flex w-full max-w-md flex-1 flex-col gap-8 px-4 pt-6 pb-16">
        {body}
        <p className="text-caption text-muted-foreground">Sent with AutoMarketer</p>
        {children}
      </main>
    </div>
  );
}

function Comments({ items }: { items: ClientComment[] }) {
  if (items.length === 0) return null;
  return (
    <ul aria-label="Your comments" className="flex flex-col gap-2">
      {items.map((c, i) => (
        <li key={i} className="rounded-xl bg-card p-3">
          <p className="text-caption text-muted-foreground">{`You, ${c.at}`}</p>
          <p className="text-body break-words whitespace-pre-line">{c.body}</p>
        </li>
      ))}
    </ul>
  );
}

function Waiting({
  item,
  onApprove,
  onComment,
}: {
  item: ClientPost;
  onApprove: (post: ClientPost) => Promise<boolean>;
  onComment: (post: ClientPost, body: string) => Promise<boolean>;
}) {
  const id = React.useId();
  const [writing, setWriting] = React.useState(false);
  const [text, setText] = React.useState("");
  const [empty, setEmpty] = React.useState(false);
  const [busy, setBusy] = React.useState<"approve" | "comment" | null>(null);
  const { goesOut } = item.post;
  const opener = React.useRef<HTMLButtonElement>(null);
  const close = () => {
    flushSync(() => setWriting(false));
    opener.current?.focus();
  };

  const approve = async () => {
    setBusy("approve");
    await onApprove(item);
    setBusy(null);
  };
  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return setEmpty(true);
    setBusy("comment");
    const sent = await onComment(item, text.trim());
    setBusy(null);
    if (!sent) return; // what was typed stays
    setText("");
    close();
  };

  return (
    <PostPreview post={item.post}>
      <Comments items={item.comments} />
      {!item.canApprove && (
        <p className="text-body text-muted-foreground">
          The team is still working on this post. Open this link again later to approve it.
        </p>
      )}
      {writing ? (
        <form noValidate className="flex flex-col gap-3" onSubmit={(e) => void send(e)}>
          <Field className="max-w-none" data-invalid={empty || undefined}>
            <Label htmlFor={id}>What should change?</Label>
            <Textarea
              id={id}
              autoFocus
              rows={3}
              maxLength={COMMENT_MAX}
              value={text}
              aria-invalid={empty || undefined}
              aria-describedby={empty ? `${id}-error` : undefined}
              onChange={(e) => {
                setText(e.target.value);
                setEmpty(false);
              }}
            />
            {empty && <FieldError id={`${id}-error`}>Write a comment first.</FieldError>}
          </Field>
          <div className="flex gap-2">
            <Button
              type="button"
              variant="secondary"
              className="flex-1"
              disabled={busy !== null}
              onClick={close}
            >
              Cancel
            </Button>
            <Button type="submit" className="flex-1" loading={busy === "comment"}>
              Send comment
            </Button>
          </div>
        </form>
      ) : (
        <div className="flex gap-2">
          <Button
            ref={opener}
            data-comment
            variant="secondary"
            size="lg"
            className="flex-1"
            disabled={busy !== null}
            aria-label={`Comment on the post for ${goesOut}`}
            onClick={() => setWriting(true)}
          >
            Comment
          </Button>
          {item.canApprove && (
            <Button
              size="lg"
              className="flex-1"
              loading={busy === "approve"}
              aria-label={`Approve the post for ${goesOut}`}
              onClick={() => void approve()}
            >
              Approve
            </Button>
          )}
        </div>
      )}
    </PostPreview>
  );
}
