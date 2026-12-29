/* eslint-disable @next/next/no-img-element -- previews of just-picked files */
"use client";

import * as React from "react";
import Link from "next/link";
import { flushSync } from "react-dom";
import { Check, CircleAlert, Link2Off, X } from "lucide-react";
import { ThemeMenu } from "@/components/shell/theme-menu";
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
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { FieldDescription, FieldError } from "@/components/ui/field";
import { TryAgainBanner } from "@/components/post/post-detail";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { cn, initials } from "@/lib/utils";
import { BrandSheet, type SheetForming, type SheetPhoto } from "./brand-sheet";
import { CalendarPreview, zoneName } from "./calendar-preview";
import { PhotoRequestForm, type PhotoRequestAsk, type SentRequest } from "./photo-request-form";
import {
  ProfileForm,
  hasProfileErrors,
  isLow,
  profileErrors,
  profileSections,
} from "./profile-form";
import { useReturnFocus } from "./return-focus";
import { StrategyForm, hasStrategyErrors, strategyErrors } from "./strategy-form";
import {
  PillarSuggestionBanner,
  StrategyLoadError,
  StrategySkeleton,
  type StrategyLoad,
} from "./strategy-screen";
import {
  industries,
  platform,
  platforms,
  type CalendarSlot,
  type PillarSuggestion,
  type Platform,
  type ProfileFields,
  type Shot,
  type Strategy,
} from "./types";

export type WizardPath = "website" | "none";
type Path = WizardPath;
export type ReadOutcome = "ok" | "invalid" | "error";
// `lead` replaces the kind's explanation (the prototype counts the pages read).
export type WizardFailure = { kind: "bad_url" | "blocked" | "timeout" | "other"; lead?: string };
// What the Reading step shows. `forming` holds the sheet's parts not found yet; `found` and
// `pages.paths` are the detail the prototype simulates; `profile` is the result once done.
export type WizardCrawl = {
  url: string;
  done: boolean;
  failure: WizardFailure | null;
  sheet: {
    name: string;
    tagline: string;
    logo: string | null;
    colours: string[];
    fonts: string[];
    photos: SheetPhoto[];
  };
  forming?: SheetForming;
  pages: { value: number; label: string; paths?: string[] };
  found?: { groups: string[]; ready: number };
  announce: string;
  profile: ProfileFields | null;
};
export type WizardBusiness = {
  name: string;
  description: string;
  industry: string;
  files: { name: string; url: string; file: File }[];
};
// The Strategy, Accounts and First calendar content. Without it those steps are not available.
export type WizardPlan = {
  strategy: Strategy;
  handles: Record<Platform, string>;
  slots: CalendarSlot[];
  timezone: string;
  start: string;
};
// The Strategy step without `plans`: the caller loads (from `onOpen`, when the step is first
// reached), suggests pillars and saves.
export type WizardStrategy = {
  onOpen: () => void;
  load: StrategyLoad;
  value: Strategy | null; // null only while not ready
  onChange: (value: Strategy) => void;
  onRetry: () => void;
  suggestion: PillarSuggestion;
  onSuggest: () => void;
  save: (value: Strategy) => Promise<boolean>; // false when it failed (and said so)
};
// The First calendar without `plans`: nothing planned (no strategy saved), planning, failed, or
// the plan of `weeks` weeks from `start` (ISO) in `timezone`; `held` while the drafts wait for the owner's photos.
export type WizardCalendar =
  | { state: "none" }
  | { state: "planning"; progress: number }
  | { state: "failed"; onRetry: () => void }
  | {
      state: "ready";
      slots: CalendarSlot[];
      timezone: string;
      start: string;
      weeks: number;
      held: boolean;
    };
// The Accounts step without `plans`, on the caller's social accounts (FR-H8). `onOpen` runs on
// every arrival and returns the cleanup for leaving; `onConnect` runs inside the click.
export type WizardAccounts = {
  load: "loading" | "failed" | "ready"; // "loading" only while there are no rows yet
  items: {
    platform: Platform;
    status: "connected" | "disconnected" | "not_connected";
    handle: string | null;
  }[]; // API order
  problem: { message: string; retry: boolean } | null; // the sync's warning
  pending: Platform | null; // the Connect whose request is running
  onOpen: () => () => void;
  onConnect: (platform: Platform) => void;
  onRetry: () => Promise<boolean>; // the list's Try again
  onSyncRetry: () => Promise<boolean>; // the warning Banner's Try again
};
// The Voice step (FR-N4): one idea in three tones to pick from. `onOpen` runs on every arrival and
// has them written when there are none yet; `save` keeps the picked, perhaps edited, caption.
export type WizardVoice = {
  load: "loading" | "failed" | "ready";
  idea: string;
  captions: { tone: string; caption: string }[];
  onOpen: () => void;
  onMore: () => void; // three others; also the failed state's Try again
  save: (caption: string) => Promise<boolean>; // false when it failed (and said so)
};
export type WizardPhotos = { email: string; whatsapp?: boolean; shots: Shot[]; pin?: string };
export type WizardAsk = PhotoRequestAsk & { brandName: string; vertical: string };

type Step =
  | "website"
  | "crawl"
  | "profile"
  | "business"
  | "strategy"
  | "voice"
  | "accounts"
  | "photos"
  | "calendar";

const stepNames: Record<Path, [Step[], string][]> = {
  website: [
    [["website", "crawl"], "Website"],
    [["profile"], "Profile"],
    [["strategy"], "Strategy"],
    [["voice"], "Voice"],
    [["accounts"], "Accounts"],
    [["photos"], "Photos"],
    [["calendar"], "First calendar"],
  ],
  none: [
    [["business"], "Your business"],
    [["strategy"], "Strategy"],
    [["voice"], "Voice"],
    [["accounts"], "Accounts"],
    [["photos"], "Photos"],
    [["calendar"], "First calendar"],
  ],
};
const back: Partial<Record<Step, Step>> = {
  profile: "website",
  business: "website",
  voice: "strategy",
  accounts: "voice",
  photos: "accounts",
  calendar: "photos",
};
// Wide steps: the reading moment and the agenda.
const wide: Step[] = ["crawl", "calendar"];

const PARTNER_PROBLEM = "Couldn't check with our publishing partner";
const BAD_ADDRESS = "That doesn't look like a web address. Try something like yourbusiness.com.";

// The onboarding wizard (FR-M1). The crawl, saves and photo requests come in as props and async
// callbacks, so the prototype simulates them and the real page calls the API. `children` is the
// prototype's Prototype states pill, given a way to fill in the address.
export function OnboardingWizard({
  crawl,
  read,
  cancel,
  retry,
  saveProfile,
  saveBusiness,
  photos,
  sendPhotos,
  skipPhotos,
  plans,
  strategySteps,
  voiceSteps,
  accountsSteps,
  firstCalendars,
  finish,
  basePath,
  hideLogo,
  children,
}: {
  crawl: WizardCrawl | null;
  read: (address: string) => Promise<ReadOutcome>;
  cancel: () => void;
  retry: () => void;
  // Each answers false when it failed (and said so); the step then stays.
  saveProfile?: (fields: ProfileFields, saved: ProfileFields) => Promise<boolean>;
  saveBusiness?: (business: WizardBusiness) => Promise<boolean>;
  photos: Record<Path, WizardPhotos>;
  sendPhotos: (path: Path, ask: WizardAsk) => Promise<SentRequest | string>;
  // "Skip for now" on Photos; answers like the saves. Without it, Skip moves on at once.
  skipPhotos?: (path: Path) => Promise<boolean>;
  plans?: Record<Path, WizardPlan>;
  strategySteps?: Record<Path, WizardStrategy>;
  voiceSteps: Record<Path, WizardVoice>;
  accountsSteps?: Record<Path, WizardAccounts>;
  firstCalendars?: Record<Path, WizardCalendar>;
  finish: Record<Path, { label: string; href: string }>;
  basePath: string;
  hideLogo?: boolean;
  children?: (address: { fill: (url: string) => void; focus: () => void }) => React.ReactNode;
}) {
  const { show: toast } = useToast();
  const [path, setPath] = React.useState<Path>("website");
  const [step, setStep] = React.useState<Step>("website");
  const [url, setUrl] = React.useState("");
  const [urlError, setUrlError] = React.useState<string | null>(null);
  const [readError, setReadError] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const saved = crawl?.profile ?? null;
  const [edits, setEdits] = React.useState<ProfileFields | null>(null);
  const profile = edits ?? saved;
  const failure = step === "crawl" ? (crawl?.failure ?? null) : null;
  const view = failure ? "failed" : step;
  const finishedUrl = crawl?.done ? crawl.url : null;
  const [profileOpen, setProfileOpen] = React.useState<string[]>([]);
  const [profileShowErrors, setProfileShowErrors] = React.useState(false);
  const [business, setBusiness] = React.useState<WizardBusiness>({
    name: "",
    description: "",
    industry: "",
    files: [],
  });
  const [businessShowErrors, setBusinessShowErrors] = React.useState(false);
  const [strategies, setStrategies] = React.useState({
    website: plans?.website.strategy,
    none: plans?.none.strategy,
  });
  const [strategyShowErrors, setStrategyShowErrors] = React.useState(false);
  // What the live Strategy step saved on Continue, per path: it picks the Accounts rows.
  const [savedStrategies, setSavedStrategies] = React.useState<Partial<Record<Path, Strategy>>>({});
  // The picked caption per path, with the words it was picked for: others being written clear it.
  const [picks, setPicks] = React.useState<Partial<Record<Path, { from: string; text: string }>>>(
    {},
  );
  const [connected, setConnected] = React.useState<Record<Path, Platform[]>>({
    website: [],
    none: [],
  });
  const [connecting, setConnecting] = React.useState<Platform | null>(null);
  const [sent, setSent] = React.useState<Record<Path, SentRequest | null>>({
    website: null,
    none: null,
  });
  const [sending, setSending] = React.useState(false); // "Send link" on Photos runs
  const [skipping, setSkipping] = React.useState(false); // "Skip for now" on Photos runs
  const [exitOpen, setExitOpen] = React.useState(false);
  const h1 = React.useRef<HTMLHeadingElement>(null);
  const urlInput = React.useRef<HTMLInputElement>(null);
  const fileInput = React.useRef<HTMLInputElement>(null);
  const formRef = React.useRef<HTMLDivElement>(null);
  const cancelButton = React.useRef<HTMLButtonElement>(null);
  const skipButton = React.useRef<HTMLButtonElement>(null);
  const skipInFlight = React.useRef(false);
  const stepVisit = React.useRef(0);
  const focusUrl = React.useRef(false);
  const mounted = React.useRef(false);
  const returnFocus = useReturnFocus();

  const plan = plans?.[path];
  const strategy = strategies[path];
  const live = strategy ? undefined : strategySteps?.[path];
  const liveValue = live?.load === "ready" ? live.value : null;
  const firstCalendar = plan ? undefined : firstCalendars?.[path];
  const openStrategy = live?.onOpen;
  React.useEffect(() => {
    if (step === "strategy") openStrategy?.();
  }, [step, openStrategy]);
  const voice = voiceSteps[path];
  const captions = voice.load === "ready" ? voice.captions : [];
  const pick = captions.some((c) => c.caption === picks[path]?.from) ? picks[path]! : null;
  const openVoice = voice.onOpen;
  React.useEffect(() => {
    if (step === "voice") openVoice();
  }, [step, openVoice]);
  // The button goes while they are written, so focus moves to the heading.
  const moreCaptions = () => {
    voice.onMore();
    h1.current?.focus();
  };
  const chosen = platforms.filter((p) => strategy?.cadence[p.id]);
  const accounts = plan ? undefined : accountsSteps?.[path];
  const openAccounts = accounts?.onOpen;
  React.useEffect(() => {
    if (step === "accounts" && openAccounts) return openAccounts();
  }, [step, openAccounts]);

  // Leaving a step ends the visit, so a skip or a save that answers later moves nothing.
  React.useEffect(() => {
    stepVisit.current += 1;
  }, [step]);

  // Focus the step heading on every step change (or the address, after a failed crawl). While
  // the site is read, focus waits on Cancel, next to Review profile; the live region narrates.
  React.useEffect(() => {
    if (!mounted.current) {
      mounted.current = true;
      return;
    }
    if (view === "crawl") cancelButton.current?.focus();
    else if (focusUrl.current) {
      focusUrl.current = false;
      urlInput.current?.focus();
      urlInput.current?.select();
    } else h1.current?.focus();
  }, [view]);

  // A new read starts from what it finds: earlier profile edits go.
  const reading = () => {
    setEdits(null);
    setProfileOpen([]);
    setStep("crawl");
  };

  const address = url
    .trim()
    .replace(/^https?:\/\//, "")
    .replace(/\/$/, "");
  const submitWebsite = async () => {
    if (!address) return setUrlError("Enter your website address.");
    if (!address.includes(".") || /\s/.test(address)) return setUrlError(BAD_ADDRESS);
    setUrlError(null);
    setReadError(false);
    if (address === finishedUrl) return setStep("profile");
    setBusy(true);
    const outcome = await read(address);
    setBusy(false);
    if (outcome === "invalid") setUrlError(BAD_ADDRESS);
    else if (outcome === "error") setReadError(true);
    else reading();
  };

  const withoutWebsite = () => {
    setPath("none");
    setStep("business");
  };

  const businessErrors = businessShowErrors
    ? {
        name: business.name.trim() ? undefined : "Enter your business name.",
        description: business.description.trim()
          ? undefined
          : "Describe what you do in a sentence or two.",
        industry: business.industry ? undefined : "Choose an industry.",
      }
    : {};

  const next = async () => {
    if (step === "website") return submitWebsite();
    if (step === "crawl") return setStep("profile");
    if (step === "profile" && profile && saved) {
      const errs = profileErrors(profile);
      if (hasProfileErrors(errs)) {
        // Open the sections that hold an error and focus the first one.
        setProfileShowErrors(true);
        const bad = [errs.name && "basics", errs.colours && "look"].filter(Boolean) as string[];
        setProfileOpen([...new Set([...profileOpen, ...bad])]);
        setTimeout(() =>
          formRef.current?.querySelector<HTMLElement>("[aria-invalid=true]")?.focus(),
        );
        return;
      }
      if (saveProfile) {
        setBusy(true);
        const ok = await saveProfile(profile, saved);
        setBusy(false);
        if (!ok) return;
        setEdits(null); // the saved version now holds them
      }
      // Open sections close; what was typed in them is kept.
      setProfileOpen([]);
      return setStep("strategy");
    }
    if (step === "business") {
      const ok = business.name.trim() && business.description.trim() && business.industry;
      if (!ok) {
        setBusinessShowErrors(true);
        const first = !business.name.trim()
          ? "wizard-name"
          : !business.description.trim()
            ? "wizard-what"
            : "wizard-industry";
        setTimeout(() => document.getElementById(first)?.focus());
        return;
      }
      if (saveBusiness) {
        setBusy(true);
        const done = await saveBusiness(business);
        setBusy(false);
        if (!done) return;
      }
      return setStep("strategy");
    }
    if (step === "strategy") {
      const value = strategy ?? liveValue;
      if (value && hasStrategyErrors(strategyErrors(value))) {
        // Show the first error: focus its field, or bring a section's error into view.
        setStrategyShowErrors(true);
        setTimeout(() => {
          const bad = formRef.current?.querySelector<HTMLElement>(
            "[aria-invalid=true], [data-slot=field-error]",
          );
          bad?.scrollIntoView({ block: "center" });
          if (bad?.matches("[aria-invalid=true]")) bad.focus();
        });
        return;
      }
      if (live && liveValue) {
        setBusy(true);
        const ok = await live.save(liveValue);
        setBusy(false);
        if (!ok) return;
        setSavedStrategies((s) => ({ ...s, [path]: liveValue }));
      }
      return setStep("voice");
    }
    if (step === "voice") {
      const caption = pick?.text.trim();
      if (!caption) return;
      const visit = stepVisit.current;
      setBusy(true);
      const ok = await voice.save(caption);
      setBusy(false);
      if (ok && visit === stepVisit.current) setStep("accounts");
      return;
    }
    if (step === "accounts") return setStep("photos");
    if (step === "photos") return setStep("calendar");
  };

  const skipStep = async () => {
    if (step === "voice") return setStep("accounts");
    if (step === "accounts") return setStep("photos");
    if (!skipPhotos) return setStep("calendar");
    if (skipInFlight.current) return;
    skipInFlight.current = true;
    const visit = stepVisit.current;
    setSkipping(true);
    const ok = await skipPhotos(path);
    skipInFlight.current = false;
    // Rendered at once, so the button is enabled again before it gets focus back.
    flushSync(() => setSkipping(false));
    if (visit !== stepVisit.current) return;
    if (ok) setStep("calendar");
    else skipButton.current?.focus();
  };

  const goBack = () => {
    if (step === "business") setPath("website");
    setStep(step === "strategy" ? (path === "website" ? "profile" : "business") : back[step]!);
  };

  const names = stepNames[path];
  const index = names.findIndex(([keys]) => keys.includes(step));
  const stepCaption = `Step ${index + 1} of ${names.length}`;

  const lowKeys =
    profile && saved
      ? (Object.keys(profile) as (keyof ProfileFields)[]).filter((k) => isLow(profile, saved, k))
      : [];

  const connect = (p: Platform, on: boolean) =>
    setConnected({
      ...connected,
      [path]: on ? [...connected[path], p] : connected[path].filter((x) => x !== p),
    });
  const platformName = (p: Platform) => platforms.find((x) => x.id === p)!.name;
  // Close the partner window and put focus on the row's button at once (Connect becomes
  // Disconnect), so the next Tab starts from the row, not from where the window was.
  const closeConnect = (p: Platform, on: boolean) => {
    flushSync(() => {
      if (on) connect(p, true);
      setConnecting(null);
    });
    document.getElementById(`wizard-account-action-${p}`)?.focus();
  };

  const showMe = () => {
    const key = lowKeys[0];
    const section = profileSections.find((s) => s.keys.includes(key))!;
    if (!profileOpen.includes(section.id)) setProfileOpen([...profileOpen, section.id]);
    setTimeout(() => {
      const block = document.getElementById(`field-${key}`);
      block?.scrollIntoView({ block: "center" });
      block?.querySelector<HTMLElement>("input, textarea, button[role=combobox]")?.focus();
    });
  };

  const sheetOf = (fields: ProfileFields) => ({
    name: fields.name.value,
    tagline: fields.tagline.value,
    logo: fields.logo.value,
    colours: fields.colours.value.filter((c) => /^#[0-9a-f]{6}$/i.test(c)),
    fonts: fields.fonts.value,
    photos: crawl?.sheet.photos ?? [],
  });

  // Per step: heading, lead, content and the footer's actions.
  let title = "";
  let lead: React.ReactNode = null;
  let icon: React.ReactNode = null;
  let badge: React.ReactNode = null;
  let content: React.ReactNode = null;
  let primary: React.ReactNode = null;
  let secondary: React.ReactNode = null;
  let skip = false;

  const submitButton = (label: string, disabled = false) => (
    <Button type="submit" className="flex-1 lg:flex-none" disabled={disabled} loading={busy}>
      {label}
    </Button>
  );
  const unavailable = (
    <Banner
      title="Not available yet"
      description="We're still building this step. Skip it for now; you can set it up later."
    />
  );

  switch (view) {
    case "website":
      title = "What's your website?";
      lead = "We'll read it to learn your brand. It takes about a minute.";
      content = (
        <div className="flex flex-col items-start gap-4">
          {readError && (
            <Banner
              variant="danger"
              className="w-full"
              title="Something went wrong"
              description="Check your connection and try again."
            />
          )}
          <div className="flex w-full max-w-md flex-col gap-2">
            <Label htmlFor="wizard-url">Website</Label>
            <Input
              ref={urlInput}
              id="wizard-url"
              type="url"
              inputMode="url"
              autoComplete="url"
              placeholder="yourbusiness.com"
              value={url}
              aria-invalid={Boolean(urlError) || undefined}
              aria-describedby={urlError ? "wizard-url-error" : undefined}
              onChange={(e) => setUrl(e.target.value)}
            />
            {urlError && <FieldError id="wizard-url-error">{urlError}</FieldError>}
          </div>
          <Button type="button" variant="link" className="px-0" onClick={withoutWebsite}>
            I don&apos;t have a website
          </Button>
        </div>
      );
      primary = submitButton(address && address === finishedUrl ? "Continue" : "Read my website");
      break;

    case "crawl": {
      const c = crawl!;
      const found = c.found;
      title = c.done ? `We've read ${c.url}` : `Reading ${c.url}`;
      lead = c.done
        ? "Check the brand sheet, then review your profile."
        : "This takes about a minute. Watch your profile take shape.";
      content = (
        <div className="flex flex-col gap-8">
          <BrandSheet {...c.sheet} forming={c.forming} />
          <div className={cn("grid gap-8", found && "lg:grid-cols-2")}>
            <section className="flex flex-col gap-3">
              <div className="flex items-baseline justify-between gap-4">
                <h2 className="text-headline">Pages read</h2>
                <span className="text-caption text-muted-foreground tabular-nums">
                  {c.pages.label}
                </span>
              </div>
              <Progress value={c.pages.value} aria-label="Pages read" />
              {c.pages.paths && (
                <ul className="flex flex-col gap-1">
                  {c.pages.paths.map((p, i) => (
                    <li
                      key={p}
                      className={cn(
                        "text-caption",
                        i === 0 ? "text-foreground" : "text-muted-foreground",
                      )}
                    >
                      {p}
                    </li>
                  ))}
                </ul>
              )}
            </section>
            {found && (
              <section className="flex flex-col gap-3">
                <h2 className="text-headline">Found so far</h2>
                <ul className="grid gap-x-6 gap-y-2 sm:grid-cols-2 sm:grid-flow-col sm:grid-rows-4">
                  {found.groups.map((g, i) => (
                    <li key={g} className="flex items-center gap-2">
                      {i < found.ready ? (
                        <Check className="size-4 shrink-0 text-success" aria-hidden />
                      ) : (
                        <span
                          aria-hidden
                          className="size-4 shrink-0 rounded-full border border-input"
                        />
                      )}
                      <span
                        className={
                          i < found.ready ? "text-body" : "text-body text-muted-foreground"
                        }
                      >
                        {g}
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
          <p className="sr-only" aria-live="polite">
            {c.announce}
          </p>
        </div>
      );
      secondary = (
        <Button
          ref={cancelButton}
          type="button"
          variant="secondary"
          className="flex-1 lg:flex-none"
          onClick={() => {
            cancel();
            setStep("website");
          }}
        >
          Cancel
        </Button>
      );
      primary = submitButton("Review profile", !c.done);
      break;
    }

    case "failed": {
      const f = failure!;
      const at = crawl!.url;
      const again = f.kind === "timeout" || f.kind === "other";
      const copy = {
        bad_url: [
          `We couldn't find ${at}`,
          "Check the address for typos and try again.",
          "Edit address",
        ],
        blocked: [
          `${at} doesn't let us read it`,
          "The site blocks automated visitors. Try another address, or tell us about your business instead.",
          "Try another address",
        ],
        timeout: [
          `${at} took too long to answer`,
          "It stopped answering while we read it. Sites are sometimes slow, so try again.",
          "Try again",
        ],
        other: [
          `We couldn't read ${at}`,
          "Something went wrong on our side. Try again, or tell us about your business instead.",
          "Try again",
        ],
      }[f.kind];
      icon =
        f.kind === "bad_url" ? (
          <Link2Off className="size-12 text-destructive" aria-hidden />
        ) : (
          <CircleAlert className="size-12 text-warning" aria-hidden />
        );
      title = copy[0];
      lead = f.lead ?? copy[1];
      content = (
        <div className="flex flex-col gap-2 sm:flex-row">
          <Button
            type="button"
            onClick={() => {
              if (again) {
                retry();
                return reading();
              }
              focusUrl.current = true;
              setStep("website");
            }}
          >
            {copy[2]}
          </Button>
          <Button type="button" variant="secondary" onClick={withoutWebsite}>
            Continue without a website
          </Button>
        </div>
      );
      break;
    }

    case "profile":
      if (!profile || !saved) break;
      title = "Check your brand profile";
      lead = "This is what we learned. Fix anything that's off; you can change it later too.";
      content = (
        <div ref={formRef} className="flex flex-col gap-8">
          <BrandSheet {...sheetOf(profile)} />
          {lowKeys.length > 0 && (
            <Banner
              variant="warning"
              title={`${lowKeys.length} ${lowKeys.length === 1 ? "field needs" : "fields need"} a look`}
              description="We weren't sure about these. Check them before you continue."
              action={
                <Button type="button" variant="secondary" size="sm" onClick={showMe}>
                  Show me
                </Button>
              }
            />
          )}
          <ProfileForm
            fields={profile}
            saved={saved}
            errors={profileShowErrors ? profileErrors(profile) : {}}
            onChange={setEdits}
            open={profileOpen}
            onOpenChange={setProfileOpen}
            hideLogo={hideLogo}
          />
        </div>
      );
      primary = submitButton("Continue");
      break;

    case "business":
      title = "Tell us about your business";
      lead = "A few lines are enough. You can add more later.";
      content = (
        <div className="flex max-w-md flex-col gap-6">
          <div className="flex flex-col gap-2">
            <Label htmlFor="wizard-name">Business name</Label>
            <Input
              id="wizard-name"
              value={business.name}
              aria-invalid={Boolean(businessErrors.name) || undefined}
              aria-describedby={businessErrors.name ? "wizard-name-error" : undefined}
              onChange={(e) => setBusiness({ ...business, name: e.target.value })}
            />
            {businessErrors.name && (
              <FieldError id="wizard-name-error">{businessErrors.name}</FieldError>
            )}
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="wizard-what">What you do</Label>
            <Textarea
              id="wizard-what"
              value={business.description}
              aria-invalid={Boolean(businessErrors.description) || undefined}
              aria-describedby="wizard-what-help"
              onChange={(e) => setBusiness({ ...business, description: e.target.value })}
            />
            {businessErrors.description ? (
              <FieldError id="wizard-what-help">{businessErrors.description}</FieldError>
            ) : (
              <FieldDescription id="wizard-what-help">
                Two or three sentences, as you&apos;d tell a new customer.
              </FieldDescription>
            )}
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="wizard-industry">Industry</Label>
            <Select
              value={business.industry}
              onValueChange={(industry) => setBusiness({ ...business, industry })}
            >
              <SelectTrigger
                id="wizard-industry"
                aria-invalid={Boolean(businessErrors.industry) || undefined}
                aria-describedby={businessErrors.industry ? "wizard-industry-error" : undefined}
              >
                <SelectValue placeholder="Choose an industry" />
              </SelectTrigger>
              <SelectContent>
                {industries.map((i) => (
                  <SelectItem key={i.value} value={i.value}>
                    {i.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            {businessErrors.industry && (
              <FieldError id="wizard-industry-error">{businessErrors.industry}</FieldError>
            )}
          </div>
          <div className="flex flex-col gap-2" role="group" aria-labelledby="wizard-files-label">
            <div className="flex items-baseline gap-2">
              <Label id="wizard-files-label">Logo or photos</Label>
              <span className="text-caption text-muted-foreground">Optional</span>
            </div>
            <div className="flex min-h-22 items-center justify-center rounded-lg border-2 border-dashed border-input p-4">
              <Button type="button" variant="secondary" onClick={() => fileInput.current?.click()}>
                Choose files
              </Button>
            </div>
            <input
              ref={fileInput}
              type="file"
              multiple
              accept="image/*"
              className="hidden"
              onChange={(e) => {
                const files = Array.from(e.target.files ?? []).map((f) => ({
                  name: f.name,
                  url: URL.createObjectURL(f),
                  file: f,
                }));
                setBusiness({ ...business, files: [...business.files, ...files] });
                e.target.value = "";
              }}
            />
            {business.files.length > 0 && (
              <ul className="flex flex-wrap gap-3">
                {business.files.map((f, i) => (
                  <li key={f.url} className="relative">
                    <img src={f.url} alt={f.name} className="size-16 rounded-md object-cover" />
                    <Button
                      type="button"
                      variant="secondary"
                      size="icon"
                      className="absolute -top-3 -right-3 size-8 lg:size-8"
                      aria-label={`Remove ${f.name}`}
                      onClick={() =>
                        setBusiness({
                          ...business,
                          files: business.files.filter((_, j) => j !== i),
                        })
                      }
                    >
                      <X aria-hidden />
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      );
      primary = submitButton("Continue");
      break;

    case "strategy":
      title = "Choose how you'll post";
      if (live) {
        lead = "We proposed this from your profile. Change anything you like.";
        badge = liveValue?.proposed && <Badge variant="accent">Proposed</Badge>;
        content =
          live.load === "loading" ? (
            <StrategySkeleton />
          ) : live.load === "error" || !liveValue ? (
            <StrategyLoadError onRetry={live.onRetry} />
          ) : (
            <div ref={formRef} className="flex flex-col gap-8">
              <PillarSuggestionBanner suggestion={live.suggestion} onRetry={live.onSuggest} />
              {/* Locked while saving, so nothing typed meanwhile is lost. */}
              <fieldset disabled={busy} className="min-w-0">
                <StrategyForm
                  value={liveValue}
                  errors={strategyShowErrors ? strategyErrors(liveValue) : {}}
                  onChange={live.onChange}
                />
              </fieldset>
            </div>
          );
        // Until it loads there is nothing to save, so the way on is to skip.
        primary = submitButton(liveValue ? "Continue" : "Skip for now");
        break;
      }
      if (!strategy) {
        content = unavailable;
        primary = submitButton("Skip for now");
        break;
      }
      lead = "We proposed this from your profile. Change anything you like.";
      badge = strategy.proposed && <Badge variant="accent">Proposed</Badge>;
      content = (
        <div ref={formRef}>
          <StrategyForm
            value={strategy}
            errors={strategyShowErrors ? strategyErrors(strategy) : {}}
            onChange={(s) => setStrategies({ ...strategies, [path]: s })}
          />
        </div>
      );
      primary = submitButton("Continue");
      break;

    case "voice":
      title = "Which sounds most like you?";
      lead = "The same idea in three tones. Pick one and change any words; new posts follow it.";
      content =
        voice.load === "failed" ? (
          <Banner
            variant="danger"
            title="Couldn't write the captions"
            description="Try again, or skip this for now."
            action={
              <Button type="button" variant="secondary" size="sm" onClick={moreCaptions}>
                Try again
              </Button>
            }
          />
        ) : voice.load === "loading" ? (
          <div aria-busy="true" className="flex flex-col gap-3">
            <span className="sr-only">Writing three captions</span>
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-24 w-full rounded-lg" />
            ))}
          </div>
        ) : (
          <div className="flex flex-col items-start gap-6">
            <p className="text-caption text-muted-foreground">{`The idea: ${voice.idea}`}</p>
            <RadioGroup
              aria-label="Captions"
              className="w-full"
              value={pick?.from ?? ""}
              disabled={busy}
              onValueChange={(from) => setPicks({ ...picks, [path]: { from, text: from } })}
            >
              {captions.map((c) => (
                <RadioGroupItem
                  key={c.caption}
                  value={c.caption}
                  title={c.tone}
                  description={c.caption}
                />
              ))}
            </RadioGroup>
            {pick && (
              <div className="flex w-full flex-col gap-2">
                <Label htmlFor="wizard-voice">Your version</Label>
                <Textarea
                  id="wizard-voice"
                  rows={4}
                  maxLength={1000}
                  disabled={busy}
                  value={pick.text}
                  onChange={(e) =>
                    setPicks({ ...picks, [path]: { from: pick.from, text: e.target.value } })
                  }
                />
              </div>
            )}
            <Button type="button" variant="link" className="px-0" onClick={moreCaptions}>
              Show three others
            </Button>
          </div>
        );
      skip = true;
      primary = submitButton("Continue", !pick?.text.trim());
      break;

    case "accounts": {
      title = "Connect your accounts";
      if (accounts) {
        lead = "We post through our publishing partner. You can do this later in settings.";
        const picked = accounts.items.filter((i) => savedStrategies[path]?.cadence[i.platform]);
        const rows = picked.length ? picked : accounts.items;
        const focusTitle = () => h1.current?.focus();
        const problem = accounts.problem;
        content = (
          <div className="flex flex-col gap-4">
            {problem &&
              (problem.retry ? (
                <TryAgainBanner
                  variant="warning"
                  title={PARTNER_PROBLEM}
                  description={problem.message}
                  onRetry={accounts.onSyncRetry}
                  onRecovered={focusTitle}
                />
              ) : (
                <Banner variant="warning" title={PARTNER_PROBLEM} description={problem.message} />
              ))}
            {accounts.load === "failed" ? (
              <TryAgainBanner
                title="Couldn't load social accounts"
                description="Check your connection and try again."
                onRetry={accounts.onRetry}
                onRecovered={focusTitle}
              />
            ) : accounts.load === "loading" ? (
              <div aria-busy="true" className="flex flex-col gap-4">
                <span className="sr-only">Loading</span>
                {[0, 1, 2].map((i) => (
                  <div key={i} className="flex min-h-16 items-center gap-3">
                    <Skeleton className="size-10" />
                    <Skeleton className="h-5 w-40" />
                  </div>
                ))}
              </div>
            ) : (
              // Toasts move to the top on desktop here, clear of the footer's actions.
              <ul data-toasts="top" className="flex flex-col gap-4">
                {rows.map((r) => {
                  const p = platform(r.platform);
                  const pressed = accounts.pending === r.platform;
                  const disconnected = r.status === "disconnected";
                  return (
                    <li key={r.platform} className="flex min-h-16 items-center gap-3">
                      <span
                        aria-hidden
                        className="flex size-10 shrink-0 items-center justify-center rounded-md bg-secondary"
                      >
                        <p.Icon className="size-5" />
                      </span>
                      <div className="flex min-w-0 flex-1 flex-col">
                        <span id={`wizard-account-${p.id}`} className="text-body font-medium">
                          {p.name}
                        </span>
                        {r.status === "not_connected" ? (
                          <span className="text-caption text-muted-foreground">Not connected</span>
                        ) : (
                          <span className="flex flex-wrap items-center gap-2">
                            <span className="truncate text-caption text-muted-foreground">
                              {r.handle}
                            </span>
                            {disconnected ? (
                              <Badge variant="danger">Disconnected</Badge>
                            ) : (
                              <Badge variant="success">
                                <Check aria-hidden />
                                Connected
                              </Badge>
                            )}
                          </span>
                        )}
                      </div>
                      {r.status !== "connected" && (
                        <Button
                          type="button"
                          variant={disconnected ? "default" : "secondary"}
                          size="sm"
                          id={`wizard-account-action-${p.id}`}
                          aria-label={`${disconnected ? "Reconnect" : "Connect"} ${p.short}`}
                          loading={pressed}
                          disabled={accounts.pending !== null && !pressed}
                          onClick={() => accounts.onConnect(r.platform)}
                        >
                          {disconnected ? "Reconnect" : "Connect"}
                        </Button>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        );
        skip = true;
        primary = submitButton("Continue", !rows.some((r) => r.status === "connected"));
        break;
      }
      if (!plan) {
        content = unavailable;
        primary = submitButton("Skip for now");
        break;
      }
      lead = "We post through our publishing partner. You can do this later in settings.";
      content = (
        // Toasts move to the top on desktop here, clear of the footer's actions.
        <ul data-toasts="top" className="flex flex-col gap-4">
          {chosen.map((p) => {
            const on = connected[path].includes(p.id);
            return (
              <li key={p.id} className="flex min-h-16 items-center gap-3">
                <span
                  aria-hidden
                  className="flex size-10 shrink-0 items-center justify-center rounded-md bg-secondary"
                >
                  <p.Icon className="size-5" />
                </span>
                <div className="flex min-w-0 flex-1 flex-col">
                  <span id={`wizard-account-${p.id}`} className="text-body font-medium">
                    {p.name}
                  </span>
                  {on ? (
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-caption text-muted-foreground">
                        {plan.handles[p.id]}
                      </span>
                      <Badge variant="success">
                        <Check aria-hidden />
                        Connected
                      </Badge>
                    </span>
                  ) : (
                    <span className="text-caption text-muted-foreground">Not connected</span>
                  )}
                </div>
                {on ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    id={`wizard-account-action-${p.id}`}
                    aria-describedby={`wizard-account-${p.id}`}
                    onClick={() => {
                      connect(p.id, false);
                      toast({ title: `${p.name} disconnected` });
                    }}
                  >
                    Disconnect
                  </Button>
                ) : (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    id={`wizard-account-action-${p.id}`}
                    aria-label={`Connect ${p.name}`}
                    onClick={() => setConnecting(p.id)}
                  >
                    Connect
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      );
      skip = true;
      primary = submitButton("Continue", connected[path].length === 0);
      break;
    }

    case "photos": {
      const website = path === "website";
      const ask = {
        brandName: (website ? profile?.name.value : business.name) ?? "",
        vertical: (website ? profile?.industry.value.vertical : business.industry) ?? "",
      };
      title = "Ask for real photos";
      lead =
        "Real photos beat AI images. We'll text or email the owner a link; they pick photos from their phone.";
      content = (
        <PhotoRequestForm
          defaultEmail={photos[path].email}
          whatsapp={photos[path].whatsapp}
          shots={photos[path].shots}
          pin={photos[path].pin}
          basePath={basePath}
          sent={sent[path]}
          disabled={skipping}
          onSend={async (r) => {
            setSending(true);
            const answer = await sendPhotos(path, { ...r, ...ask });
            setSending(false);
            if (typeof answer === "string") return answer;
            setSent((s) => ({ ...s, [path]: answer }));
          }}
        />
      );
      // Once the link is sent, Continue is the only way forward.
      skip = !sent[path];
      primary = (
        <Button type="button" className="flex-1 lg:flex-none" disabled={!sent[path]} onClick={next}>
          Continue
        </Button>
      );
      break;
    }

    case "calendar": {
      title = firstCalendar ? "Your first weeks" : "Your first 4 weeks"; // a real plan may be longer
      primary = (
        <Button asChild className="flex-1 lg:flex-none">
          <Link href={finish[path].href}>{finish[path].label}</Link>
        </Button>
      );
      if (firstCalendar) {
        if (firstCalendar.state === "none")
          content = (
            <Banner
              title="Nothing planned yet"
              description="Save your strategy, then plan your calendar."
            />
          );
        else if (firstCalendar.state === "failed")
          content = (
            <Banner
              variant="danger"
              title="Couldn't plan your first weeks"
              description="Try again, or plan it later from the calendar."
              action={
                <Button type="button" variant="secondary" size="sm" onClick={firstCalendar.onRetry}>
                  Try again
                </Button>
              }
            />
          );
        else if (firstCalendar.state === "planning")
          content = (
            <section className="flex flex-col gap-3">
              <div className="flex items-baseline justify-between gap-4">
                <h2 className="text-headline">Planning posts</h2>
                <span className="text-caption text-muted-foreground tabular-nums">
                  {`${firstCalendar.progress} %`}
                </span>
              </div>
              <Progress value={firstCalendar.progress} aria-label="Planning posts" />
            </section>
          );
        else {
          lead = `${firstCalendar.slots.length} posts planned. Nothing is posted until you approve it.${
            firstCalendar.held
              ? " We'll write the drafts once the photos arrive, or when the link expires."
              : ""
          }`;
          content = (
            <div className="flex flex-col gap-6">
              <p className="-mt-6 text-caption text-muted-foreground">
                {`Times in ${zoneName(firstCalendar.timezone)}.`}
              </p>
              <CalendarPreview
                slots={firstCalendar.slots}
                start={firstCalendar.start}
                timezone={firstCalendar.timezone}
                weeks={firstCalendar.weeks}
              />
            </div>
          );
        }
        break;
      }
      if (!plan || !strategy) {
        content = unavailable;
        break;
      }
      const slots = plan.slots.filter((s) => strategy.cadence[s.platform]);
      lead = `${slots.length} posts planned. Nothing is posted until you approve it.`;
      content = (
        <div className="flex flex-col gap-6">
          <p className="-mt-6 text-caption text-muted-foreground">
            {`Times in ${zoneName(plan.timezone)}.`}
          </p>
          <CalendarPreview slots={slots} start={plan.start} timezone={plan.timezone} />
        </div>
      );
      break;
    }
  }

  const skipBusy = (step === "photos" && skipping) || (step === "voice" && busy);
  const hasBack = Boolean(back[step]) || step === "strategy";
  const hasFooter = view !== "failed";
  const column = wide.includes(step) ? "max-w-4xl" : "max-w-2xl";
  // On desktop the footer's actions stop 280 px short of the right edge, clear of the pill.
  const footerWidth = wide.includes(step)
    ? "lg:max-w-[min(56rem,calc(100vw-584px))]"
    : "lg:max-w-[min(42rem,calc(100vw-584px))]";

  const rail = (
    <nav aria-label="Setup steps" className="hidden w-60 shrink-0 px-6 pt-12 lg:block">
      <ol className="sticky top-26 flex flex-col">
        {names.map(([keys, name], i) => {
          const state = i < index ? "done" : i === index ? "current" : "upcoming";
          const disc = (
            <span
              aria-hidden
              className={cn(
                "flex size-6 shrink-0 items-center justify-center rounded-full text-caption font-medium tabular-nums",
                state === "done" && "bg-secondary text-secondary-foreground",
                state === "current" && "bg-primary text-primary-foreground",
                state === "upcoming" && "border border-input text-muted-foreground",
              )}
            >
              {state === "done" ? <Check className="size-3.5" /> : i + 1}
            </span>
          );
          return (
            <li key={name} aria-current={state === "current" ? "step" : undefined}>
              {state === "done" ? (
                <button
                  type="button"
                  aria-label={`${name}, done, go back`}
                  className="-mx-2 flex h-11 w-full items-center gap-3 rounded-md px-2 text-left text-body hover:bg-accent"
                  onClick={() => {
                    setProfileOpen([]);
                    setStep(keys[0]);
                  }}
                >
                  {disc}
                  {name}
                </button>
              ) : (
                <span
                  className={cn(
                    "flex h-11 items-center gap-3 text-body",
                    state === "current" ? "font-semibold" : "text-muted-foreground",
                  )}
                >
                  {disc}
                  {name}
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );

  const body = (
    <main className="flex min-w-0 flex-1 flex-col px-4 pt-6 pb-10 lg:pt-12 lg:pr-8 lg:pl-16">
      <div className={cn("flex w-full flex-col gap-8", column)}>
        <div className="flex flex-col gap-3">
          {icon}
          <div className="flex flex-wrap items-center gap-3">
            <h1 ref={h1} tabIndex={-1} className="text-display focus:outline-none">
              {title}
            </h1>
            {badge}
          </div>
          {lead && <p className="text-body text-muted-foreground">{lead}</p>}
        </div>
        {content}
      </div>
    </main>
  );

  // Aligned to the content column: the rail (240) plus the column's 64 px inset.
  const footer = hasFooter && (
    <footer className="sticky bottom-0 z-30 border-t bg-background pb-[env(safe-area-inset-bottom)] supports-[backdrop-filter]:bg-background/80 supports-[backdrop-filter]:backdrop-blur-xl">
      <div
        className={cn(
          "flex flex-wrap items-center gap-2 px-4 py-4 lg:ml-[304px] lg:flex-nowrap lg:px-0",
          footerWidth,
        )}
      >
        {secondary ??
          (hasBack && (
            <Button type="button" variant="secondary" disabled={skipBusy} onClick={goBack}>
              Back
            </Button>
          ))}
        <div className="hidden flex-1 lg:block" />
        {skip && (
          <Button
            ref={skipButton}
            type="button"
            variant="ghost"
            className="order-first basis-full lg:order-none lg:basis-auto"
            disabled={skipBusy || (step === "photos" && sending)}
            onClick={skipStep}
          >
            Skip for now
          </Button>
        )}
        {primary}
      </div>
    </footer>
  );

  const frame = (
    <>
      <div className="flex flex-1">
        {rail}
        {body}
      </div>
      {footer}
    </>
  );

  return (
    <div
      className={cn(
        "flex min-h-dvh flex-col lg:[--bottom-bar:0px]",
        // The pill sits 16 px above the footer on a phone.
        !hasFooter
          ? "[--bottom-bar:0px]"
          : skip
            ? "[--bottom-bar:calc(128px+env(safe-area-inset-bottom))]"
            : "[--bottom-bar:calc(76px+env(safe-area-inset-bottom))]",
      )}
    >
      <header className="sticky top-0 z-40 border-b bg-background supports-[backdrop-filter]:bg-background/80 supports-[backdrop-filter]:backdrop-blur-xl">
        <div className="flex h-14 items-center gap-2 px-4 lg:px-6">
          <span className="hidden font-display text-body font-semibold lg:inline">
            AutoMarketer
          </span>
          <span className="text-caption font-medium lg:hidden">{stepCaption}</span>
          <div className="flex-1" />
          <ThemeMenu />
          <Button
            variant="ghost"
            disabled={skipBusy}
            onClick={() => {
              returnFocus.remember();
              setExitOpen(true);
            }}
          >
            Exit
          </Button>
        </div>
        <Progress
          value={((index + 1) / names.length) * 100}
          aria-label={stepCaption}
          className="h-1 rounded-none lg:hidden"
        />
      </header>

      {step === "photos" ? (
        <div className="flex flex-1 flex-col">{frame}</div>
      ) : (
        <form
          noValidate
          className="flex flex-1 flex-col"
          onSubmit={(e) => {
            e.preventDefault();
            next();
          }}
        >
          {frame}
        </form>
      )}

      <Dialog open={connecting !== null} onOpenChange={(open) => !open && setConnecting(null)}>
        {connecting && (
          <DialogContent
            // closeConnect has already focused the row; Escape and Close land there too.
            onCloseAutoFocus={(e) => {
              e.preventDefault();
              document.getElementById(`wizard-account-action-${connecting}`)?.focus();
            }}
          >
            <DialogHeader>
              <DialogTitle>{`Connect ${platformName(connecting)}`}</DialogTitle>
              <DialogDescription>
                {`Sign in to ${platformName(connecting)} in our partner's window, then choose the account to post from.`}
              </DialogDescription>
            </DialogHeader>
            <Card className="flex-row items-center gap-3 lg:p-4">
              <Avatar aria-hidden>
                <AvatarFallback>
                  {initials(plan!.handles[connecting].replace("@", ""))}
                </AvatarFallback>
              </Avatar>
              <div className="flex min-w-0 flex-col">
                <span className="truncate text-body font-medium">{plan!.handles[connecting]}</span>
                <span className="text-caption text-muted-foreground">Business account</span>
              </div>
            </Card>
            <p className="text-caption text-muted-foreground">
              Prototype: this stands in for the partner&apos;s sign-in window.
            </p>
            <DialogFooter>
              <Button
                variant="secondary"
                onClick={() => {
                  toast({
                    title: `${platformName(connecting)} isn't connected. Try again, or skip for now.`,
                  });
                  closeConnect(connecting, false);
                }}
              >
                Cancel
              </Button>
              <Button
                onClick={() => {
                  toast({ title: `${platformName(connecting)} connected`, variant: "success" });
                  closeConnect(connecting, true);
                }}
              >
                Allow
              </Button>
            </DialogFooter>
          </DialogContent>
        )}
      </Dialog>

      <AlertDialog open={exitOpen} onOpenChange={setExitOpen}>
        <AlertDialogContent onCloseAutoFocus={returnFocus.onCloseAutoFocus}>
          <AlertDialogHeader>
            <AlertDialogTitle>Leave setup?</AlertDialogTitle>
            <AlertDialogDescription>
              What you entered here won&apos;t be kept.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction asChild>
              <Link href={`${basePath}/brands`}>Leave setup</Link>
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {/* The prototype's scenarios fill the address on the website step, from any step. */}
      {children?.({
        focus: () => urlInput.current?.focus(),
        fill: (address) => {
          setUrl(address);
          setUrlError(null);
          if (step !== "website") {
            cancel();
            setPath("website");
            setStep("website");
          }
        },
      })}
    </div>
  );
}
