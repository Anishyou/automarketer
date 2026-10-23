"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { ArrowLeft } from "lucide-react";
import { BrandSheet, type SheetPhoto } from "@/components/brand/brand-sheet";
import { ProfileDiff, type DiffVersion } from "@/components/brand/profile-diff";
import {
  ProfileForm,
  hasProfileErrors,
  lowSections,
  profileErrors,
  profileSections,
} from "@/components/brand/profile-form";
import type { BrandProfile, ProfileFields } from "@/components/brand/types";
import {
  PrototypeShow,
  PrototypeStates,
  PrototypeSwitch,
} from "@/components/prototype/prototype-states";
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
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Progress } from "@/components/ui/progress";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";
import { useReturnFocus } from "@/app/prototype/return-focus";
import { BrandHeader, BrandTitle, type HeaderBrand } from "../brand-header";

type Show = "ready" | "loading" | "error";
type View = { kind: "form" } | { kind: "compare"; from: string; to: string; draft: boolean };

const RECRAWL_MS = 4000;
const HEX = /^#[0-9a-f]{6}$/i;
const shows: { value: Show; label: string }[] = [
  { value: "ready", label: "Ready" },
  { value: "loading", label: "Loading" },
  { value: "error", label: "Load error" },
];
const day = (iso: string, f = "d MMM") => formatInTimeZone(iso, "Europe/London", f);
const vid = (v: BrandProfile) => (v.draft ? "draft" : `v${v.version}`);
const vlabel = (v: BrandProfile) => (v.draft ? "Draft" : `Version ${v.version}`);
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

export function ProfileEditor({
  brand,
  photos,
  versions: initialVersions,
  draft: initialDraft,
  conflict,
  userName,
  now,
}: {
  brand: HeaderBrand;
  photos: SheetPhoto[];
  versions: BrandProfile[];
  draft: BrandProfile | null;
  conflict: BrandProfile | null;
  userName: string;
  now: string;
}) {
  const { show: toast } = useToast();
  const [show, setShow] = React.useState<Show>("ready");
  const [versions, setVersions] = React.useState(initialVersions);
  const [draft, setDraft] = React.useState(initialDraft);
  const current = versions[versions.length - 1];
  const [fields, setFields] = React.useState<ProfileFields>(current.fields);
  const [open, setOpen] = React.useState<string[]>([]);
  const [showErrors, setShowErrors] = React.useState(false);
  const [view, setView] = React.useState<View>({ kind: "form" });
  const [versionsOpen, setVersionsOpen] = React.useState(false);
  const [discardOpen, setDiscardOpen] = React.useState(false);
  const [discardDraftOpen, setDiscardDraftOpen] = React.useState(false);
  const [othersSave, setOthersSave] = React.useState(false);
  const [conflictOpen, setConflictOpen] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [recrawl, setRecrawl] = React.useState<number | null>(null); // percent while running
  const formRef = React.useRef<HTMLDivElement>(null);
  const compareHeading = React.useRef<HTMLHeadingElement>(null);
  const versionsButton = React.useRef<HTMLButtonElement>(null);
  const reviewDraftButton = React.useRef<HTMLButtonElement>(null);
  // The button that opened the compare view, so Back to profile returns to it.
  const openedFrom = React.useRef<React.RefObject<HTMLButtonElement | null> | null>(null);
  const returnFocus = useReturnFocus();

  const dirty = !same(fields, current.fields);
  const errors = showErrors ? profileErrors(fields) : {};
  const conflictPending =
    othersSave && conflict && !versions.some((v) => v.version === conflict.version);
  const barShown = show === "ready" && view.kind === "form" && dirty;
  const comparing = view.kind === "compare";

  // The compare view opens below the sheet: bring its heading into view and focus it. Leaving it
  // returns focus to what opened it (or the h1 when that is gone, as after accepting a draft).
  const wasComparing = React.useRef(false);
  React.useEffect(() => {
    if (comparing) {
      compareHeading.current?.scrollIntoView({ block: "start" });
      compareHeading.current?.focus({ preventScroll: true });
    } else if (wasComparing.current) {
      const back = openedFrom.current?.current;
      (back ?? document.querySelector<HTMLElement>("main h1"))?.focus();
      openedFrom.current = null;
    }
    wasComparing.current = comparing;
  }, [comparing]);
  // An overlay that opened the compare view leaves focus on its heading.
  const closeAutoFocus = (e: Event) =>
    comparing ? e.preventDefault() : returnFocus.onCloseAutoFocus(e);

  React.useEffect(() => {
    if (recrawl === null) return;
    if (recrawl >= 100) {
      setRecrawl(null);
      toast({ title: "No changes found. Your profile is up to date." });
      return;
    }
    const timer = window.setTimeout(() => setRecrawl(recrawl + 10), RECRAWL_MS / 10);
    return () => window.clearTimeout(timer);
  }, [recrawl, toast]);

  const commit = (next: BrandProfile[], message: string) => {
    setVersions(next);
    setFields(next[next.length - 1].fields);
    setShowErrors(false);
    setOpen([]);
    toast({ title: message, variant: "success" });
  };
  const mine = (version: number): BrandProfile => ({
    brandId: brand.id,
    version,
    savedAt: now,
    savedBy: userName,
    note: "Edited by you",
    fields,
  });

  const save = () => {
    const errs = profileErrors(fields);
    if (hasProfileErrors(errs)) {
      setShowErrors(true);
      // Open the sections that hold an error, then focus the first one.
      const bad = [errs.name && "basics", errs.colours && "look"].filter(Boolean) as string[];
      setOpen([...new Set([...open, ...bad])]);
      setTimeout(() => formRef.current?.querySelector<HTMLElement>("[aria-invalid=true]")?.focus());
      return;
    }
    setSaving(true);
    window.setTimeout(() => {
      setSaving(false);
      if (conflictPending) {
        returnFocus.remember();
        return setConflictOpen(true);
      }
      commit([...versions, mine(current.version + 1)], `Saved as version ${current.version + 1}`);
    }, 400);
  };

  const compareEntries: DiffVersion[] = [
    ...versions.map((v) => ({ id: vid(v), label: vlabel(v), fields: v.fields })),
    ...(draft ? [{ id: "draft", label: "Draft", fields: draft.fields }] : []),
    ...(conflictPending
      ? [{ id: vid(conflict), label: vlabel(conflict), fields: conflict.fields }]
      : []),
    ...(dirty ? [{ id: "mine", label: "Your changes", fields }] : []),
  ];

  const caption = `Version ${current.version}, saved ${day(current.savedAt)} by ${current.savedBy}`;

  const title = (
    <BrandTitle
      title="Brand profile"
      className="max-w-3xl"
      caption={show === "loading" ? <Skeleton className="h-4 w-72 max-w-full" /> : caption}
      actions={
        show === "ready" && (
          <>
            {brand.website && (
              <Button
                variant="secondary"
                loading={recrawl !== null}
                onClick={() =>
                  draft
                    ? toast({ title: "A draft is already waiting. Accept or discard it first." })
                    : setRecrawl(0)
                }
              >
                Re-crawl website
              </Button>
            )}
            <Button
              ref={versionsButton}
              variant="secondary"
              onClick={() => {
                returnFocus.remember();
                setVersionsOpen(true);
              }}
            >
              Versions
            </Button>
          </>
        )
      }
    />
  );

  // The sheet follows edits before they are saved.
  const sheet = (
    <BrandSheet
      name={fields.name.value}
      tagline={fields.tagline.value}
      logo={fields.logo.value}
      colours={fields.colours.value.filter((c) => HEX.test(c))}
      fonts={fields.fonts.value}
      photos={photos}
    />
  );

  // Sticky above the tab bar on a phone; at the foot of the form column on desktop.
  const saveBar = barShown && (
    <div className="sticky bottom-[calc(56px+env(safe-area-inset-bottom))] z-30 -mx-4 flex items-center justify-between gap-2 border-t bg-background px-4 py-3 supports-[backdrop-filter]:bg-background/80 supports-[backdrop-filter]:backdrop-blur-xl lg:bottom-4 lg:mx-0 lg:rounded-xl lg:border">
      <span className="text-body font-medium">Unsaved changes</span>
      <div className="flex gap-2">
        <Button
          variant="ghost"
          onClick={() => {
            returnFocus.remember();
            setDiscardOpen(true);
          }}
        >
          Discard
        </Button>
        <Button loading={saving} onClick={save}>
          Save changes
        </Button>
      </div>
    </div>
  );

  let body: React.ReactNode;
  if (show === "loading")
    body = (
      <div aria-busy="true" className="flex flex-col gap-12">
        <span className="sr-only">Loading</span>
        <Skeleton className="h-64 rounded-xl" />
        {[0, 1, 2].map((i) => (
          <div key={i} className="flex max-w-3xl flex-col gap-4">
            <Skeleton className="h-7 w-48" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-3/4" />
            <Skeleton className="h-4 w-1/2" />
          </div>
        ))}
      </div>
    );
  else if (show === "error")
    body = (
      <Banner
        variant="danger"
        title="Couldn't load the profile"
        description="Check your connection and try again."
        action={
          <Button variant="secondary" size="sm" onClick={() => setShow("ready")}>
            Try again
          </Button>
        }
      />
    );
  else if (view.kind === "compare")
    body = (
      <div className="flex flex-col gap-8">
        {sheet}
        <div className="flex max-w-3xl flex-col gap-6">
          <Button variant="ghost" className="w-fit" onClick={() => setView({ kind: "form" })}>
            <ArrowLeft aria-hidden />
            Back to profile
          </Button>
          <h2
            ref={compareHeading}
            tabIndex={-1}
            className="scroll-mt-20 text-title focus:outline-none"
          >
            Compare versions
          </h2>
          <ProfileDiff
            versions={compareEntries}
            from={view.from}
            to={view.to}
            onFromChange={(from) => setView({ ...view, from })}
            onToChange={(to) => setView({ ...view, to })}
          />
          {view.draft && draft && (
            <div className="flex flex-col-reverse gap-2 lg:flex-row lg:justify-end">
              <Button
                variant="destructive"
                onClick={() => {
                  returnFocus.remember();
                  setDiscardDraftOpen(true);
                }}
              >
                Discard draft
              </Button>
              <Button
                onClick={() => {
                  const accepted = { ...draft, draft: false, version: current.version + 1 };
                  setDraft(null);
                  setView({ kind: "form" });
                  commit(
                    [...versions, accepted],
                    `Draft accepted. It's now version ${accepted.version}.`,
                  );
                }}
              >
                Accept draft
              </Button>
            </div>
          )}
        </div>
      </div>
    );
  else
    body = (
      <div className="flex flex-col gap-12">
        {sheet}
        <div className="grid gap-12 xl:grid-cols-[200px_minmax(0,48rem)]">
          <SectionIndex flagged={lowSections(fields, current.fields)} />
          <div ref={formRef} className="flex min-w-0 flex-col gap-8">
            <ProfileForm
              fields={fields}
              saved={current.fields}
              errors={errors}
              onChange={setFields}
              open={open}
              onOpenChange={setOpen}
            />
            {saveBar}
          </div>
        </div>
      </div>
    );

  return (
    <div
      className={cn(
        "flex flex-col gap-8",
        // The pill rises above the save bar.
        barShown && "[--bottom-bar:calc(124px+env(safe-area-inset-bottom))] lg:[--bottom-bar:84px]",
      )}
    >
      <BrandHeader brand={brand} current="profile" />
      <div className="flex flex-col gap-6">
        {title}
        {show === "ready" && draft && view.kind === "form" && (
          <Banner
            title="A re-crawl found changes"
            description={`We read ${brand.website} again on ${day(draft.savedAt)}. Review the draft before it replaces your profile.`}
            action={
              <Button
                ref={reviewDraftButton}
                variant="secondary"
                size="sm"
                onClick={() => {
                  openedFrom.current = reviewDraftButton;
                  setView({ kind: "compare", from: vid(current), to: "draft", draft: true });
                }}
              >
                Review draft
              </Button>
            }
          />
        )}
        {show === "ready" && recrawl !== null && (
          <Banner
            title={`Re-crawling ${brand.website}`}
            description="This takes about a minute. You can keep editing."
            action={<Progress value={recrawl} aria-label="Re-crawl progress" className="lg:w-40" />}
          />
        )}
      </div>

      {body}

      <Sheet open={versionsOpen} onOpenChange={setVersionsOpen}>
        <SheetContent aria-describedby={undefined} onCloseAutoFocus={closeAutoFocus}>
          <SheetHeader>
            <SheetTitle>Versions</SheetTitle>
          </SheetHeader>
          <ul className="flex flex-col">
            {[...(draft ? [draft] : []), ...[...versions].reverse()].map((v) => (
              <li
                key={vid(v)}
                className="flex min-h-16 flex-col gap-1 border-b py-3 first:pt-0 last:border-0"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-body font-medium">{vlabel(v)}</span>
                  {v === current && <Badge>Current</Badge>}
                  {v.draft && <Badge variant="accent">Draft</Badge>}
                </div>
                <span className="text-caption text-muted-foreground">
                  {`${day(v.savedAt)}, ${v.savedBy}`}
                </span>
                {v.note !== v.savedBy && (
                  <span className="text-caption text-muted-foreground">{v.note}</span>
                )}
                {v !== current && (
                  <Button
                    variant="secondary"
                    size="sm"
                    className="mt-2 w-fit"
                    onClick={() => {
                      openedFrom.current = versionsButton;
                      setVersionsOpen(false);
                      setView(
                        v.draft
                          ? { kind: "compare", from: vid(current), to: "draft", draft: true }
                          : { kind: "compare", from: vid(v), to: vid(current), draft: false },
                      );
                    }}
                  >
                    Compare with current
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </SheetContent>
      </Sheet>

      <AlertDialog open={discardOpen} onOpenChange={setDiscardOpen}>
        <AlertDialogContent onCloseAutoFocus={returnFocus.onCloseAutoFocus}>
          <AlertDialogHeader>
            <AlertDialogTitle>Discard your changes?</AlertDialogTitle>
            <AlertDialogDescription>
              Your edits since the last save will be lost.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep editing</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() => {
                setFields(current.fields);
                setShowErrors(false);
                setOpen([]);
              }}
            >
              Discard changes
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <AlertDialog open={discardDraftOpen} onOpenChange={setDiscardDraftOpen}>
        <AlertDialogContent onCloseAutoFocus={returnFocus.onCloseAutoFocus}>
          <AlertDialogHeader>
            <AlertDialogTitle>Discard this draft?</AlertDialogTitle>
            <AlertDialogDescription>
              The changes from the re-crawl will be lost.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() => {
                setDraft(null);
                setView({ kind: "form" });
                toast({ title: "Draft discarded" });
              }}
            >
              Discard draft
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {conflict && (
        <Dialog open={conflictOpen} onOpenChange={setConflictOpen}>
          <DialogContent onCloseAutoFocus={closeAutoFocus}>
            <DialogHeader>
              <DialogTitle>{`${conflict.savedBy} saved a newer version`}</DialogTitle>
              <DialogDescription>
                {`Version ${conflict.version} was saved at ${day(conflict.savedAt, "HH:mm")} while you were editing. Compare first so you don't undo their changes.`}
              </DialogDescription>
            </DialogHeader>
            <DialogFooter>
              <Button
                variant="secondary"
                onClick={() => {
                  setConflictOpen(false);
                  setView({ kind: "compare", from: vid(conflict), to: "mine", draft: false });
                }}
              >
                Compare versions
              </Button>
              <Button
                onClick={() => {
                  setConflictOpen(false);
                  setOthersSave(false);
                  commit(
                    [...versions, conflict, mine(conflict.version + 1)],
                    `Saved as version ${conflict.version + 1}`,
                  );
                }}
              >
                {`Save my changes as version ${conflict.version + 1}`}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}

      <PrototypeStates hint="Pick a state, or make your next save meet a newer version.">
        <PrototypeShow value={show} options={shows} onChange={setShow} />
        {conflict && (
          <PrototypeSwitch
            label="Someone else saves first"
            checked={othersSave}
            onChange={setOthersSave}
          />
        )}
      </PrototypeStates>
    </div>
  );
}

// "On this page": a link per section, with a warning dot where a field needs a look. The
// section in view is marked as you scroll.
function SectionIndex({ flagged }: { flagged: string[] }) {
  const [inView, setInView] = React.useState(profileSections[0].id);
  React.useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        const top = entries.find((e) => e.isIntersecting);
        if (top) setInView(top.target.id.replace("section-", ""));
      },
      { rootMargin: "-80px 0px -70% 0px" },
    );
    for (const s of profileSections) {
      const el = document.getElementById(`section-${s.id}`);
      if (el) observer.observe(el);
    }
    return () => observer.disconnect();
  }, []);
  return (
    <nav aria-label="Profile sections" className="hidden xl:block">
      <div className="sticky top-20 flex flex-col gap-2">
        <p className="px-3 text-caption text-muted-foreground">On this page</p>
        <ul className="flex flex-col">
          {profileSections.map((s) => (
            <li key={s.id}>
              <a
                href={`#section-${s.id}`}
                aria-current={s.id === inView ? "location" : undefined}
                className="flex min-h-9 items-center gap-2 rounded-md px-3 text-body text-muted-foreground hover:bg-accent hover:text-foreground aria-[current=location]:font-medium aria-[current=location]:text-foreground"
              >
                {s.title}
                {flagged.includes(s.id) && (
                  <>
                    <span aria-hidden className="size-2 shrink-0 rounded-full bg-warning" />
                    <span className="sr-only"> needs a look</span>
                  </>
                )}
              </a>
            </li>
          ))}
        </ul>
      </div>
    </nav>
  );
}
