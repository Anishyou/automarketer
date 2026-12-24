"use client";

import * as React from "react";
import { ApprovalScreen } from "@/components/approval/approval-screen";
import type { ApprovalPost } from "@/components/approval/post-preview";
import type { ApprovalLinkView, ApprovalScreenView } from "@/components/approval/types";
import {
  PrototypeShow,
  PrototypeStates,
  PrototypeSwitch,
} from "@/components/prototype/prototype-states";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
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
  // used: the decision that used the link.
  decision: "approve" | "skip" | null;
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

// The states added after the first design (docs/DESIGN.md), in a second select.
type More =
  | "rewriting"
  | "rewriting-unnamed"
  | "blocked"
  | "past"
  | "failed"
  | "used-skip"
  | "changed-elsewhere"
  | "changed-photo"
  | "changed-other"
  | "changed-rewritten"
  | "approved-passed"
  | "expired-done"
  | "loading"
  | "load-error";

const more: { value: More; label: string }[] = [
  { value: "rewriting", label: "Needs a look: being rewritten" },
  { value: "rewriting-unnamed", label: "Needs a look: rewritten, no name" },
  { value: "blocked", label: "Needs a look: needs a fix" },
  { value: "past", label: "Needs a look: time passed" },
  { value: "failed", label: "Needs a look: couldn't publish" },
  { value: "used-skip", label: "Link used to skip" },
  { value: "changed-elsewhere", label: "Changed: time and photo" },
  { value: "changed-photo", label: "Changed: photo" },
  { value: "changed-other", label: "Changed: other parts" },
  { value: "changed-rewritten", label: "Changed: rewritten by us" },
  { value: "approved-passed", label: "Already approved, time passed" },
  { value: "expired-done", label: "Link expired, nothing waiting" },
  { value: "loading", label: "Loading" },
  { value: "load-error", label: "Load error" },
];

const UNKNOWN = "not-a-real-token";
const EDITOR = { by: "Maya Sato", at: "Wed 21 Oct, 16:20" };

const linkView = (link: ApprovalLink, state: ApprovalLinkView["state"]): ApprovalLinkView => ({
  state,
  reason: null,
  decision: link.decision,
  at: link.at,
  by: link.changedBy,
  undoUntil: link.undoUntil,
  version: 1,
  changes: link.emailCaption
    ? [{ field: "caption", before: link.emailCaption, after: link.post.caption }]
    : [],
  passed: false,
  post: link.post,
  calendarHref: `/prototype/brands/${link.brandId}/calendar`,
});

function screenView(link: ApprovalLink | null, view: View, extra: More | null): ApprovalScreenView {
  if (extra === "loading") return { kind: "loading" };
  if (extra === "load-error") return { kind: "load-error" };
  if (!link) return { kind: "unknown" };
  const expired = { kind: "expired", brand: link.post.brand, endedOn: link.at ?? "" } as const;
  const as = (state: ApprovalLinkView["state"], change: Partial<ApprovalLinkView>) =>
    ({ kind: "link", link: { ...linkView(link, state), ...change } }) as const;
  const changed = (changes: ApprovalLinkView["changes"], by: string | null) =>
    as("changed", { changes, at: EDITOR.at, by });
  switch (extra) {
    case "rewriting":
      return as("open_in_app", { reason: "rewriting", ...EDITOR });
    case "rewriting-unnamed":
      return as("open_in_app", { reason: "rewriting", at: null, by: null });
    case "blocked":
      return as("open_in_app", { reason: "blocked" });
    case "past":
      return as("open_in_app", { reason: "past", at: link.post.goesOut });
    case "failed":
      return as("open_in_app", { reason: "failed" });
    case "used-skip":
      return as("used", { decision: "skip", at: "Wed 21 Oct, 08:40" });
    case "changed-elsewhere":
      return changed(
        [
          { field: "starts_at", before: "Fri 23 Oct, 18:00", after: "Fri 23 Oct, 19:30" },
          { field: "photo", before: null, after: null },
        ],
        EDITOR.by,
      );
    case "changed-photo":
      return changed([{ field: "photo", before: null, after: null }], EDITOR.by);
    case "changed-other":
      return changed([{ field: "other", before: null, after: null }], EDITOR.by);
    case "changed-rewritten":
      return changed(
        [{ field: "caption", before: "Last week's caption.", after: link.post.caption }],
        null,
      );
    case "approved-passed":
      return as("already_approved", { passed: true, at: "Wed 21 Oct, 20:12" });
    case "expired-done":
      return { ...expired, waiting: false };
  }
  if (view === "unknown") return { kind: "unknown" };
  if (view === "expired") return { ...expired, waiting: true };
  return as(view === "already-approved" ? "already_approved" : view, {});
}

// The prototype's landing page on fixtures: the shared ApprovalScreen with simulated decisions.
export function ApprovalPage({
  links: fixtures,
  initial,
}: {
  links: ApprovalLink[];
  initial: string;
}) {
  const [video, setVideo] = React.useState(false);
  // "Video post": every post as a rendered video, which the page marks but does not play.
  const links = video
    ? fixtures.map((l) => ({
        ...l,
        post: { ...l.post, photo: null, videoNote: "Slideshow video of 4 photos" },
      }))
    : fixtures;
  const [token, setToken] = React.useState(initial);
  const link = links.find((l) => l.token === token) ?? null;
  const [picked, setPicked] = React.useState<View | null>(null);
  const [extra, setExtra] = React.useState<More | null>(null);
  const view: View = link ? (picked ?? link.state) : "unknown";
  const moreId = React.useId();

  const choose = (v: View) => {
    const next = v === "unknown" ? UNKNOWN : (links.find((l) => l.state === v) ?? links[0]).token;
    setToken(next);
    setPicked(v === "undone" ? v : null);
    setExtra(null);
    window.history.replaceState(null, "", `/prototype/a/${next}`);
  };
  // A later state needs a post: from the unknown link, the first fixture's.
  const chooseMore = (v: More) => {
    if (!link) setToken(links[0].token);
    setPicked(null);
    setExtra(v);
  };
  const decided = (v: View) => {
    setExtra(null);
    setPicked(v);
  };

  return (
    <ApprovalScreen
      view={screenView(link, view, extra)}
      reviewHref="/prototype/review"
      onDecide={(action) => decided(action === "approve" ? "approved" : "skipped")}
      onUndo={() => decided("undone")}
      onRetry={() => setExtra(null)}
    >
      <PrototypeStates hint="Open each page an Approve or Skip link from the email can land on, for a photo or a video post.">
        <PrototypeShow value={view} options={views} onChange={choose} />
        <PrototypeSwitch label="Video post" checked={video} onChange={setVideo} />
        <div className="flex items-center gap-2">
          <Label htmlFor={moreId}>More</Label>
          <Select value={extra ?? ""} onValueChange={(v) => chooseMore(v as More)}>
            <SelectTrigger id={moreId} className="w-52">
              <SelectValue placeholder="Later states" />
            </SelectTrigger>
            <SelectContent>
              {more.map((o) => (
                <SelectItem key={o.value} value={o.value}>
                  {o.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </PrototypeStates>
    </ApprovalScreen>
  );
}
