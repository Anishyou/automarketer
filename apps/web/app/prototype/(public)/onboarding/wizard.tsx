/* eslint-disable @next/next/no-img-element -- previews of just-picked files */
"use client";

import * as React from "react";
import Link from "next/link";
import { Check, CircleAlert, X } from "lucide-react";
import { CalendarPreview } from "@/components/brand/calendar-preview";
import { PhotoRequestForm, type SentRequest } from "@/components/brand/photo-request-form";
import {
  ProfileForm,
  hasProfileErrors,
  isLow,
  profileErrors,
} from "@/components/brand/profile-form";
import { StrategyForm, hasStrategyErrors, strategyErrors } from "@/components/brand/strategy-form";
import {
  industries,
  platforms,
  type CalendarSlot,
  type Platform,
  type ProfileFields,
  type Strategy,
} from "@/components/brand/types";
import { PrototypeStates } from "@/components/prototype/prototype-states";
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
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { initials } from "@/lib/utils";
import type { CrawlFailure, CrawlStep } from "@/mocks/types";
import { useReturnFocus } from "@/app/prototype/return-focus";

export type WizardBrand = {
  id: string;
  ownerEmail: string;
  timezone: string;
  shots: string[];
  strategy: Strategy;
  handles: Record<Platform, string>;
  slots: CalendarSlot[];
};

type Path = "website" | "none";
type Step =
  | "website"
  | "crawl"
  | "failed"
  | "profile"
  | "business"
  | "strategy"
  | "accounts"
  | "photos"
  | "calendar";

const stepNames: Record<Path, [Step[], string][]> = {
  website: [
    [["website", "crawl", "failed"], "Website"],
    [["profile"], "Profile"],
    [["strategy"], "Strategy"],
    [["accounts"], "Accounts"],
    [["photos"], "Photos"],
    [["calendar"], "First calendar"],
  ],
  none: [
    [["business"], "Your business"],
    [["strategy"], "Strategy"],
    [["accounts"], "Accounts"],
    [["photos"], "Photos"],
    [["calendar"], "First calendar"],
  ],
};
const back: Partial<Record<Step, Step>> = {
  profile: "website",
  business: "website",
  accounts: "strategy",
  photos: "accounts",
  calendar: "photos",
};

type Business = {
  name: string;
  description: string;
  industry: string;
  files: { name: string; url: string }[];
};

export function Wizard({
  website,
  none,
  crawl,
  calendarStart,
  pin,
  expires,
}: {
  website: WizardBrand;
  none: WizardBrand;
  crawl: {
    steps: CrawlStep[];
    failures: Record<string, CrawlFailure>;
    scenarios: { label: string; url: string }[];
    groups: string[];
    stepMs: number;
  };
  calendarStart: string;
  pin: string;
  expires: string;
}) {
  const { show: toast } = useToast();
  const result = crawl.steps[crawl.steps.length - 1].result!.fields;
  const [path, setPath] = React.useState<Path>("website");
  const [step, setStep] = React.useState<Step>("website");
  const [url, setUrl] = React.useState("");
  const [urlError, setUrlError] = React.useState<string | null>(null);
  const [run, setRun] = React.useState<{ url: string; done: number } | null>(null);
  const [failure, setFailure] = React.useState<CrawlFailure | null>(null);
  const [finishedUrl, setFinishedUrl] = React.useState<string | null>(null);
  const attempts = React.useRef<Record<string, number>>({});
  const [profile, setProfile] = React.useState<ProfileFields>(result);
  const [profileShowErrors, setProfileShowErrors] = React.useState(false);
  const [business, setBusiness] = React.useState<Business>({
    name: "",
    description: "",
    industry: "",
    files: [],
  });
  const [businessShowErrors, setBusinessShowErrors] = React.useState(false);
  const [strategies, setStrategies] = React.useState({
    website: website.strategy,
    none: none.strategy,
  });
  const [strategyShowErrors, setStrategyShowErrors] = React.useState(false);
  const [connected, setConnected] = React.useState<Record<Path, Platform[]>>({
    website: [],
    none: [],
  });
  const [connecting, setConnecting] = React.useState<Platform | null>(null);
  const [sent, setSent] = React.useState<Record<Path, SentRequest | null>>({
    website: null,
    none: null,
  });
  const [exitOpen, setExitOpen] = React.useState(false);
  const h1 = React.useRef<HTMLHeadingElement>(null);
  const urlInput = React.useRef<HTMLInputElement>(null);
  const fileInput = React.useRef<HTMLInputElement>(null);
  const focusUrl = React.useRef(false);
  const mounted = React.useRef(false);
  const returnFocus = useReturnFocus();

  const brand = path === "website" ? website : none;
  const strategy = strategies[path];
  const chosen = platforms.filter((p) => strategy.cadence[p.id]);

  // Focus the step heading on every step change (or the address, after a failed crawl).
  React.useEffect(() => {
    if (!mounted.current) {
      mounted.current = true;
      return;
    }
    if (focusUrl.current) {
      focusUrl.current = false;
      urlInput.current?.focus();
      urlInput.current?.select();
    } else h1.current?.focus();
  }, [step]);

  // The simulated crawl: one fixture step every stepMs, failing where the fixture says so.
  React.useEffect(() => {
    if (step !== "crawl" || !run || run.done >= crawl.steps.length) return;
    const timer = window.setTimeout(() => {
      const done = run.done + 1;
      const f = crawl.failures[run.url];
      const fails = f && !(f.succeedsOnRetry && attempts.current[run.url] > 1);
      setRun({ ...run, done });
      if (fails && done >= f.afterSteps) {
        setFailure(f);
        setStep("failed");
      } else if (done === crawl.steps.length) setFinishedUrl(run.url);
    }, crawl.stepMs);
    return () => window.clearTimeout(timer);
  }, [step, run, crawl]);

  const startCrawl = (address: string) => {
    attempts.current[address] = (attempts.current[address] ?? 0) + 1;
    setRun({ url: address, done: 0 });
    setFinishedUrl(null);
    setFailure(null);
    setProfile(result);
    setStep("crawl");
  };

  const address = url
    .trim()
    .replace(/^https?:\/\//, "")
    .replace(/\/$/, "");
  const submitWebsite = () => {
    if (!address) return setUrlError("Enter your website address.");
    if (!address.includes(".") || /\s/.test(address))
      return setUrlError(
        "That doesn't look like a web address. Try something like yourbusiness.com.",
      );
    setUrlError(null);
    if (address === finishedUrl) setStep("profile");
    else startCrawl(address);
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

  const next = () => {
    if (step === "website") return submitWebsite();
    if (step === "crawl") return setStep("profile");
    if (step === "profile") {
      if (hasProfileErrors(profileErrors(profile))) return setProfileShowErrors(true);
      return setStep("strategy");
    }
    if (step === "business") {
      const ok = business.name.trim() && business.description.trim() && business.industry;
      if (!ok) return setBusinessShowErrors(true);
      return setStep("strategy");
    }
    if (step === "strategy") {
      if (hasStrategyErrors(strategyErrors(strategy))) return setStrategyShowErrors(true);
      return setStep("accounts");
    }
    if (step === "accounts") return setStep("photos");
    if (step === "photos") return setStep("calendar");
  };

  const goBack = () => {
    if (step === "business") setPath("website");
    setStep(step === "strategy" ? (path === "website" ? "profile" : "business") : back[step]!);
  };

  const names = stepNames[path];
  const index = names.findIndex(([keys]) => keys.includes(step));
  const stepCaption = `Step ${index + 1} of ${names.length}`;

  const crawlState = run ? crawl.steps[run.done - 1] : undefined;
  const crawlDone = run !== null && run.done === crawl.steps.length && !failure;
  const lowCount = (Object.keys(profile) as (keyof ProfileFields)[]).filter((k) =>
    isLow(profile, result, k),
  ).length;

  const connect = (p: Platform, on: boolean) =>
    setConnected({
      ...connected,
      [path]: on ? [...connected[path], p] : connected[path].filter((x) => x !== p),
    });
  const platformName = (p: Platform) => platforms.find((x) => x.id === p)!.name;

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
    <Button type="submit" className="flex-[2] lg:flex-none" disabled={disabled}>
      {label}
    </Button>
  );

  switch (step) {
    case "website":
      title = "What's your website?";
      lead = "We'll read it to learn your brand. It takes about a minute.";
      content = (
        <div className="flex flex-col gap-6">
          <div className="flex max-w-sm flex-col gap-2">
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
          <Button
            type="button"
            variant="link"
            className="h-auto w-fit p-0"
            onClick={withoutWebsite}
          >
            I don&apos;t have a website
          </Button>
          <PrototypeStates>
            {crawl.scenarios.map((s) => (
              <Button
                key={s.label}
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setUrl(s.url);
                  setUrlError(null);
                  urlInput.current?.focus();
                }}
              >
                {s.label}
              </Button>
            ))}
          </PrototypeStates>
        </div>
      );
      primary = submitButton(address && address === finishedUrl ? "Continue" : "Read my website");
      break;

    case "crawl": {
      const read = crawlState?.pagesRead ?? 0;
      const found = crawlState?.pagesFound ?? 0;
      const paths = crawl.steps
        .slice(0, run?.done ?? 0)
        .flatMap((s) => s.paths)
        .reverse()
        .slice(0, 6);
      const ready = crawlState?.groupsReady ?? 0;
      title = crawlDone ? `We've read ${run!.url}` : `Reading ${run!.url}`;
      lead = "You can leave this open. We'll keep going.";
      content = (
        <div className="flex flex-col gap-4">
          <Card>
            <div className="flex items-center justify-between gap-4">
              <span className="text-caption font-medium">Pages read</span>
              <span className="text-caption text-muted-foreground tabular-nums">{`${read} of ${found}`}</span>
            </div>
            <Progress value={found ? (read / found) * 100 : 0} aria-label="Pages read" />
            <ul className="flex flex-col gap-1">
              {paths.map((p) => (
                <li key={p} className="text-caption text-muted-foreground">
                  {p}
                </li>
              ))}
            </ul>
            <p className="sr-only" aria-live="polite">
              {crawlDone
                ? `Done. ${read} pages read.`
                : read >= 5
                  ? `Read ${read - (read % 5)} pages`
                  : ""}
            </p>
          </Card>
          <Card>
            <h2 className="text-headline">Your profile so far</h2>
            <ul className="flex flex-col gap-3">
              {crawl.groups.map((g, i) => (
                <li key={g} className="flex items-center gap-3">
                  {i < ready ? (
                    <Check className="size-4 shrink-0 text-success" aria-hidden />
                  ) : (
                    <Skeleton className="h-4 w-4 shrink-0" />
                  )}
                  <span className={i < ready ? "text-body" : "text-body text-muted-foreground"}>
                    {g}
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      );
      secondary = (
        <Button
          type="button"
          variant="secondary"
          className="flex-1 lg:flex-none"
          onClick={() => {
            setRun(null);
            setStep("website");
          }}
        >
          Cancel
        </Button>
      );
      primary = submitButton("Review profile", !crawlDone);
      break;
    }

    case "failed": {
      const f = failure!;
      const pages = crawl.steps[f.afterSteps - 1].pagesRead;
      const copy = {
        bad_url: [
          `We couldn't find ${f.url}`,
          "Check the address for typos and try again.",
          "Edit address",
        ],
        blocked: [
          `${f.url} doesn't let us read it`,
          "The site blocks automated visitors. Try another address, or tell us about your business instead.",
          "Try another address",
        ],
        timeout: [
          `${f.url} took too long to answer`,
          `We read ${pages} pages before it stopped answering. Sites are sometimes slow, so try again.`,
          "Try again",
        ],
      }[f.kind];
      icon = <CircleAlert className="size-8 text-destructive" aria-hidden />;
      title = copy[0];
      lead = copy[1];
      content = (
        <div className="flex flex-col gap-2 lg:flex-row">
          <Button
            type="button"
            onClick={() => {
              if (f.kind === "timeout") return startCrawl(f.url);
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
      title = "Check your brand profile";
      lead = `We read ${crawl.steps[crawl.steps.length - 1].pagesRead} pages of ${finishedUrl}. Fix anything that's off. You can change it later too.`;
      content = (
        <div className="flex flex-col gap-8">
          {lowCount > 0 && (
            <Banner
              variant="warning"
              title={`${lowCount} ${lowCount === 1 ? "field needs" : "fields need"} a look`}
              description="We weren't sure about these. They're marked Low confidence."
              action={
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    const key = (Object.keys(profile) as (keyof ProfileFields)[]).find((k) =>
                      isLow(profile, result, k),
                    );
                    const block = document.getElementById(`field-${key}`);
                    block?.scrollIntoView({ block: "center" });
                    block?.querySelector<HTMLElement>("input, textarea, button")?.focus();
                  }}
                >
                  Show me
                </Button>
              }
            />
          )}
          <ProfileForm
            fields={profile}
            saved={result}
            errors={profileShowErrors ? profileErrors(profile) : {}}
            onChange={setProfile}
          />
        </div>
      );
      primary = submitButton("Continue");
      break;

    case "business":
      title = "Tell us about your business";
      lead = "A few lines are enough. You can add more later.";
      content = (
        <div className="flex flex-col gap-6">
          <div className="flex max-w-sm flex-col gap-2">
            <Label htmlFor="wizard-name">Business name</Label>
            <Input
              id="wizard-name"
              value={business.name}
              aria-invalid={Boolean(businessErrors.name) || undefined}
              onChange={(e) => setBusiness({ ...business, name: e.target.value })}
            />
            {businessErrors.name && <FieldError>{businessErrors.name}</FieldError>}
          </div>
          <div className="flex max-w-xl flex-col gap-2">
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
          <div className="flex max-w-sm flex-col gap-2">
            <Label htmlFor="wizard-industry">Industry</Label>
            <Select
              value={business.industry}
              onValueChange={(industry) => setBusiness({ ...business, industry })}
            >
              <SelectTrigger
                id="wizard-industry"
                aria-invalid={Boolean(businessErrors.industry) || undefined}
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
            {businessErrors.industry && <FieldError>{businessErrors.industry}</FieldError>}
          </div>
          <div className="flex flex-col gap-2" role="group" aria-labelledby="wizard-files-label">
            <Label id="wizard-files-label">Logo or photos (optional)</Label>
            <Button
              type="button"
              variant="outline"
              className="w-fit"
              onClick={() => fileInput.current?.click()}
            >
              Choose files
            </Button>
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
                }));
                setBusiness({ ...business, files: [...business.files, ...files] });
                e.target.value = "";
              }}
            />
            {business.files.length > 0 && (
              <ul className="flex flex-wrap gap-3">
                {business.files.map((f, i) => (
                  <li key={f.url} className="flex items-center gap-1">
                    <img src={f.url} alt={f.name} className="size-16 rounded-sm object-cover" />
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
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
      lead = "We proposed this from your profile. Change anything you like.";
      badge = strategy.proposed && <Badge variant="accent">Proposed</Badge>;
      content = (
        <StrategyForm
          value={strategy}
          errors={strategyShowErrors ? strategyErrors(strategy) : {}}
          onChange={(s) => setStrategies({ ...strategies, [path]: s })}
        />
      );
      primary = submitButton("Continue");
      break;

    case "accounts":
      title = "Connect your accounts";
      lead =
        "We post through our publishing partner. You sign in to each platform there; we never see your password.";
      content = (
        <Card className="gap-0 py-0 lg:py-0">
          {chosen.map((p, i) => {
            const on = connected[path].includes(p.id);
            return (
              <React.Fragment key={p.id}>
                {i > 0 && <Separator />}
                <div className="flex min-h-16 items-center gap-3 py-3">
                  <p.Icon className="size-5 shrink-0 text-muted-foreground" aria-hidden />
                  <div className="flex min-w-0 flex-1 flex-col gap-1">
                    <span className="text-body font-medium">{p.name}</span>
                    {on ? (
                      <span className="flex flex-wrap items-center gap-2">
                        <Badge variant="success">Connected</Badge>
                        <span className="truncate text-caption text-muted-foreground">
                          {brand.handles[p.id]}
                        </span>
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
                      aria-label={`Disconnect ${p.name}`}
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
                      aria-label={`Connect ${p.name}`}
                      onClick={() => {
                        returnFocus.remember();
                        setConnecting(p.id);
                      }}
                    >
                      Connect
                    </Button>
                  )}
                </div>
              </React.Fragment>
            );
          })}
        </Card>
      );
      skip = true;
      primary = submitButton("Continue", connected[path].length === 0);
      break;

    case "photos":
      title = "Ask for real photos";
      lead =
        "Real photos do better than AI images. Send the owner a link and they pick photos from their phone.";
      content = (
        <PhotoRequestForm
          brandId={brand.id}
          defaultEmail={brand.ownerEmail}
          shots={brand.shots}
          pin={pin}
          expires={expires}
          basePath="/prototype"
          sent={sent[path]}
          onSend={(r) => setSent({ ...sent, [path]: r })}
        />
      );
      skip = true;
      primary = (
        <Button
          type="button"
          className="flex-[2] lg:flex-none"
          disabled={!sent[path]}
          onClick={next}
        >
          Continue
        </Button>
      );
      break;

    case "calendar": {
      const slots = brand.slots.filter((s) => strategy.cadence[s.platform]);
      title = "Your first 4 weeks";
      lead = `${slots.length} posts planned. Nothing is posted until you approve it.`;
      content = (
        <div className="flex flex-col gap-6">
          <p className="text-caption text-muted-foreground">
            {`Times in ${brand.timezone.split("/")[1].replaceAll("_", " ")} time.`}
          </p>
          <CalendarPreview slots={slots} start={calendarStart} timezone={brand.timezone} />
        </div>
      );
      primary = (
        <Button asChild className="flex-[2] lg:flex-none">
          <Link href={`/prototype/brands/${brand.id}/calendar`}>Go to calendar</Link>
        </Button>
      );
      break;
    }
  }

  const hasBack = Boolean(back[step]) || step === "strategy";
  const body = (
    <>
      <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-8 px-4 py-8 lg:px-8">
        <div className="flex flex-col gap-2">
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
      </main>
      {step !== "failed" && (
        <footer className="sticky bottom-0 z-30 border-t bg-background pb-[env(safe-area-inset-bottom)] supports-[backdrop-filter]:bg-background/80 supports-[backdrop-filter]:backdrop-blur-xl">
          <div className="mx-auto flex max-w-3xl flex-wrap items-center gap-2 px-4 py-3 lg:flex-nowrap lg:px-8">
            {secondary ??
              (hasBack && (
                <Button
                  type="button"
                  variant="secondary"
                  className="flex-1 lg:flex-none"
                  onClick={goBack}
                >
                  Back
                </Button>
              ))}
            <div className="hidden flex-1 lg:block" />
            {skip && (
              <Button
                type="button"
                variant="ghost"
                className="order-first basis-full lg:order-none lg:basis-auto"
                onClick={() => setStep(step === "accounts" ? "photos" : "calendar")}
              >
                Skip for now
              </Button>
            )}
            {primary}
          </div>
        </footer>
      )}
    </>
  );

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-40 border-b bg-background supports-[backdrop-filter]:bg-background/80 supports-[backdrop-filter]:backdrop-blur-xl">
        <div className="flex h-14 items-center gap-2 px-4 lg:px-6">
          <span className="text-body font-semibold">AutoMarketer</span>
          <span className="text-caption text-muted-foreground">
            {stepCaption}
            <span className="hidden lg:inline">{` · ${names[index][1]}`}</span>
          </span>
          <div className="flex-1" />
          <ThemeMenu />
          <Button
            variant="ghost"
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
          className="rounded-none"
        />
      </header>

      {step === "photos" ? (
        <div className="flex flex-1 flex-col">{body}</div>
      ) : (
        <form
          noValidate
          className="flex flex-1 flex-col"
          onSubmit={(e) => {
            e.preventDefault();
            next();
          }}
        >
          {body}
        </form>
      )}

      <Dialog open={connecting !== null} onOpenChange={(open) => !open && setConnecting(null)}>
        {connecting && (
          <DialogContent onCloseAutoFocus={returnFocus.onCloseAutoFocus}>
            <DialogHeader>
              <DialogTitle>{`Connect ${platformName(connecting)}`}</DialogTitle>
              <DialogDescription>
                {`Sign in to ${platformName(connecting)} in our partner's window, then choose the account to post from.`}
              </DialogDescription>
            </DialogHeader>
            <Card className="flex-row items-center gap-3 lg:p-4">
              <Avatar aria-hidden>
                <AvatarFallback>
                  {initials(brand.handles[connecting].replace("@", ""))}
                </AvatarFallback>
              </Avatar>
              <div className="flex min-w-0 flex-col">
                <span className="truncate text-body font-medium">{brand.handles[connecting]}</span>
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
                  setConnecting(null);
                }}
              >
                Cancel
              </Button>
              <Button
                onClick={() => {
                  connect(connecting, true);
                  toast({ title: `${platformName(connecting)} connected`, variant: "success" });
                  setConnecting(null);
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
              <Link href="/prototype/brands">Leave setup</Link>
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
