"use client";

import * as React from "react";
import { format } from "date-fns";
import { formatInTimeZone } from "date-fns-tz";
import { ApprovalScreen } from "@/components/approval/approval-screen";
import type { ApprovalAction, ApprovalScreenView } from "@/components/approval/types";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

type LinkOut = components["schemas"]["ApprovalLinkOut"];
type ExpiredDetails = {
  brand_name: string;
  expired_at: string;
  waiting: boolean;
  timezone?: string;
};
type Answer = { data?: LinkOut; error?: unknown; response: Response };

const WHEN = "EEE d MMM, HH:mm";
const UNREACHABLE = {
  title: "Couldn't reach AutoMarketer",
  description: "Check your connection and try again.",
};

// The tap of each token, sent once per page load: StrictMode's second effect and any remount
// share the request in flight instead of sending another. Only "Try again" sends a new one.
const taps = new Map<string, Promise<ApprovalScreenView>>();

// An undo outlives a reload: a bare tap after it would decide the post again.
const UNDONE = "approval-undone:";
const undone = (token: string): LinkOut | null => {
  try {
    const saved = sessionStorage.getItem(UNDONE + token);
    return saved ? (JSON.parse(saved) as LinkOut) : null;
  } catch {
    return null;
  }
};

// The API sends the caption as published: the text, a blank line, then the hashtags.
const textOf = (caption: string, hashtags: string[]) => {
  const tail = `\n\n${hashtags.map((h) => `#${h}`).join(" ")}`;
  return hashtags.length > 0 && caption.endsWith(tail) ? caption.slice(0, -tail.length) : caption;
};

function toView(out: LinkOut): ApprovalScreenView {
  const f = (at: string, fmt = WHEN) => formatInTimeZone(at, out.timezone, fmt);
  const { post } = out;
  return {
    kind: "link",
    link: {
      state: out.state,
      reason: out.reason,
      decision: out.decision,
      at: out.at && f(out.at),
      by: out.by,
      undoUntil: out.undo_until && f(out.undo_until, "HH:mm"),
      version: out.current_version,
      changes: out.changes.map((c) =>
        c.field === "starts_at"
          ? { ...c, before: c.before && f(c.before), after: c.after && f(c.after) }
          : c,
      ),
      passed: new Date(post.starts_at).getTime() <= Date.now(),
      post: {
        // Brands have no logo or colour yet: the band is bg-card with the monogram.
        brand: { name: out.brand.name, logo: null, colour: null },
        photo: post.photo_url ? { src: post.photo_url, alt: post.photo_alt ?? "" } : null,
        morePhotos: post.more_photos.map((p) => ({ src: p.url, alt: p.alt })),
        videoNote: post.video_note,
        caption: textOf(post.caption, post.hashtags),
        hashtags: post.hashtags,
        goesOut: f(post.starts_at),
        // The API calls Google Business Profile `gbp`.
        platforms: post.platforms.map((p) => (p === "gbp" ? "google_business" : p)),
      },
      calendarHref: `/brands/${encodeURIComponent(out.brand.id)}/calendar`,
    },
  };
}

// 200 shows the answer, 404 the unknown link, 410 the expired one; a network error or any
// other answer is a load error.
async function viewOf(request: () => Promise<Answer>): Promise<ApprovalScreenView> {
  try {
    const { data, error, response } = await request();
    if (data) return toView(data);
    if (response.status === 404) return { kind: "unknown" };
    const details = (error as { error?: { details?: ExpiredDetails } } | undefined)?.error?.details;
    if (response.status === 410 && details)
      return {
        kind: "expired",
        brand: { name: details.brand_name, logo: null, colour: null },
        endedOn: details.timezone
          ? formatInTimeZone(details.expired_at, details.timezone, WHEN)
          : format(new Date(details.expired_at), WHEN),
        waiting: details.waiting,
      };
  } catch {}
  return { kind: "load-error" };
}

const tap = (token: string, body?: { action: ApprovalAction; version: number }) =>
  viewOf(() =>
    api.POST("/v1/approval-links/{token}", { params: { path: { token } }, ...(body && { body }) }),
  );

// The approval landing page on POST /v1/approval-links/{token} (FR-G7). Opening the page is the
// tap, sent only once the page is visible, so a link scanner that never shows it decides nothing.
export function ApiApprovalPage({ token }: { token: string }) {
  const { show: toast } = useToast();
  const [view, setView] = React.useState<ApprovalScreenView>({ kind: "loading" });
  const [attempt, setAttempt] = React.useState(0);

  React.useEffect(() => {
    let live = true;
    const start = () => {
      document.removeEventListener("visibilitychange", onVisible);
      let sent = taps.get(token);
      if (!sent) {
        const saved = undone(token);
        sent = saved ? Promise.resolve(toView(saved)) : tap(token);
        taps.set(token, sent);
      }
      void sent.then((v) => live && setView(v));
    };
    const onVisible = () => document.visibilityState === "visible" && start();
    if (document.visibilityState === "visible") start();
    else document.addEventListener("visibilitychange", onVisible);
    return () => {
      live = false;
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [token, attempt]);

  // Decisions send the version on screen, never a refetched one.
  const decide = async (action: ApprovalAction, version: number) => {
    const next = await tap(token, { action, version });
    if (next.kind === "load-error") return toast({ variant: "error", ...UNREACHABLE });
    sessionStorage.removeItem(UNDONE + token);
    taps.set(token, Promise.resolve(next));
    setView(next);
  };

  const undo = async () => {
    try {
      const { data, response } = await api.POST("/v1/approval-links/{token}/undo", {
        params: { path: { token } },
      });
      if (data) {
        const next = toView(data);
        sessionStorage.setItem(UNDONE + token, JSON.stringify(data));
        taps.set(token, Promise.resolve(next));
        return setView(next);
      }
      if (response.status === 409)
        return toast({ variant: "error", title: "This can no longer be undone." });
      if (response.status === 404) return setView({ kind: "unknown" });
    } catch {}
    toast({ variant: "error", ...UNREACHABLE });
  };

  const retry = () => {
    taps.delete(token);
    setView({ kind: "loading" });
    setAttempt((a) => a + 1);
  };

  return (
    <ApprovalScreen
      view={view}
      reviewHref="/review"
      onDecide={decide}
      onUndo={undo}
      onRetry={retry}
    />
  );
}
