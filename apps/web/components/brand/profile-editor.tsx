"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { ArrowLeft } from "lucide-react";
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
import { BrandHeader, BrandTitle, type HeaderBrand } from "./brand-header";
import { BrandSheet, type SheetPhoto } from "./brand-sheet";
import { ProfileDiff, type DiffVersion } from "./profile-diff";
import {
  ProfileForm,
  hasProfileErrors,
  lowSections,
  profileErrors,
  profileSections,
} from "./profile-form";
import { useReturnFocus } from "./return-focus";
import type { ProfileFields } from "./types";

// A saved version (or the draft). `fields` may be left out of a version and fetched with
// `loadVersion` when it is compared; without `savedBy` the caption and rows name nobody.
export type EditorVersion = {
  version: number;
  savedAt: string;
  savedBy?: string;
  note: string | null;
  fields?: ProfileFields;
};
export type EditorDraft = Omit<EditorVersion, "version" | "fields"> & {
  fields: ProfileFields;
  source?: "website" | "instagram"; // where its changes come from; the website when left out
};
// A newer version saved while editing: what the Dialog says, and its fields when known.
export type EditorConflict = {
  version: number;
  title: string;
  lead: string;
  fields?: ProfileFields;
};
export type SaveResult = { saved: number } | { conflict: EditorConflict } | "error";
export type EditorLoad = "ready" | "loading" | "error";

type View = { kind: "form" } | { kind: "compare"; from: string; to: string; draft: boolean };
type Base = { version: number; fields: ProfileFields };

const HEX = /^#[0-9a-f]{6}$/i;
const vid = (version: number) => `v${version}`;
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

// The brand profile editor (FR-M1, FR-B5). Versions, the draft and every save come in as props
// and async callbacks, so the prototype simulates them and the real page calls the API. The
// editor toasts saves and drafts; the caller toasts what a re-crawl found. `children` is the
// prototype's Prototype states pill.
export function ProfileEditor({
  brand,
  basePath,
  photos,
  timezone,
  load,
  onRetry,
  current,
  versions,
  draft,
  loadVersion,
  save,
  acceptDraft,
  discardDraft,
  recrawl,
  onRecrawl,
  hideLogo,
  voice,
  children,
}: {
  brand: HeaderBrand;
  basePath: string;
  photos: SheetPhoto[];
  timezone: string;
  load: EditorLoad;
  onRetry: () => void;
  current: (EditorVersion & { fields: ProfileFields }) | null; // null only while not ready
  versions: EditorVersion[]; // oldest first
  draft: EditorDraft | null;
  loadVersion?: (version: number) => Promise<ProfileFields | null>;
  // `saved` is the version the edits started from (`baseVersion`); diff against it.
  save: (fields: ProfileFields, saved: ProfileFields, baseVersion: number) => Promise<SaveResult>;
  acceptDraft: () => Promise<number | null>; // the new version, null when it failed
  discardDraft: () => Promise<boolean>;
  recrawl: number | null; // percent while a re-crawl runs
  onRecrawl?: () => void; // without it there is no Re-crawl website
  hideLogo?: boolean;
  voice?: React.ReactNode; // the VoicePanel, below the sections
  children?: React.ReactNode;
}) {
  const { show: toast } = useToast();
  // Edits keep the version they started from: a save diffs against it and sends it as its base,
  // so a newer version that arrives meanwhile (a refetch) meets the conflict check, not an undo.
  const [edits, setEditState] = React.useState<{ fields: ProfileFields; from: Base } | null>(null);
  const [open, setOpen] = React.useState<string[]>([]);
  const [showErrors, setShowErrors] = React.useState(false);
  const [view, setView] = React.useState<View>({ kind: "form" });
  const [versionsOpen, setVersionsOpen] = React.useState(false);
  const [discardOpen, setDiscardOpen] = React.useState(false);
  const [discardDraftOpen, setDiscardDraftOpen] = React.useState(false);
  const [conflict, setConflict] = React.useState<EditorConflict | null>(null);
  const [conflictOpen, setConflictOpen] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  // Fields of versions fetched for a compare (or met in a conflict).
  const [loaded, setLoaded] = React.useState<Record<number, ProfileFields>>({});
  const formRef = React.useRef<HTMLDivElement>(null);
  const compareHeading = React.useRef<HTMLHeadingElement>(null);
  const versionsButton = React.useRef<HTMLButtonElement>(null);
  const reviewDraftButton = React.useRef<HTMLButtonElement>(null);
  // The button that opened the compare view, so Back to profile returns to it.
  const openedFrom = React.useRef<React.RefObject<HTMLButtonElement | null> | null>(null);
  const returnFocus = useReturnFocus();

  const base: Base | null = edits?.from ?? current;
  const setEdits = (next: ProfileFields | null) =>
    setEditState(next && base ? { fields: next, from: base } : null);
  const fields = edits?.fields ?? current?.fields ?? null;
  const dirty = edits !== null && !same(edits.fields, edits.from.fields);
  const errors = showErrors && fields ? profileErrors(fields) : {};
  const barShown = load === "ready" && view.kind === "form" && dirty;
  const comparing = view.kind === "compare";
  const day = (iso: string, f = "d MMM") => formatInTimeZone(iso, timezone, f);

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

  const known = (version: number) =>
    (current?.version === version ? current.fields : undefined) ??
    versions.find((v) => v.version === version)?.fields ??
    loaded[version];

  const committed = (message: string) => {
    setEdits(null);
    setShowErrors(false);
    setOpen([]);
    toast({ title: message, variant: "success" });
  };
  const failed = () =>
    toast({
      variant: "error",
      title: "Couldn't save changes",
      description: "Check your connection and try again.",
    });

  const store = async (edited: ProfileFields, from: Base, baseVersion: number) => {
    setSaving(true);
    const result = await save(edited, from.fields, baseVersion);
    setSaving(false);
    if (result === "error") return failed();
    if ("conflict" in result) {
      const { fields: theirs, version } = result.conflict;
      if (theirs) setLoaded((l) => ({ ...l, [version]: theirs }));
      setConflict(result.conflict);
      returnFocus.remember();
      return setConflictOpen(true);
    }
    setConflict(null);
    committed(`Saved as version ${result.saved}`);
  };

  const submit = (edited: ProfileFields, from: Base) => {
    const errs = profileErrors(edited);
    if (hasProfileErrors(errs)) {
      setShowErrors(true);
      // Open the sections that hold an error, then focus the first one.
      const bad = [errs.name && "basics", errs.colours && "look"].filter(Boolean) as string[];
      setOpen([...new Set([...open, ...bad])]);
      setTimeout(() => formRef.current?.querySelector<HTMLElement>("[aria-invalid=true]")?.focus());
      return;
    }
    void store(edited, from, from.version);
  };

  // Compares a version with `to`, fetching its fields first when they are not here yet.
  const compare = async (
    version: number,
    to: string,
    opener: React.RefObject<HTMLButtonElement | null> | null,
  ) => {
    let theirs: ProfileFields | undefined = known(version);
    if (!theirs && loadVersion) {
      theirs = (await loadVersion(version)) ?? undefined;
      if (theirs) setLoaded((l) => ({ ...l, [version]: theirs! }));
    }
    if (!theirs)
      return toast({
        variant: "error",
        title: "Couldn't load that version",
        description: "Check your connection and try again.",
      });
    openedFrom.current = opener;
    setView({ kind: "compare", from: vid(version), to, draft: false });
  };

  const listed = new Set(versions.map((v) => v.version));
  const compareEntries: DiffVersion[] = [
    ...versions.flatMap((v) => {
      const f = known(v.version);
      return f ? [{ id: vid(v.version), label: `Version ${v.version}`, fields: f }] : [];
    }),
    ...Object.entries(loaded)
      .filter(([v]) => !listed.has(Number(v)))
      .map(([v, f]) => ({ id: vid(Number(v)), label: `Version ${v}`, fields: f })),
    ...(draft ? [{ id: "draft", label: "Draft", fields: draft.fields }] : []),
    ...(dirty && fields ? [{ id: "mine", label: "Your changes", fields }] : []),
  ];

  const fromInstagram = draft?.source === "instagram";
  const website = brand.website ?? "the website";
  const byline = (v: { savedAt: string; savedBy?: string }) =>
    v.savedBy ? `${day(v.savedAt)}, ${v.savedBy}` : day(v.savedAt);

  let caption: React.ReactNode = null;
  if (load === "loading") caption = <Skeleton className="h-4 w-72 max-w-full" />;
  else if (current)
    caption = `Version ${current.version}, saved ${day(current.savedAt)}${current.savedBy ? ` by ${current.savedBy}` : ""}`;

  const title = (
    <BrandTitle
      title="Brand profile"
      className="max-w-3xl"
      caption={caption}
      actions={
        load === "ready" && (
          <>
            {onRecrawl && (
              <Button variant="secondary" loading={recrawl !== null} onClick={onRecrawl}>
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
  const sheet = fields && (
    <BrandSheet
      name={fields.name.value}
      tagline={fields.tagline.value}
      logo={fields.logo.value}
      colours={fields.colours.value.filter((c) => HEX.test(c))}
      fonts={fields.fonts.value}
      photos={photos}
    />
  );

  let body: React.ReactNode;
  if (load === "error")
    body = (
      <Banner
        variant="danger"
        title="Couldn't load the profile"
        description="Check your connection and try again."
        action={
          <Button variant="secondary" size="sm" onClick={onRetry}>
            Try again
          </Button>
        }
      />
    );
  else if (load === "loading" || !current || !fields)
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
                onClick={async () => {
                  setView({ kind: "form" }); // before the draft goes
                  const version = await acceptDraft();
                  if (version === null) return failed();
                  committed(`Draft accepted. It's now version ${version}.`);
                }}
              >
                Accept draft
              </Button>
            </div>
          )}
        </div>
      </div>
    );
  else {
    const from = base ?? current;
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
          <Button loading={saving} onClick={() => submit(fields, from)}>
            Save changes
          </Button>
        </div>
      </div>
    );
    body = (
      <div className="flex flex-col gap-12">
        {sheet}
        <div className="grid gap-12 xl:grid-cols-[200px_minmax(0,48rem)]">
          <SectionIndex flagged={lowSections(fields, from.fields)} />
          <div ref={formRef} className="flex min-w-0 flex-col gap-8">
            <ProfileForm
              fields={fields}
              saved={from.fields}
              errors={errors}
              onChange={setEdits}
              open={open}
              onOpenChange={setOpen}
              hideLogo={hideLogo}
            />
            {voice}
            {saveBar}
          </div>
        </div>
      </div>
    );
  }

  const ready = load === "ready" && current;
  return (
    <div
      className={cn(
        "flex flex-col gap-8",
        // The pill rises above the save bar.
        barShown && "[--bottom-bar:calc(124px+env(safe-area-inset-bottom))] lg:[--bottom-bar:84px]",
      )}
    >
      <BrandHeader basePath={basePath} brand={brand} current="profile" />
      <div className="flex flex-col gap-6">
        {title}
        {ready && draft && view.kind === "form" && (
          <Banner
            title={fromInstagram ? "Your Instagram suggests changes" : "A re-crawl found changes"}
            description={`We read ${fromInstagram ? "your latest posts" : `${website} again`} on ${day(draft.savedAt)}. Review the draft before it replaces your profile.`}
            action={
              <Button
                ref={reviewDraftButton}
                variant="secondary"
                size="sm"
                onClick={() => {
                  openedFrom.current = reviewDraftButton;
                  setView({ kind: "compare", from: vid(ready.version), to: "draft", draft: true });
                }}
              >
                Review draft
              </Button>
            }
          />
        )}
        {ready && recrawl !== null && (
          <Banner
            title={`Re-crawling ${website}`}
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
          {current && (
            <ul className="flex flex-col">
              {draft && (
                <li className="flex min-h-16 flex-col gap-1 border-b py-3 first:pt-0 last:border-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-body font-medium">Draft</span>
                    <Badge variant="accent">Draft</Badge>
                  </div>
                  <span className="text-caption text-muted-foreground">{byline(draft)}</span>
                  {draft.note && draft.note !== draft.savedBy && (
                    <span className="text-caption text-muted-foreground">{draft.note}</span>
                  )}
                  <Button
                    variant="secondary"
                    size="sm"
                    className="mt-2 w-fit"
                    onClick={() => {
                      openedFrom.current = versionsButton;
                      setVersionsOpen(false);
                      setView({
                        kind: "compare",
                        from: vid(current.version),
                        to: "draft",
                        draft: true,
                      });
                    }}
                  >
                    Compare with current
                  </Button>
                </li>
              )}
              {[...versions].reverse().map((v) => {
                const isCurrent = v.version === current.version;
                return (
                  <li
                    key={v.version}
                    className="flex min-h-16 flex-col gap-1 border-b py-3 first:pt-0 last:border-0"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-body font-medium">{`Version ${v.version}`}</span>
                      {isCurrent && <Badge>Current</Badge>}
                    </div>
                    <span className="text-caption text-muted-foreground">{byline(v)}</span>
                    {v.note && v.note !== v.savedBy && (
                      <span className="text-caption text-muted-foreground">{v.note}</span>
                    )}
                    {!isCurrent && (
                      <Button
                        variant="secondary"
                        size="sm"
                        className="mt-2 w-fit"
                        onClick={() => {
                          setVersionsOpen(false);
                          void compare(v.version, vid(current.version), versionsButton);
                        }}
                      >
                        Compare with current
                      </Button>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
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
                setEdits(null);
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
              {`The changes from ${fromInstagram ? "your Instagram posts" : "the re-crawl"} will be lost.`}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={async () => {
                setView({ kind: "form" }); // before the draft goes
                if (!(await discardDraft())) return failed();
                toast({ title: "Draft discarded" });
              }}
            >
              Discard draft
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <Dialog open={conflictOpen} onOpenChange={setConflictOpen}>
        {conflict && (
          <DialogContent onCloseAutoFocus={closeAutoFocus}>
            <DialogHeader>
              <DialogTitle>{conflict.title}</DialogTitle>
              <DialogDescription>{conflict.lead}</DialogDescription>
            </DialogHeader>
            <DialogFooter>
              <Button
                variant="secondary"
                onClick={() => {
                  setConflictOpen(false);
                  void compare(conflict.version, "mine", null);
                }}
              >
                Compare versions
              </Button>
              <Button
                onClick={() => {
                  setConflictOpen(false);
                  if (fields && base) void store(fields, base, conflict.version);
                }}
              >
                {`Save my changes as version ${conflict.version + 1}`}
              </Button>
            </DialogFooter>
          </DialogContent>
        )}
      </Dialog>

      {children}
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
