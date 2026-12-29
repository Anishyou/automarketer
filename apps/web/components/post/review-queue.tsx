"use client";

import * as React from "react";
import Link from "next/link";
import { formatInTimeZone } from "date-fns-tz";
import { ImageOff, Sparkles } from "lucide-react";
import { sourceLabels } from "@/components/assets/types";
import { BrandMark } from "@/components/brand/brand-mark";
import { useReturnFocus } from "@/components/brand/return-focus";
import { platform, type Platform } from "@/components/brand/types";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useToast } from "@/components/ui/toast";
import { DisabledReason } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import {
  checkEdit,
  compose,
  draftOf,
  EditForm,
  fieldError,
  openEdit,
  parseTags,
  unchanged,
  type EditState,
} from "./edit-form";
import { PhotoPicker, type PhotoPage } from "./photo-picker";
import { PlatformPreview } from "./platform-preview";
import { RejectDialog, type RejectFailure } from "./reject-dialog";
import { RewriteDialog } from "./rewrite-dialog";
import {
  reviewStatusLabel,
  reviewStatusVariant,
  type Alternative,
  type Answer,
  type Changed,
  type PostEditValues,
  type RejectReason,
  type ReviewBrand,
  type ReviewPost,
  type ReviewVariant,
} from "./types";

type Failure = Extract<Answer<unknown>, { ok: false }>;
type BannerSpec = {
  key: string;
  variant: "info" | "warning" | "danger";
  title: string;
  description?: string;
  action?: "retry" | "photo" | "slides";
};

const UNDO_MS = 10 * 60 * 1000; // the API's UNDO_WINDOW
const CONNECTION = "Check your connection and try again.";
const BLOCKED = "Fix the blocking flags before approving.";
const kbd =
  "hidden rounded border border-current/25 px-1 text-[11px] leading-4 font-semibold lg:inline";
// Keys typed into these belong to them, not to the shortcuts (WCAG 2.1.4).
const OWN_KEYS =
  "input, textarea, select, [contenteditable]:not([contenteditable=false]), [role=dialog], [role=alertdialog], [role=menu], [role=listbox], [role=region], [data-slot=toast]";

const when = (p: ReviewPost, f: string) => formatInTimeZone(p.startsAt, p.brand.timezone, f);
const where = (p: ReviewPost) => p.variants.map((v) => platform(v.platform).short).join(", ");
const sentence = (t: string) => (/[.!?]$/.test(t) ? t : `${t}.`);
// "Instagram", "Instagram and Facebook", "Instagram, Facebook and LinkedIn"
const names = (list: string[]) =>
  list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list.at(-1)}` : (list[0] ?? "");
const flagsOf = (details: unknown) => {
  const flags = (details as { flags?: unknown } | null)?.flags;
  return Array.isArray(flags) ? (flags as string[]) : [];
};

export type ReviewQueueProps = {
  posts: ReviewPost[]; // the listed posts, soonest first; decided ones stay listed
  brands: ReviewBrand[]; // names for the filter
  waiting: { brandId: string; count: number }[]; // needs_review posts per brand
  filter: string | null; // a brand id, or null for all brands
  onFilter: (brandId: string | null) => void;
  load: "loading" | "error" | "ready";
  onRetry: () => void;
  more: { load: () => Promise<void>; loading: boolean } | null;
  now: () => number;
  // Each answers with the changed post; `posts` may show it a render later.
  approve: (post: ReviewPost) => Promise<Answer<ReviewPost>>;
  reject: (
    post: ReviewPost,
    reasons: RejectReason[],
    note: string | null,
  ) => Promise<Answer<ReviewPost>>;
  // Writes the post again with the reviewer's notes, on the same photos (FR-E8).
  rewrite: (post: ReviewPost, feedback: string) => Promise<Answer<ReviewPost>>;
  // Three other captions or photos for one platform (FR-E6); the post stays as it is.
  alternatives: (
    post: ReviewPost,
    platform: Platform,
    kind: "caption" | "image",
  ) => Promise<Answer<Alternative[]>>;
  undo: (post: ReviewPost) => Promise<Answer<Changed>>;
  save: (
    post: ReviewPost,
    opened: PostEditValues,
    draft: PostEditValues,
  ) => Promise<Answer<Changed>>;
  retryCheck: (post: ReviewPost) => Promise<Answer<Changed>>;
  // Loads the post again and replaces it; false when that failed (true when it is gone).
  refetch: (postId: string) => Promise<boolean>;
  // Follows one job while mounted and calls onDone once when it ends (any status, or gone).
  JobWatch: React.ComponentType<{ jobId: string; onDone: () => void }>;
  photos: Record<string, string | null>; // asset id → photo URL; null when the asset is gone
  wantPhoto: (assetId: string) => void;
  loadPhotos: (brandId: string, cursor: string | null) => Promise<PhotoPage>;
  basePath: string;
  brandsHref?: string; // "Back to brands" in the all caught up state
  children?: React.ReactNode; // the Prototype states pill
};

function BrandName({ brand }: { brand: ReviewBrand }) {
  return brand.name === null ? (
    <Skeleton className="inline-block h-4 w-24 align-middle" />
  ) : (
    <>{brand.name}</>
  );
}

// The review queue (FR-G1..G3, FR-M3): the queue beside one post card with its platform preview,
// flags and actions; keyboard shortcuts for keys typed in the screen (or with focus on the page).
// Data and async callbacks come in as props, so the prototype and the real route share it.
export function ReviewQueue(props: ReviewQueueProps) {
  const { posts, waiting, filter, load, now, photos, basePath } = props;
  const { show: toast } = useToast();
  const rejectFocus = useReturnFocus();
  const discardFocus = useReturnFocus();

  const [currentId, setCurrentId] = React.useState<string | undefined>();
  const [tab, setTab] = React.useState<string | null>(null);
  const [edit, setEdit] = React.useState<EditState | null>(null);
  // Which photo is being chosen: the first one, or one more for a carousel.
  const [picker, setPicker] = React.useState<"cover" | "slide" | null>(null);
  const picked = React.useRef<typeof picker>(null);
  const [discard, setDiscard] = React.useState(false);
  const [rejecting, setRejecting] = React.useState<string | null>(null); // the post id
  const [asking, setAsking] = React.useState<string | null>(null); // the post to change
  const [rewriting, setRewriting] = React.useState<Record<string, boolean>>({}); // asked this visit
  const [offered, setOffered] = React.useState<string[]>([]); // photos offered as others
  const [busy, setBusy] = React.useState<Record<string, true>>({});
  const [decidedAt, setDecidedAt] = React.useState<Record<string, number>>({});
  const [lastBrand, setLastBrand] = React.useState<string | null>(null);
  const [gone, setGone] = React.useState<Record<string, true>>({});
  const [visitJobs, setVisitJobs] = React.useState<Record<string, true>>({});
  const [settled, setSettled] = React.useState<Record<string, true>>({});
  // A no-break space on every other one, so the same words are read again.
  const [announce, setAnnounce] = React.useState({ text: "", n: 0 });

  const root = React.useRef<HTMLDivElement>(null);
  const h1 = React.useRef<HTMLHeadingElement>(null);
  const card = React.useRef<HTMLElement>(null);
  const heading = React.useRef<HTMLHeadingElement>(null);
  const doneHeading = React.useRef<HTMLHeadingElement>(null);
  const editButton = React.useRef<HTMLButtonElement>(null);
  const photoButton = React.useRef<HTMLButtonElement>(null);
  const addButton = React.useRef<HTMLButtonElement>(null);
  const busyKeys = React.useRef(new Set<string>());
  const discarded = React.useRef(false);
  const afterDiscard = React.useRef<(() => void) | null>(null); // where "Discard changes" goes
  const advanced = React.useRef(false);
  const moreFrom = React.useRef<Set<string> | null>(null);
  const lastFocus = React.useRef<Element | null>(null);

  const waitingPosts = posts.filter((p) => p.status === "needs_review");
  const current = posts.find((p) => p.id === currentId) ?? waitingPosts[0] ?? posts[0];
  const count = waiting
    .filter((w) => filter === null || w.brandId === filter)
    .reduce((n, w) => n + w.count, 0);
  const listDone = load === "ready" && waitingPosts.length === 0 && !props.more;
  // A filtered brand with nothing left is not "all caught up" while other brands still wait.
  const othersWait = filter !== null && waiting.some((w) => w.brandId !== filter && w.count > 0);
  const allDone = listDone && !othersWait;
  const brandDone = listDone && othersWait;

  // What the last render showed, and work that waits until a render shows an answer (callbacks
  // answer before their data has rendered).
  const shown = React.useRef<{
    posts: ReviewPost[];
    currentId: string | undefined;
    edit: EditState | null;
  }>({ posts, currentId: current?.id, edit });
  const pending = React.useRef<{ ready: () => boolean; run: () => void }[]>([]);
  const whenShown = (ready: () => boolean, run: () => void) => {
    if (ready()) run();
    else pending.current.push({ ready, run });
  };
  const focusWhen = (el: () => HTMLElement | null | undefined) =>
    whenShown(
      () => Boolean(el()),
      () => el()?.focus(),
    );
  React.useEffect(() => {
    shown.current = { posts, currentId: current?.id, edit };
    const ready = pending.current.filter((p) => p.ready());
    pending.current = pending.current.filter((p) => !ready.includes(p));
    ready.forEach((p) => p.run());
  });
  // A focused control that went away (a Banner's "Check again", Approve wrapped in its reason)
  // leaves focus on the page; it goes to the card's heading instead (WCAG 2.4.3).
  React.useEffect(() => {
    const el = lastFocus.current;
    if (el && !el.isConnected && document.activeElement === document.body)
      (heading.current ?? h1.current)?.focus({ preventScroll: true });
  });
  // The post on screen stays current when its status changes, until the user moves on.
  React.useEffect(() => {
    if (current && current.id !== currentId) setCurrentId(current.id);
  }, [current, currentId]);
  const statusShown = (id: string) => shown.current.posts.find((p) => p.id === id)?.status;

  React.useEffect(() => h1.current?.focus(), []);

  // The first page added by "Show more posts" gets focus on its first post.
  React.useEffect(() => {
    const before = moreFrom.current;
    const added = before && posts.find((p) => !before.has(p.id));
    if (!added) return;
    moreFrom.current = null;
    root.current?.querySelector<HTMLElement>(`[data-post-id="${added.id}"]`)?.focus();
  }, [posts]);

  // Each photo the screen shows is asked for once.
  const wantPhoto = props.wantPhoto;
  const assetIds = [
    ...posts.flatMap((p) =>
      p.variants.flatMap((v) => [
        v.visualSource === "none" ? null : v.assetId,
        v.video ? v.posterAssetId : null,
        ...v.slideIds,
      ]),
    ),
    edit?.assetId ?? null,
    ...(edit?.slideIds ?? []),
    ...offered,
  ].filter((a): a is string => a !== null);
  const wanted = [...new Set(assetIds)].join(",");
  React.useEffect(() => {
    if (wanted) wanted.split(",").forEach(wantPhoto);
  }, [wanted, wantPhoto]);

  const once = async <T,>(key: string, run: () => Promise<T>): Promise<T | undefined> => {
    if (busyKeys.current.has(key)) return undefined;
    busyKeys.current.add(key);
    setBusy((b) => ({ ...b, [key]: true }));
    try {
      return await run();
    } finally {
      busyKeys.current.delete(key);
      setBusy((b) => {
        const rest = { ...b };
        delete rest[key];
        return rest;
      });
    }
  };

  const follow = (jobId: string | null) => {
    if (jobId) setVisitJobs((j) => ({ ...j, [jobId]: true }));
  };
  // The job is settled once its post is loaded again; a failed load is tried again (1, 2, 4 s),
  // so a passed check is not shown as failed.
  const jobDone = async (jobId: string, postId: string, tries = 0) => {
    if (!(await props.refetch(postId)) && tries < 3)
      return void setTimeout(() => void jobDone(jobId, postId, tries + 1), 1000 * 2 ** tries);
    setSettled((s) => ({ ...s, [jobId]: true }));
  };
  const following = posts.filter(
    (p) =>
      p.status === "needs_review" &&
      p.pendingJobId !== null &&
      !settled[p.pendingJobId] &&
      (p.id === current?.id || visitJobs[p.pendingJobId]),
  );

  const goneAsset = (v: ReviewVariant) =>
    v.visualSource !== "none" &&
    v.assetId !== null &&
    (photos[v.assetId] === null || Boolean(gone[v.assetId]));
  // A carousel's other photo; `gone` holds the set of them after a refused approve.
  const goneSlide = (v: ReviewVariant) =>
    v.slideIds.some((id) => photos[id] === null) || Boolean(gone[v.slideIds.join()]);
  const checking = (p: ReviewPost) => p.pendingJobId !== null && !settled[p.pendingJobId];
  const blockedOf = (p: ReviewPost) =>
    p.variants.some(
      (v) => goneAsset(v) || goneSlide(v) || v.flags.some((f) => f.level === "block"),
    );
  // One Banner per distinct flag across the post's platforms; one that only some platforms carry
  // names them.
  const bannersOf = (p: ReviewPost): BannerSpec[] => {
    const found = new Map<string, { spec: BannerSpec; on: string[] }>();
    const add = (v: ReviewVariant, spec: BannerSpec) => {
      const name = platform(v.platform).short;
      const had = found.get(spec.key);
      if (!had) found.set(spec.key, { spec, on: [name] });
      else if (!had.on.includes(name)) had.on.push(name);
    };
    p.variants.forEach((v) => {
      if (goneAsset(v))
        add(v, {
          key: "gone",
          variant: "danger",
          title: "This photo was deleted",
          description: "Choose another photo before approving.",
          action: "photo",
        });
      if (goneSlide(v))
        add(v, {
          key: "gone-slide",
          variant: "danger",
          title: "A photo in this carousel was deleted",
          description: "Remove it before approving.",
          action: "slides",
        });
      v.flags.forEach((f) => {
        if (f.code === "recheck_pending")
          add(
            v,
            checking(p)
              ? {
                  key: "recheck",
                  variant: "info",
                  title: "Checking your changes",
                  description: "Approve it when the check is done.",
                }
              : {
                  key: "recheck",
                  variant: "danger",
                  title: "We couldn't check your changes",
                  action: "retry",
                },
          );
        else
          add(v, {
            key: JSON.stringify([f.level, f.code, f.message, f.match]),
            variant: f.level === "block" ? "danger" : "warning",
            title: f.message,
            description: f.match ? `“${f.match}”` : undefined,
            action:
              f.code === "moderation_failed"
                ? "retry"
                : f.code === "no_visual"
                  ? "photo"
                  : undefined,
          });
      });
    });
    return [...found.values()].map(({ spec, on }) =>
      on.length === p.variants.length
        ? spec
        : {
            ...spec,
            description: [`On ${names(on)}.`, spec.description].filter(Boolean).join(" "),
          },
    );
  };

  const banners = current ? bannersOf(current) : [];
  // Banners on a post when it is shown are read with it; later changes are announced.
  const titles = banners.map((b) => sentence(b.title)).join(" ");
  const lastFlags = React.useRef({ id: current?.id, titles });
  React.useEffect(() => {
    const before = lastFlags.current;
    lastFlags.current = { id: current?.id, titles };
    if (before.id === current?.id && before.titles !== titles)
      setAnnounce((a) => ({
        text: titles ? `Flags changed. ${titles}` : "No flags left.",
        n: a.n + 1,
      }));
  }, [current?.id, titles]);

  const changed = (p: ReviewPost) => {
    toast({
      variant: "error",
      title: "This post changed",
      description: "We loaded the latest version.",
    });
    void props.refetch(p.id);
  };
  // The answers every post action shares (FR-G1).
  const failed = (p: ReviewPost, r: Failure, title: string) => {
    if (r.code === "post_version_conflict" || r.code === "post_not_in_review") changed(p);
    else if (r.status === 404) toast({ variant: "error", title: "This post was deleted" });
    else if (r.status === 403)
      toast({ variant: "error", title: "You can't change posts in this workspace" });
    else toast({ variant: "error", title, description: CONNECTION });
  };

  const goTo = (id: string) => {
    setCurrentId(id);
    setEdit(null);
    setPicker(null);
  };
  // Leaving an edit with changes asks "Discard your changes?" first.
  const guard = (run: () => void) => {
    if (!edit || unchanged(edit)) return run();
    discardFocus.remember();
    afterDiscard.current = run;
    setDiscard(true);
  };
  const move = (id: string) => {
    goTo(id);
    const item = () =>
      shown.current.currentId === id
        ? root.current?.querySelector<HTMLElement>(`[data-post-id="${id}"]`)
        : null;
    whenShown(
      () => Boolean(item()),
      () => {
        item()?.focus();
        item()?.scrollIntoView({ block: "nearest", inline: "nearest" });
      },
    );
  };
  // The next post still waiting after this one, wrapping round the list.
  const nextWaiting = (id: string) => {
    const list = shown.current.posts;
    const i = list.findIndex((p) => p.id === id);
    const rest = [...list.slice(i + 1), ...list.slice(0, Math.max(i, 0))];
    return rest.find((p) => p.id !== id && p.status === "needs_review")?.id;
  };
  // The new card's top is scrolled into view first, so a phone shows its photo, not its details.
  const focusCard = (id: string | undefined) => {
    const el = () =>
      id
        ? shown.current.currentId === id
          ? heading.current
          : null
        : (doneHeading.current ?? heading.current);
    whenShown(
      () => Boolean(el()),
      () => {
        (el() === heading.current ? card.current : el())?.scrollIntoView({ block: "start" });
        el()?.focus({ preventScroll: true });
      },
    );
  };

  const goesOut = (p: ReviewPost) =>
    Date.parse(p.startsAt) <= now()
      ? `Goes out soon on ${where(p)}.`
      : `Goes out ${when(p, "EEE d MMM, HH:mm")} on ${where(p)}.`;

  const doUndo = async (p: ReviewPost) => {
    const r = await once(`undo:${p.id}`, () => props.undo(p));
    if (!r) return;
    if (!r.ok)
      return toast(
        r.code === "undo_unavailable"
          ? { variant: "error", title: "This can no longer be undone." }
          : { variant: "error", title: "Couldn't undo", description: CONNECTION },
      );
    follow(r.value.jobId);
    setDecidedAt((d) => {
      const rest = { ...d };
      delete rest[p.id];
      return rest;
    });
    // Back to the post, unless an edit is open (its changes would be lost).
    whenShown(
      () => statusShown(p.id) === "needs_review",
      () => {
        if (shown.current.edit) return;
        goTo(p.id);
        focusCard(p.id);
      },
    );
  };

  // Approved or rejected: the toast with Undo (even after the filter changed), then on to the next
  // waiting post if this one is still the one on screen.
  const decided = (p: ReviewPost, after: ReviewPost, asked = false) => {
    const wasCurrent = shown.current.currentId === p.id;
    setDecidedAt((d) => ({ ...d, [p.id]: now() }));
    setLastBrand(p.brand.id);
    const undo = { label: "Undo", altText: "Undo", onClick: () => void doUndo(p) };
    toast(
      after.status === "rejected"
        ? {
            title: asked ? "Writing it again" : "Rejected",
            description: asked
              ? "The new version comes back here for you to check."
              : "We'll write a new version for this slot.",
            action: undo,
          }
        : { variant: "success", title: "Approved", description: goesOut(after), action: undo },
    );
    whenShown(
      () => statusShown(p.id) !== "needs_review",
      () => {
        if (!wasCurrent || shown.current.currentId !== p.id) return;
        const next = nextWaiting(p.id);
        if (next) goTo(next);
        focusCard(next);
      },
    );
  };

  const doApprove = async (p: ReviewPost) => {
    if (p.status !== "needs_review" || blockedOf(p)) return;
    const r = await once(`approve:${p.id}`, () => props.approve(p));
    if (!r) return;
    if (r.ok) return decided(p, r.value);
    if (r.code === "post_blocked") {
      toast({ variant: "error", title: r.message ?? BLOCKED });
      if (flagsOf(r.details).includes("block:slide_deleted"))
        setGone((g) => ({
          ...g,
          ...Object.fromEntries(
            p.variants.flatMap((v) => (v.slideIds.length ? [[v.slideIds.join(), true]] : [])),
          ),
        }));
      if (flagsOf(r.details).includes("block:no_visual"))
        setGone((g) => ({
          ...g,
          ...Object.fromEntries(p.variants.flatMap((v) => (v.assetId ? [[v.assetId, true]] : []))),
        }));
      return void props.refetch(p.id);
    }
    failed(p, r, "Couldn't approve the post");
  };

  const doRetry = async (p: ReviewPost) => {
    const r = await once(`retry:${p.id}`, () => props.retryCheck(p));
    if (!r) return;
    if (r.ok) return follow(r.value.jobId);
    if (r.code === "nothing_to_retry") return void props.refetch(p.id);
    if (r.status === 0 || r.status >= 500)
      return toast({ variant: "error", title: "Couldn't check again", description: CONNECTION });
    failed(p, r, "Couldn't check again");
  };

  // While its approve is on the way a post can't be rejected or edited.
  const approving = (p: ReviewPost) => busyKeys.current.has(`approve:${p.id}`);
  const openAsk = (p: ReviewPost) => {
    if (approving(p)) return;
    rejectFocus.remember();
    setAsking(p.id);
  };
  const openReject = (p: ReviewPost) => {
    if (approving(p)) return;
    rejectFocus.remember();
    setRejecting(p.id);
  };
  // Reject, or ask for changes: either way the post is written again.
  const sendBack = async (
    p: ReviewPost,
    run: () => Promise<Answer<ReviewPost>>,
    title: string, // of a failure
    asked: boolean,
  ): Promise<RejectFailure | null> => {
    const close = () => (asked ? setAsking(null) : setRejecting(null));
    const r = await once(`reject:${p.id}`, run);
    if (!r) return null;
    if (r.ok) {
      advanced.current = true;
      close();
      setRewriting((had) => ({ ...had, [p.id]: asked }));
      decided(p, r.value, asked);
      return null;
    }
    if (r.status === 409 || r.status === 404) {
      close();
      failed(p, r, title);
      return null;
    }
    if (r.status === 422) return { title, description: "Check the values and try again." };
    if (r.status === 403) return { title: "You can't change posts in this workspace" };
    return { title, description: CONNECTION };
  };

  const afterSending = (e: Event) => {
    if (!advanced.current) return rejectFocus.onCloseAutoFocus(e);
    advanced.current = false;
    e.preventDefault();
    (doneHeading.current ?? heading.current)?.focus();
  };

  const variantOf = (p: ReviewPost) => p.variants.find((v) => v.platform === tab) ?? p.variants[0];
  const openPicker = (which: "cover" | "slide") => {
    picked.current = which;
    setPicker(which);
  };
  const showPhoto = (e: EditState, photo: { id: string; ai: boolean; altText: string }) =>
    patchEdit({
      assetId: photo.id,
      slideIds: e.slideIds.filter((id) => id !== photo.id),
      ai: photo.ai,
      altText: photo.altText,
      errors: { ...e.errors, photo: undefined },
    });
  const startEdit = (p: ReviewPost, withPicker = false) => {
    if (p.status !== "needs_review" || approving(p)) return;
    // "Change photo" in a Banner while the form is open keeps what was typed.
    if (edit?.postId === p.id) {
      if (withPicker) openPicker("cover");
      return;
    }
    setEdit(openEdit(p, variantOf(p)));
    if (withPicker) openPicker("cover");
    else setPicker(null);
  };
  const dropEdit = () => {
    if (edit?.conflict) void props.refetch(edit.postId); // load their version
    setEdit(null);
    setPicker(null);
    setDiscard(false);
  };
  const closeEdit = () => {
    setEdit(null);
    setPicker(null);
    setDiscard(false);
    focusWhen(() => editButton.current);
  };
  const cancelEdit = () => {
    dropEdit();
    focusWhen(() => editButton.current);
  };
  const patchEdit = (change: Partial<EditState>) => setEdit((e) => e && { ...e, ...change });
  // After the render that shows the errors, not on the fields the last check marked.
  const focusInvalid = () =>
    pending.current.push({
      ready: () => true,
      run: () => card.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus(),
    });
  const saveEdit = async (p: ReviewPost) => {
    if (!edit) return;
    const errors = checkEdit(edit, p.brand.timezone, now());
    if (Object.keys(errors).length) {
      patchEdit({ errors, banner: null });
      return focusInvalid();
    }
    if (unchanged(edit)) return closeEdit();
    const r = await once(`save:${p.id}`, () => props.save(p, edit.opened, draftOf(edit)));
    if (!r) return;
    if (r.ok) {
      closeEdit();
      toast(
        r.value.jobId
          ? {
              variant: "success",
              title: "Changes saved",
              description: "We're checking them. Approve it when the check is done.",
            }
          : { variant: "success", title: "Changes saved" },
      );
      return follow(r.value.jobId);
    }
    const onField = r.status === 422 ? fieldError(r.code, r.details) : null;
    if (onField) {
      patchEdit({ errors: onField, banner: null });
      return focusInvalid();
    }
    if (r.status === 422)
      return patchEdit({
        errors: {},
        banner: { title: "Couldn't save changes", description: "Check the values and try again." },
      });
    if (r.code === "post_version_conflict")
      return patchEdit({
        conflict: true,
        banner: {
          title: "Someone changed this post",
          description: "Cancel to load their version, then edit again.",
        },
      });
    if (r.code === "post_not_in_review" || r.status === 404) {
      closeEdit();
      return failed(p, r, "Couldn't save changes");
    }
    if (r.status === 403) return failed(p, r, "Couldn't save changes");
    patchEdit({ banner: { title: "Couldn't save changes", description: CONNECTION } });
  };

  const changeFilter = (id: string | null) => {
    setCurrentId(undefined);
    setEdit(null);
    setPicker(null);
    moreFrom.current = null;
    pending.current = [];
    props.onFilter(id);
  };
  const showMore = () => {
    if (!props.more) return;
    moreFrom.current = new Set(posts.map((p) => p.id));
    void props.more.load();
  };

  // A approves, E edits, R rejects, J and K move. Keys typed in this screen, or with focus on the
  // page itself (where a control that went away leaves it); never elsewhere or while typing.
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.repeat || e.isComposing || e.defaultPrevented) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (edit || !current || listDone || load !== "ready") return;
    const t = e.target;
    if (t !== document.body && !(t instanceof Element && root.current?.contains(t))) return;
    if (t instanceof Element && t.closest(OWN_KEYS)) return;
    const i = posts.findIndex((p) => p.id === current.id);
    const open = current.status === "needs_review";
    const k = e.key.toLowerCase();
    if (k === "a" && open) void doApprove(current);
    else if (k === "r" && open) openReject(current);
    else if (k === "e" && open) startEdit(current);
    else if (k === "j" && i < posts.length - 1) move(posts[i + 1].id);
    else if (k === "k" && i > 0) move(posts[i - 1].id);
    else return;
    e.preventDefault();
  };
  const keys = React.useRef(onKeyDown);
  React.useEffect(() => {
    keys.current = onKeyDown;
  });
  React.useEffect(() => {
    const listen = (e: KeyboardEvent) => keys.current(e);
    document.addEventListener("keydown", listen);
    return () => document.removeEventListener("keydown", listen);
  }, []);

  const filterBrands = waiting
    .filter((w) => w.count > 0 || w.brandId === filter)
    .map((w) => props.brands.find((b) => b.id === w.brandId))
    .filter((b): b is ReviewBrand => b !== undefined);

  // A video variant whose shown asset is still its video: the still is the poster, never the MP4.
  const playing = (v: ReviewVariant, assetId: string | null) =>
    v.video && assetId !== null && assetId === v.assetId;
  const posterOf = (v: ReviewVariant) => (v.posterAssetId ? photos[v.posterAssetId] : null);

  const preview = (p: ReviewPost, v: ReviewVariant) => {
    const editing = edit?.postId === p.id && edit.opened.platform === v.platform ? edit : null;
    const assetId = editing ? editing.assetId : v.visualSource === "none" ? null : v.assetId;
    const alt = editing ? editing.altText : v.altText;
    const src = assetId ? photos[assetId] : null;
    const video = playing(v, assetId)
      ? { src: src ?? undefined, poster: posterOf(v) ?? undefined }
      : undefined;
    const text = editing ? compose(editing.text, parseTags(editing.tags)) : v.caption;
    const name = p.brand.name ?? "";
    return (
      <div className="flex flex-col gap-2">
        <div className="overflow-hidden rounded-2xl border bg-background">
          <PlatformPreview
            key={`${p.id}:${v.platform}`}
            id={v.platform}
            brand={{ ...p.brand, name }}
            handle={name}
            at={p.startsAt}
            photo={src === null ? null : video ? { alt } : { src, alt }}
            slides={
              video || !assetId
                ? undefined
                : (editing ?? v).slideIds
                    .filter((id) => photos[id] !== null)
                    .map((id) => photos[id] ?? undefined)
            }
            video={video}
            text={text}
            ai={editing ? editing.ai : v.aiGenerated}
          />
        </div>
        <p className="text-caption text-muted-foreground">
          <span className="font-medium text-foreground">
            {v.visualSource === "none" ? "No photo" : sourceLabels[v.visualSource]}
          </span>{" "}
          {v.visualReason}
        </p>
      </div>
    );
  };

  const statusBadge = ({ id, status: s }: ReviewPost) => (
    <Badge variant={reviewStatusVariant[s]}>
      {s === "rejected" && rewriting[id] ? "Rewriting" : reviewStatusLabel[s]}
    </Badge>
  );

  const renderCard = (p: ReviewPost) => {
    const v = variantOf(p);
    const open = p.status === "needs_review";
    const blocked = blockedOf(p);
    const editing = edit?.postId === p.id ? edit : null;
    const edited = editing && p.variants.find((x) => x.platform === editing.opened.platform);
    const editedVideo = Boolean(edited && editing && playing(edited, editing.assetId));
    const undoable = !open && decidedAt[p.id] !== undefined && now() - decidedAt[p.id] < UNDO_MS;
    return (
      <article
        ref={card}
        aria-labelledby="post-title"
        className="grid scroll-mt-20 overflow-hidden rounded-2xl border lg:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]"
      >
        <div className="border-b bg-card p-3 lg:border-r lg:border-b-0 lg:p-4">
          {p.variants.length > 1 ? (
            <Tabs value={v.platform} onValueChange={setTab}>
              <TabsList aria-label="Platform">
                {p.variants.map((x) => (
                  <TabsTrigger key={x.platform} value={x.platform}>
                    {platform(x.platform).short}
                  </TabsTrigger>
                ))}
              </TabsList>
              {p.variants.map((x) => (
                <TabsContent key={x.platform} value={x.platform}>
                  {preview(p, x)}
                </TabsContent>
              ))}
            </Tabs>
          ) : (
            preview(p, v)
          )}
        </div>
        <div className="flex flex-col gap-5 p-5 pb-28 lg:p-7">
          <div className="flex items-center gap-3">
            <BrandMark
              name={p.brand.name ?? ""}
              logo={p.brand.logo}
              colour={p.brand.colour}
              size={40}
              className="rounded-full"
            />
            <div className="flex min-w-0 flex-col">
              <h2
                ref={heading}
                id="post-title"
                tabIndex={-1}
                className="truncate text-headline font-bold focus:outline-none"
              >
                <BrandName brand={p.brand} />
              </h2>
              <span className="text-caption text-muted-foreground">{p.pillar}</span>
            </div>
          </div>

          {editing && (
            <EditForm
              key={`${p.id}:${editing.opened.platform}`}
              edit={editing}
              onChange={patchEdit}
              onSave={() => void saveEdit(p)}
              onCancel={cancelEdit}
              onEscape={() => {
                if (unchanged(editing)) return cancelEdit();
                discardFocus.remember();
                afterDiscard.current = null;
                setDiscard(true);
              }}
              onChangePhoto={() => openPicker("cover")}
              onAddPhoto={() => openPicker("slide")}
              onUsePhoto={(photo) => showPhoto(editing, photo)}
              alternatives={async (kind) => {
                const r = await props.alternatives(p, editing.opened.platform, kind);
                if (r.ok && kind === "image")
                  setOffered((had) => [...had, ...r.value.flatMap((a) => a.assetId ?? [])]);
                return r;
              }}
              photos={photos}
              saving={Boolean(busy[`save:${p.id}`])}
              photo={
                editedVideo ? posterOf(edited!) : editing.assetId ? photos[editing.assetId] : null
              }
              slides={editing.slideIds.map((id) => photos[id])}
              photoButton={photoButton}
              addButton={addButton}
              tz={p.brand.timezone}
              video={editedVideo}
            />
          )}

          <dl className="grid gap-2 sm:grid-cols-2">
            <div className="rounded-xl bg-card p-3">
              <dt className="text-caption text-muted-foreground">Goes out</dt>
              <dd className="font-semibold">{when(p, "EEE d MMM, HH:mm")}</dd>
            </div>
            <div className="rounded-xl bg-card p-3">
              <dt className="text-caption text-muted-foreground">Where</dt>
              <dd className="flex flex-wrap items-center gap-x-3 font-semibold">
                {p.variants.map((x) => {
                  const P = platform(x.platform);
                  return (
                    <span key={x.platform} className="inline-flex items-center gap-1">
                      <P.Icon className="size-4 text-muted-foreground" aria-hidden />
                      {P.short}
                    </span>
                  );
                })}
              </dd>
            </div>
            {open && p.autoApproveAt && p.variants.every((v) => !v.flags.length) && (
              <div className="rounded-xl bg-card p-3 sm:col-span-2">
                <dt className="text-caption text-muted-foreground">Autopilot approves it</dt>
                <dd>
                  <span className="font-semibold">
                    {formatInTimeZone(p.autoApproveAt, p.brand.timezone, "EEE d MMM, HH:mm")}
                  </span>
                  , unless you change, reject or approve it first.
                </dd>
              </div>
            )}
            {p.whyNow && (
              <div className="rounded-xl bg-primary-subtle p-3 sm:col-span-2">
                <dt className="text-caption font-semibold text-link">Why this slot</dt>
                <dd>{p.whyNow}</dd>
              </div>
            )}
          </dl>

          {p.comments.length > 0 && (
            <section aria-label="Client comments" className="flex flex-col gap-2">
              {p.comments.map((c, i) => (
                <div key={i} className="rounded-xl bg-warning-subtle p-3">
                  <p className="text-caption font-semibold">
                    {`${c.author}, ${formatInTimeZone(c.at, p.brand.timezone, "EEE d MMM, HH:mm")}`}
                  </p>
                  <p className="text-body break-words whitespace-pre-line">{c.body}</p>
                </div>
              ))}
            </section>
          )}

          {open && banners.length > 0 && (
            <div className="flex flex-col gap-2">
              {banners.map((b) => (
                <Banner
                  key={b.key}
                  role="none"
                  variant={b.variant}
                  title={b.title}
                  description={b.description}
                  action={
                    b.action === "retry" ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        loading={Boolean(busy[`retry:${p.id}`])}
                        onClick={() => void doRetry(p)}
                      >
                        Check again
                      </Button>
                    ) : b.action === "photo" ? (
                      <Button variant="secondary" size="sm" onClick={() => startEdit(p, true)}>
                        Change photo
                      </Button>
                    ) : b.action === "slides" && !editing ? (
                      <Button variant="secondary" size="sm" onClick={() => startEdit(p)}>
                        Edit photos
                      </Button>
                    ) : undefined
                  }
                />
              ))}
            </div>
          )}

          {open && !editing && (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
              <p className="text-caption text-muted-foreground">Not quite right?</p>
              <Button variant="secondary" size="sm" onClick={() => openAsk(p)}>
                Ask for changes
              </Button>
              {p.variants.some((x) => x.video) && (
                <Button variant="secondary" size="sm" asChild>
                  <Link href={`${basePath}/posts/${encodeURIComponent(p.id)}/video`}>
                    Change the video
                  </Link>
                </Button>
              )}
            </div>
          )}

          {!editing && (
            <div className="fixed inset-x-0 bottom-(--tab-bar) z-30 flex items-center gap-2 border-t bg-background/95 p-3 backdrop-blur lg:static lg:mt-auto lg:flex-wrap lg:border-0 lg:bg-transparent lg:p-0 [&>span]:flex-1 lg:[&>span]:flex-none">
              {open ? (
                <>
                  <DisabledReason reason={blocked ? BLOCKED : undefined}>
                    <Button
                      className="flex-1 gap-2 lg:flex-none"
                      disabled={blocked}
                      loading={Boolean(busy[`approve:${p.id}`])}
                      aria-keyshortcuts="A"
                      onClick={() => void doApprove(p)}
                    >
                      Approve
                      <span aria-hidden className={kbd}>
                        A
                      </span>
                    </Button>
                  </DisabledReason>
                  <Button
                    ref={editButton}
                    variant="secondary"
                    className="flex-1 gap-2 lg:flex-none"
                    aria-keyshortcuts="E"
                    onClick={() => startEdit(p)}
                  >
                    Edit
                    <span aria-hidden className={kbd}>
                      E
                    </span>
                  </Button>
                  <Button
                    variant="destructive"
                    className="flex-1 gap-2 lg:flex-none"
                    aria-keyshortcuts="R"
                    onClick={() => openReject(p)}
                  >
                    Reject
                    <span aria-hidden className={kbd}>
                      R
                    </span>
                  </Button>
                  <p className="hidden text-caption text-muted-foreground lg:ml-auto lg:block">
                    J and K move between posts
                  </p>
                </>
              ) : (
                <>
                  {statusBadge(p)}
                  {undoable && (
                    <Button
                      variant="secondary"
                      className="ml-auto lg:ml-0"
                      loading={Boolean(busy[`undo:${p.id}`])}
                      onClick={() => void doUndo(p)}
                    >
                      Undo
                    </Button>
                  )}
                </>
              )}
            </div>
          )}
        </div>
      </article>
    );
  };

  return (
    // data-toasts="top": the phone action bar and desktop actions sit low, so toasts go up top. The
    // shared viewport does that at lg+; below lg this screen moves it (the list holding the toasts)
    // under the top bar, off the action bar.
    // --tab-bar keeps the shell's bar; --bottom-bar adds the phone action bar so the pill clears it.
    <div
      data-toasts="top"
      className="[--tab-bar:var(--bottom-bar)] max-lg:[html:has(&)_:has(>[data-slot=toast])]:top-16 max-lg:[html:has(&)_:has(>[data-slot=toast])]:bottom-auto"
    >
      <div
        ref={root}
        onFocus={(e) => {
          if (root.current?.contains(e.target)) lastFocus.current = e.target;
        }}
        className="flex flex-col gap-6 [--bottom-bar:calc(var(--tab-bar)+70px)] lg:[--bottom-bar:var(--tab-bar)]"
      >
        <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div className="min-w-0">
            <h1 ref={h1} tabIndex={-1} className="text-display focus:outline-none">
              Review
            </h1>
            <p className="mt-1 text-body text-muted-foreground" aria-live="polite">
              {load !== "ready"
                ? null
                : listDone
                  ? "Nothing waiting"
                  : `${count} ${count === 1 ? "post" : "posts"} waiting for you`}
            </p>
          </div>
          {waiting.length > 0 && (
            <div
              role="group"
              aria-label="Brand"
              className="flex max-w-full overflow-x-auto rounded-lg bg-secondary p-1 [scrollbar-width:none]"
            >
              {[{ id: null, name: "All brands" as string | null }, ...filterBrands].map((b) => (
                <button
                  key={b.id ?? "all"}
                  type="button"
                  aria-pressed={filter === b.id}
                  onClick={() => guard(() => changeFilter(b.id))}
                  className="h-11 max-w-48 shrink-0 truncate rounded-md px-3 text-caption font-medium text-muted-foreground aria-pressed:bg-background aria-pressed:text-foreground aria-pressed:shadow-sm lg:h-9"
                >
                  {b.name ?? <Skeleton className="inline-block h-3 w-16 align-middle" />}
                </button>
              ))}
            </div>
          )}
        </div>

        <p className="sr-only" aria-live="polite">
          {announce.text + (announce.n % 2 ? "\u00a0" : "")}
        </p>
        {following.map((p) => (
          <props.JobWatch
            key={p.pendingJobId}
            jobId={p.pendingJobId!}
            onDone={() => void jobDone(p.pendingJobId!, p.id)}
          />
        ))}

        {load === "loading" && (
          <div aria-busy="true" className="grid gap-6 lg:grid-cols-[16rem_minmax(0,1fr)]">
            <span className="sr-only">Loading</span>
            <div className="flex gap-2 overflow-hidden lg:flex-col">
              {Array.from({ length: 3 }, (_, i) => (
                <Skeleton key={i} className="h-[72px] w-56 shrink-0 rounded-xl lg:w-full" />
              ))}
            </div>
            <Skeleton className="h-[32rem] rounded-2xl" />
          </div>
        )}

        {load === "error" && (
          <Banner
            variant="danger"
            title="Couldn't load the review queue"
            description={CONNECTION}
            action={
              <Button variant="secondary" size="sm" onClick={props.onRetry}>
                Try again
              </Button>
            }
          />
        )}

        {load === "ready" &&
          (allDone ? (
            <div className="flex flex-col items-start gap-4 rounded-2xl border p-8 lg:p-12">
              <h2 ref={doneHeading} tabIndex={-1} className="text-title focus:outline-none">
                You&apos;re all caught up
              </h2>
              <p className="max-w-prose text-body text-muted-foreground">
                New posts show up here as soon as they&apos;re written.
              </p>
              {(props.brandsHref || lastBrand) && (
                <div className="flex flex-wrap gap-2">
                  {props.brandsHref && (
                    <Button asChild>
                      <Link href={props.brandsHref}>Back to brands</Link>
                    </Button>
                  )}
                  {lastBrand && (
                    <Button variant={props.brandsHref ? "secondary" : "default"} asChild>
                      <Link href={`${basePath}/brands/${encodeURIComponent(lastBrand)}/calendar`}>
                        Open the calendar
                      </Link>
                    </Button>
                  )}
                </div>
              )}
            </div>
          ) : brandDone ? (
            <div className="flex flex-col items-start gap-4 rounded-2xl border p-8 lg:p-12">
              <h2 ref={doneHeading} tabIndex={-1} className="text-title focus:outline-none">
                Nothing waiting for{" "}
                {props.brands.find((b) => b.id === filter)?.name ?? "this brand"}.
              </h2>
              <Button onClick={() => changeFilter(null)}>Show all brands</Button>
            </div>
          ) : (
            <div className="grid gap-6 lg:grid-cols-[16rem_minmax(0,1fr)]">
              <div className="flex min-w-0 flex-col gap-2">
                <ol
                  aria-label="Queue"
                  className="flex gap-2 overflow-x-auto lg:flex-col lg:overflow-visible"
                >
                  {posts.map((p) => {
                    const v = p.variants[0];
                    const src = !v
                      ? null
                      : v.video
                        ? posterOf(v)
                        : v.visualSource !== "none" && v.assetId
                          ? photos[v.assetId]
                          : null;
                    const decidedOne = p.status !== "needs_review";
                    return (
                      <li key={p.id} className="shrink-0">
                        <button
                          type="button"
                          data-post-id={p.id}
                          aria-current={p.id === current?.id ? "true" : undefined}
                          onClick={() => guard(() => goTo(p.id))}
                          className="flex min-h-11 w-60 items-center gap-3 rounded-xl p-2 text-left transition-colors hover:bg-accent aria-[current=true]:bg-primary-subtle lg:w-full"
                        >
                          <span className="relative flex size-14 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-muted">
                            {src ? (
                              // eslint-disable-next-line @next/next/no-img-element -- a signed URL or a fixture
                              <img
                                src={src}
                                alt=""
                                className={cn("size-full object-cover", decidedOne && "opacity-40")}
                              />
                            ) : (
                              <ImageOff className="size-5 text-muted-foreground" aria-hidden />
                            )}
                          </span>
                          <span className="flex min-w-0 flex-col items-start">
                            <span className="max-w-full truncate text-body font-semibold">
                              <BrandName brand={p.brand} />
                            </span>
                            <span className="max-w-full truncate text-caption text-muted-foreground">
                              {`${when(p, "EEE HH:mm")}, ${where(p)}`}
                            </span>
                            {(decidedOne || v?.aiGenerated) && (
                              <span className="mt-1 flex flex-wrap gap-1">
                                {decidedOne && statusBadge(p)}
                                {v?.aiGenerated && (
                                  <Badge className="border bg-popover text-popover-foreground">
                                    <Sparkles aria-hidden />
                                    AI image
                                  </Badge>
                                )}
                              </span>
                            )}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ol>
                {props.more && (
                  <Button
                    variant="secondary"
                    className="self-start"
                    loading={props.more.loading}
                    onClick={showMore}
                  >
                    Show more posts
                  </Button>
                )}
              </div>
              {current && renderCard(current)}
            </div>
          ))}

        {current && (
          <>
            <RewriteDialog
              open={asking !== null}
              onOpenChange={(o) => !o && setAsking(null)}
              onAsk={(feedback) => {
                const p = posts.find((x) => x.id === asking);
                return p
                  ? sendBack(p, () => props.rewrite(p, feedback), "Couldn't send your notes", true)
                  : Promise.resolve(null);
              }}
              sending={Boolean(asking && busy[`reject:${asking}`])}
              onCloseAutoFocus={afterSending}
            />
            <RejectDialog
              open={rejecting !== null}
              onOpenChange={(o) => !o && setRejecting(null)}
              // The post it was opened for, even if the screen moved on meanwhile.
              onReject={(reasons, note) => {
                const p = posts.find((x) => x.id === rejecting);
                return p
                  ? sendBack(
                      p,
                      () => props.reject(p, reasons, note),
                      "Couldn't reject the post",
                      false,
                    )
                  : Promise.resolve(null);
              }}
              sending={Boolean(rejecting && busy[`reject:${rejecting}`])}
              onCloseAutoFocus={afterSending}
            />
            {edit && (
              <PhotoPicker
                open={picker !== null}
                onOpenChange={(open) => !open && setPicker(null)}
                brandId={current.brand.id}
                current={edit.assetId}
                loadPhotos={props.loadPhotos}
                assetsHref={`${basePath}/brands/${encodeURIComponent(current.brand.id)}/assets`}
                onChoose={(a) => {
                  const ai = a.source === "generated";
                  const errors = { ...edit.errors, photo: undefined };
                  if (picker === "cover") showPhoto(edit, { id: a.id, ai, altText: a.alt });
                  else if (a.id === edit.assetId || edit.slideIds.includes(a.id))
                    patchEdit({
                      errors: { ...errors, photo: "Each photo can be in the post once." },
                    });
                  else patchEdit({ slideIds: [...edit.slideIds, a.id], ai: edit.ai || ai, errors });
                  setPicker(null);
                }}
                onCloseAutoFocus={(e) => {
                  e.preventDefault();
                  // "Add a photo" goes away with the fifth photo.
                  (picked.current === "slide" && addButton.current
                    ? addButton
                    : photoButton
                  ).current?.focus();
                }}
              />
            )}
          </>
        )}
        <AlertDialog open={discard} onOpenChange={setDiscard}>
          <AlertDialogContent
            onCloseAutoFocus={(e) => {
              if (!discarded.current) return discardFocus.onCloseAutoFocus(e);
              discarded.current = false;
              e.preventDefault();
              editButton.current?.focus();
            }}
          >
            <AlertDialogHeader>
              <AlertDialogTitle>Discard your changes?</AlertDialogTitle>
              <AlertDialogDescription>Your edits to this post will be lost.</AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Cancel</AlertDialogCancel>
              <AlertDialogAction
                variant="destructive"
                onClick={() => {
                  // Leaving for another post or brand goes on there; Escape goes back to Edit.
                  const then = afterDiscard.current;
                  afterDiscard.current = null;
                  if (then) {
                    dropEdit();
                    return then();
                  }
                  discarded.current = true;
                  cancelEdit();
                }}
              >
                Discard changes
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>

        {props.children}
      </div>
    </div>
  );
}
