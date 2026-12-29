"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import {
  ClientReviewScreen,
  type ClientPost,
  type ClientReviewView,
} from "@/components/approval/client-review-screen";
import { useToast } from "@/components/ui/toast";
import { toApprovalPost, WHEN } from "@/lib/api/approval-post";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

type Out = components["schemas"]["ClientReviewOut"];
type PostOut = components["schemas"]["ClientPostOut"];

const RETRY = "Check your connection and try again.";
const codeOf = (error: unknown) =>
  (error as { error?: { code?: string } } | undefined)?.error?.code ?? "";

const toPost = (p: PostOut, brand: string, tz: string): ClientPost => ({
  id: p.id,
  version: p.version,
  approved: p.approved,
  canApprove: p.can_approve,
  comments: p.comments.map((c) => ({
    body: c.body,
    at: formatInTimeZone(c.created_at, tz, WHEN),
  })),
  post: toApprovalPost(p, brand, tz),
});

// A client review link on GET /v1/client-reviews/{token} and its two actions (FR-G5).
export function ApiClientReview({ token }: { token: string }) {
  const { show: toast } = useToast();
  const [out, setOut] = React.useState<Out | null>(null);
  const [stopped, setStopped] = React.useState<"load-error" | "unknown" | "expired" | null>(null);

  // A failed reload keeps the posts on screen.
  const load = React.useCallback(async () => {
    try {
      const { data, response } = await api.GET("/v1/client-reviews/{token}", {
        params: { path: { token } },
      });
      if (data) {
        setOut(data);
        return setStopped(null);
      }
      if (response.status === 404) return setStopped("unknown");
      if (response.status === 410) return setStopped("expired");
    } catch {}
    setStopped("load-error");
  }, [token]);
  React.useEffect(() => void load(), [load]);

  // What a refusal means for the client; everything but a lost connection reloads the posts.
  const refused = (error: unknown, status: number, title: string) => {
    if (status === 404 || status === 410) return void load();
    const code = codeOf(error);
    const why: Record<string, string> = {
      post_version_conflict: "The team changed this post. Check the new version first.",
      post_blocked: "The team has to fix something in it first.",
      post_not_open: "It's no longer waiting for an answer.",
      rate_limited: "You've sent a lot of comments today. Try again tomorrow.",
    };
    if (why[code] && code !== "rate_limited") void load();
    toast({ variant: "error", title, description: why[code] ?? RETRY });
  };

  const approve = async (post: ClientPost) => {
    const title = "Couldn't approve the post";
    try {
      const { data, error, response } = await api.POST(
        "/v1/client-reviews/{token}/posts/{post_id}/approve",
        { params: { path: { token, post_id: post.id } }, body: { base_version: post.version } },
      );
      if (data) {
        setOut((o) => o && { ...o, posts: o.posts.map((p) => (p.id === data.id ? data : p)) });
        toast({ title: "Post approved" });
        return true;
      }
      refused(error, response.status, title);
    } catch {
      toast({ variant: "error", title, description: RETRY });
    }
    return false;
  };

  const comment = async (post: ClientPost, body: string) => {
    const title = "Couldn't send the comment";
    try {
      const { data, error, response } = await api.POST(
        "/v1/client-reviews/{token}/posts/{post_id}/comments",
        {
          params: { path: { token, post_id: post.id } },
          body: { base_version: post.version, body },
        },
      );
      if (data) {
        setOut(
          (o) =>
            o && {
              ...o,
              posts: o.posts.map((p) =>
                p.id === post.id ? { ...p, comments: [...p.comments, data] } : p,
              ),
            },
        );
        toast({ title: "Comment sent" });
        return true;
      }
      refused(error, response.status, title);
    } catch {
      toast({ variant: "error", title, description: RETRY });
    }
    return false;
  };

  let view: ClientReviewView = { kind: "loading" };
  if (stopped && (stopped !== "load-error" || !out)) view = { kind: stopped };
  else if (out)
    view = {
      kind: "ready",
      name: out.name,
      brand: out.brand,
      endsOn: formatInTimeZone(out.expires_at, out.timezone, WHEN),
      posts: out.posts.map((p) => toPost(p, out.brand, out.timezone)),
    };
  return (
    <ClientReviewScreen
      view={view}
      onApprove={approve}
      onComment={comment}
      onRetry={() => {
        setStopped(null);
        void load();
      }}
    />
  );
}
