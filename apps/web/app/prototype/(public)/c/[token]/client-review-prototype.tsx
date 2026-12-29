"use client";

import * as React from "react";
import {
  ClientReviewScreen,
  type ClientPost,
  type ClientReviewView,
} from "@/components/approval/client-review-screen";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { useToast } from "@/components/ui/toast";

type Ready = Extract<ClientReviewView, { kind: "ready" }>;
type Show = "posts" | "fixing" | "none" | "unknown" | "expired" | "loading" | "load-error";

const shows: { value: Show; label: string }[] = [
  { value: "posts", label: "Posts waiting" },
  { value: "fixing", label: "A post being fixed" },
  { value: "none", label: "Nothing waiting" },
  { value: "expired", label: "Link expired" },
  { value: "unknown", label: "Link doesn't work" },
  { value: "loading", label: "Loading" },
  { value: "load-error", label: "Load error" },
];

// The shared screen on fixtures: approving and commenting change this page only.
export function ClientReviewPrototype({
  ready,
  known,
  now,
}: {
  ready: ClientReviewView;
  known: boolean;
  now: string;
}) {
  const { show: toast } = useToast();
  const [show, setShow] = React.useState<Show>(known ? "posts" : "unknown");
  const [posts, setPosts] = React.useState((ready as Ready).posts);

  const change = (id: string, next: (p: ClientPost) => ClientPost) =>
    setPosts((all) => all.map((p) => (p.id === id ? next(p) : p)));
  let view: ClientReviewView;
  if (show === "posts") view = { ...(ready as Ready), posts };
  else if (show === "fixing")
    view = {
      ...(ready as Ready),
      posts: posts.map((p, i) => (i === 0 ? { ...p, approved: false, canApprove: false } : p)),
    };
  else if (show === "none") view = { ...(ready as Ready), posts: [] };
  else view = { kind: show };

  return (
    <ClientReviewScreen
      view={view}
      onApprove={async (post) => {
        change(post.id, (p) => ({ ...p, approved: true }));
        toast({ title: "Post approved" });
        return true;
      }}
      onComment={async (post, body) => {
        change(post.id, (p) => ({ ...p, comments: [...p.comments, { body, at: now }] }));
        toast({ title: "Comment sent" });
        return true;
      }}
      onRetry={() => setShow("posts")}
    >
      <PrototypeStates hint="See the page with posts, with nothing waiting, and when the link can't be used.">
        <PrototypeShow value={show} options={shows} onChange={setShow} />
      </PrototypeStates>
    </ClientReviewScreen>
  );
}
