"use client";

import * as React from "react";
import type { SheetPhoto } from "@/components/brand/brand-sheet";
import {
  OnboardingWizard,
  type WizardCrawl,
  type WizardPath,
  type WizardVoice,
} from "@/components/brand/onboarding-wizard";
import type { CalendarSlot, Platform, Shot, Strategy } from "@/components/brand/types";
import { PrototypeAction, PrototypeStates } from "@/components/prototype/prototype-states";
import type { CrawlFailure, CrawlStep } from "@/mocks/types";

export type WizardBrand = {
  id: string;
  ownerEmail: string;
  timezone: string;
  shots: Shot[];
  strategy: Strategy;
  handles: Record<Platform, string>;
  slots: CalendarSlot[];
  voices: Pick<WizardVoice, "idea" | "captions">[]; // two sets
};

// Groups the brand sheet shows once they are found: name and tagline first, then the look.
const LOOK_GROUP = 6;
const WRITE_MS = 800;
const HEX = /^#[0-9a-f]{6}$/i;

// The wizard on simulated answers: the crawl plays the fixture steps, one every stepMs, and fails
// where the fixture says so; saves and photo links succeed at once.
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
    photos: SheetPhoto[];
    stepMs: number;
  };
  calendarStart: string;
  pin: string;
  expires: string;
}) {
  const result = crawl.steps[crawl.steps.length - 1].result!.fields;
  const [run, setRun] = React.useState<{ url: string; done: number } | null>(null);
  const [failure, setFailure] = React.useState<CrawlFailure | null>(null);
  const attempts = React.useRef<Record<string, number>>({});
  const brands = { website, none };

  React.useEffect(() => {
    if (!run || failure || run.done >= crawl.steps.length) return;
    const timer = window.setTimeout(() => {
      const done = run.done + 1;
      const f = crawl.failures[run.url];
      const fails = f && !(f.succeedsOnRetry && attempts.current[run.url] > 1);
      setRun({ ...run, done });
      if (fails && done >= f.afterSteps) setFailure(f);
    }, crawl.stepMs);
    return () => window.clearTimeout(timer);
  }, [run, failure, crawl]);

  const start = (address: string) => {
    attempts.current[address] = (attempts.current[address] ?? 0) + 1;
    setRun({ url: address, done: 0 });
    setFailure(null);
  };

  let view: WizardCrawl | null = null;
  if (run) {
    const state = run.done ? crawl.steps[run.done - 1] : undefined;
    const done = run.done === crawl.steps.length && !failure;
    const read = state?.pagesRead ?? 0;
    const found = state?.pagesFound ?? 0;
    const ready = state?.groupsReady ?? 0;
    const look = ready >= LOOK_GROUP;
    view = {
      url: run.url,
      done,
      failure: failure && {
        kind: failure.kind,
        lead:
          failure.kind === "timeout"
            ? `We read ${crawl.steps[failure.afterSteps - 1].pagesRead} pages before it stopped answering. Sites are sometimes slow, so try again.`
            : undefined,
      },
      sheet: {
        name: result.name.value,
        tagline: result.tagline.value,
        logo: result.logo.value,
        colours: result.colours.value.filter((c) => HEX.test(c)),
        fonts: result.fonts.value,
        photos: crawl.photos,
      },
      forming: {
        name: ready >= 1,
        tagline: ready >= 1,
        colours: look,
        logo: look,
        fonts: look,
        photos: state?.photosFound ?? 0,
      },
      pages: {
        value: found ? (read / found) * 100 : 0,
        label: `${read} of ${found}`,
        paths: crawl.steps
          .slice(0, run.done)
          .flatMap((s) => s.paths)
          .reverse()
          .slice(0, 5),
      },
      found: { groups: crawl.groups, ready },
      announce: done
        ? `Profile ready. ${read} pages read.`
        : ready > 0
          ? `Found your ${crawl.groups[ready - 1].toLowerCase()}`
          : "",
      profile: result,
    };
  }

  // The captions take a moment to write, and "Show three others" brings the other set.
  const [set, setSet] = React.useState(0);
  const [writing, setWriting] = React.useState(false);
  const more = () => {
    setWriting(true);
    window.setTimeout(() => {
      setSet((s) => (s + 1) % 2);
      setWriting(false);
    }, WRITE_MS);
  };
  const noOpen = React.useCallback(() => {}, []);

  const each = <T,>(f: (b: WizardBrand) => T) => ({ website: f(website), none: f(none) });

  return (
    <OnboardingWizard
      crawl={view}
      read={async (address) => {
        start(address);
        return "ok";
      }}
      cancel={() => setRun(null)}
      retry={() => run && start(run.url)}
      photos={each((b) => ({ email: b.ownerEmail, whatsapp: true, shots: b.shots, pin }))}
      sendPhotos={async (path: WizardPath, ask) => ({
        to: ask.to,
        pin: ask.pin ? pin : null,
        token: `${brands[path].id}-${ask.pin ? "pin" : "photos"}`,
        expires,
      })}
      plans={each((b) => ({
        strategy: b.strategy,
        handles: b.handles,
        slots: b.slots,
        timezone: b.timezone,
        start: calendarStart,
      }))}
      voiceSteps={each((b) => ({
        load: writing ? "loading" : "ready",
        ...b.voices[set],
        onOpen: noOpen,
        onMore: more,
        save: async () => true,
      }))}
      finish={each((b) => ({
        label: "Go to calendar",
        href: `/prototype/brands/${b.id}/calendar`,
      }))}
      basePath="/prototype"
    >
      {(address) => (
        <PrototypeStates hint="Pick a scenario. It fills in the address.">
          {crawl.scenarios.map((s) => (
            <PrototypeAction
              key={s.label}
              focus={address.focus}
              onClick={() => address.fill(s.url)}
            >
              {s.label}
            </PrototypeAction>
          ))}
        </PrototypeStates>
      )}
    </OnboardingWizard>
  );
}
