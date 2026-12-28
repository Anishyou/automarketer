import type { Metadata } from "next";
import { formatInTimeZone } from "date-fns-tz";
import { brands } from "@/mocks/brands";
import { firstCalendarStart, freshStartFirstSlots, noriKitchenFirstSlots } from "@/mocks/calendar";
import {
  CRAWL_STEP_MS,
  crawlFailures,
  crawlFieldGroups,
  crawlPhotos,
  crawlScenarios,
  crawlSteps,
} from "@/mocks/crawl";
import { NOW } from "@/mocks/now";
import { requestPin, shotLists } from "@/mocks/photo-requests";
import { connectHandles } from "@/mocks/social-accounts";
import { strategies } from "@/mocks/strategies";
import { voiceSamples } from "@/mocks/voices";
import { Wizard, type WizardBrand } from "./wizard";

export const metadata: Metadata = { title: "Set up your brand · AutoMarketer" };

const WEEK = 7 * 24 * 60 * 60 * 1000;

// The website path ends in Nori Kitchen, the no-website path in Fresh Start (no persistence).
function wizardBrand(id: string, slots: typeof noriKitchenFirstSlots): WizardBrand {
  const brand = brands.find((b) => b.id === id)!;
  return {
    id,
    ownerEmail: brand.ownerEmail,
    timezone: brand.timezone,
    shots: shotLists[brand.vertical],
    strategy: { ...strategies[id], proposed: true },
    handles: connectHandles[id],
    slots,
    voices: voiceSamples[id],
  };
}

export default function OnboardingPage() {
  return (
    <Wizard
      website={wizardBrand("nori-kitchen", noriKitchenFirstSlots)}
      none={wizardBrand("fresh-start", freshStartFirstSlots)}
      crawl={{
        steps: crawlSteps,
        failures: crawlFailures,
        scenarios: crawlScenarios,
        groups: crawlFieldGroups,
        photos: crawlPhotos,
        stepMs: CRAWL_STEP_MS,
      }}
      calendarStart={firstCalendarStart}
      pin={requestPin}
      expires={formatInTimeZone(Date.parse(NOW) + WEEK, "Europe/London", "d MMM yyyy")}
    />
  );
}
