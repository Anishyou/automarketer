"use client";

import * as React from "react";
import { format } from "date-fns";
import { formatInTimeZone, fromZonedTime } from "date-fns-tz";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { addDays } from "@/components/brand/calendar-screen";
import { saveFailed } from "@/components/brand/strategy-screen";
import {
  OnboardingWizard,
  type WizardAsk,
  type WizardBusiness,
  type WizardCalendar,
  type WizardCrawl,
  type WizardFailure,
  type WizardPath,
  type WizardStrategy,
} from "@/components/brand/onboarding-wizard";
import { photoRequestError, type SentRequest } from "@/components/brand/photo-request-form";
import type { ProfileFields } from "@/components/brand/types";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { api, ApiError, isUnauthenticated } from "@/lib/api/client";
import { jobQuery, useJob } from "@/lib/api/jobs";
import { toFields, toPatch } from "@/lib/api/profile";
import { NEXT_4_WEEKS, toSlot, useStrategy } from "@/lib/api/strategy";
import { upload } from "@/lib/api/upload";

// Crawl failure codes by the failure block they show; any other code is "other".
const KINDS: Record<string, WizardFailure["kind"]> = {
  invalid_url: "bad_url",
  blocked_scheme: "bad_url",
  blocked_address: "bad_url",
  dns_error: "bad_url",
  connection: "bad_url",
  homepage_unavailable: "bad_url",
  robots_disallowed: "blocked",
  timeout: "timeout",
};
const HEX = /^#[0-9a-f]{6}$/i;
const NOTHING_YET = {
  name: false,
  tagline: false,
  colours: false,
  logo: false,
  fonts: false,
  photos: 0,
};
const BLANK = { name: "", tagline: "", logo: null, colours: [], fonts: [], photos: [] };
const NO_PHOTOS = { email: "", shots: [] };
const SOMETHING_WRONG = {
  variant: "error" as const,
  title: "Something went wrong",
  description: "Check your connection and try again.",
};

type Run = { url: string; brandId: string; jobId: string };

const FINISHED = ["succeeded", "dead", "cancelled"];
const BROWSER_ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

// One path's Strategy and First calendar. The strategy loads once the step is reached and the
// brand has a profile; saving it starts the first calendar's generation, shown from tomorrow in
// the brand's zone.
function usePlan(brandId: string | null, ready: boolean, zone: string) {
  const { show: toast } = useToast();
  const [opened, setOpened] = React.useState(false);
  const strategy = useStrategy(ready && opened ? brandId : null);
  const [gen, setGen] = React.useState<string | null>(null); // the job, or "failed" (the POST)
  const job = useJob(gen && gen !== "failed" ? gen : null);
  const status = job.data?.status;
  // Saved again while it planned (a second Continue gets the running job back): plan again.
  const skipped =
    status === "succeeded" &&
    (job.data?.result as { outcome?: string } | null)?.outcome === "skipped";
  const from = addDays(formatInTimeZone(Date.now(), zone, "yyyy-MM-dd"), 1);
  const to = addDays(from, 28);
  const calendar = useQuery({
    // Per job, so an earlier plan never shows while a new one runs.
    queryKey: ["calendar", brandId, from, to, gen],
    enabled: status === "succeeded" && !skipped,
    retry: false,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/calendar", {
        params: { path: { brand_id: brandId! }, query: { from, to } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });

  const generate = React.useCallback(async () => {
    setGen(null);
    try {
      const { data } = await api.POST("/v1/brands/{brand_id}/calendar/generate", {
        params: { path: { brand_id: brandId! } },
        body: NEXT_4_WEEKS,
      });
      if (data) return setGen(data.job_id);
    } catch {}
    setGen("failed");
  }, [brandId]);

  const replanned = React.useRef<string | null>(null);
  React.useEffect(() => {
    if (!skipped || !gen || replanned.current === gen) return;
    replanned.current = gen;
    void generate();
  }, [skipped, gen, generate]);

  const step: WizardStrategy = {
    onOpen: () => setOpened(true),
    load: strategy.load,
    value: strategy.value,
    onChange: strategy.setValue,
    onRetry: strategy.reload,
    suggestion: strategy.suggestion,
    onSuggest: strategy.suggest,
    save: async (value) => {
      const outcome = await strategy.save(value);
      if (outcome !== "saved") {
        toast(saveFailed(outcome));
        return false;
      }
      await generate(); // a failed generate still moves on: the first calendar offers a retry
      return true;
    },
  };
  const first: WizardCalendar =
    gen === null
      ? { state: "none" }
      : gen === "failed" || (status !== "succeeded" && FINISHED.includes(status ?? ""))
        ? { state: "failed", onRetry: generate }
        : calendar.isError
          ? { state: "failed", onRetry: () => void calendar.refetch() }
          : calendar.data
            ? {
                state: "ready",
                slots: calendar.data.slots.map((s) => toSlot(s, brandId!)),
                timezone: zone,
                start: fromZonedTime(from, zone).toISOString(),
              }
            : { state: "planning", progress: skipped ? 0 : (job.data?.progress ?? 0) };
  return { step, first };
}

// The onboarding wizard on the API (FR-M1): POST a brand from the address, poll its crawl job
// (FR-K2), then the profile it made; set the brand's zone to the browser's (FR-H7); load, save
// and plan the strategy (FR-D1, FR-D4). Accounts have no API yet.
export function ApiOnboarding() {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/me");
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  const [run, setRun] = React.useState<Run | null>(null);
  const [manual, setManual] = React.useState<string | null>(null); // the no-website brand
  const [manualJob, setManualJob] = React.useState<string | null>(null);
  const [zones, setZones] = React.useState<Record<string, string>>({});
  const uploaded = React.useRef(new WeakSet<File>());
  const job = useJob(run?.jobId ?? null);
  const succeeded = job.data?.status === "succeeded";
  const profile = useQuery({
    queryKey: ["profile", run?.brandId],
    enabled: succeeded,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/profile", {
        params: { path: { brand_id: run!.brandId } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  const fields = React.useMemo(() => profile.data && toFields(profile.data), [profile.data]);
  // The no-website brand's profile exists once its manual_profile job finished.
  const manualStatus = useJob(manualJob).data?.status;
  const zoneOf = (brandId: string | null) => (brandId && zones[brandId]) || "UTC";
  const website = usePlan(run?.brandId ?? null, Boolean(fields), zoneOf(run?.brandId ?? null));
  const none = usePlan(manual, FINISHED.includes(manualStatus ?? ""), zoneOf(manual));
  // However the wizard is left, the brand list then shows the brand it created.
  React.useEffect(
    () => () => void queryClient.invalidateQueries({ queryKey: ["brands"] }),
    [queryClient],
  );

  if (me.isError && !isUnauthenticated(me.error)) {
    return (
      <main className="mx-auto max-w-2xl px-4 py-16">
        <Banner
          variant="danger"
          title="Couldn't load your account"
          description="Check your connection and try again."
          action={
            <Button variant="secondary" size="sm" onClick={() => me.refetch()}>
              Try again
            </Button>
          }
        />
      </main>
    );
  }
  if (!me.data) {
    return (
      <div aria-busy="true" className="min-h-dvh">
        <span className="sr-only">Loading</span>
      </div>
    );
  }
  const workspace = me.data.memberships[0].workspace_id;

  // A new brand plans in the browser's zone (FR-H7); when that fails it stays in UTC.
  const setZone = async (brandId: string) => {
    try {
      const { data } = await api.PATCH("/v1/brands/{brand_id}", {
        params: { path: { brand_id: brandId } },
        body: { timezone: BROWSER_ZONE },
      });
      if (data) setZones((z) => ({ ...z, [brandId]: data.timezone }));
    } catch {}
  };

  const status = job.data?.status;
  const code = (job.data?.error as { code?: string } | null)?.code;
  const progress = job.data?.progress ?? 0;
  const crawl: WizardCrawl | null = run && {
    url: run.url,
    done: Boolean(fields),
    failure:
      profile.isError || status === "dead" || status === "cancelled"
        ? { kind: (!profile.isError && code && KINDS[code]) || "other" }
        : null,
    sheet: fields
      ? {
          name: fields.name.value,
          tagline: fields.tagline.value,
          logo: null,
          colours: fields.colours.value.filter((c) => HEX.test(c)),
          fonts: fields.fonts.value,
          photos: [],
        }
      : BLANK,
    forming: fields ? undefined : NOTHING_YET,
    pages: { value: progress, label: `${progress} %` },
    announce: fields ? `Profile ready. ${Number(job.data?.result?.pages ?? 0)} pages read.` : "",
    profile: fields ?? null,
  };

  const read = async (address: string) => {
    try {
      const { data, response } = await api.POST("/v1/workspaces/{workspace_id}/brands", {
        params: { path: { workspace_id: workspace } },
        body: { url: `https://${address}` },
      });
      if (data) {
        void setZone(data.brand_id);
        // The Reading step opens on the job's first answer, not on an empty bar.
        await queryClient.prefetchQuery(jobQuery(data.job_id));
        setRun({ url: address, brandId: data.brand_id, jobId: data.job_id });
        return "ok" as const;
      }
      return response.status === 422 ? ("invalid" as const) : ("error" as const);
    } catch {
      return "error" as const;
    }
  };

  const cancel = () => {
    if (run)
      api
        .POST("/v1/jobs/{job_id}/cancel", { params: { path: { job_id: run.jobId } } })
        .catch(() => {});
    setRun(null);
  };

  // Reads the same brand again, so a retry never makes a second brand.
  const retry = async () => {
    if (!run) return;
    if (profile.isError) return void profile.refetch();
    try {
      const { data } = await api.POST("/v1/brands/{brand_id}/recrawl", {
        params: { path: { brand_id: run.brandId } },
      });
      if (data) return setRun({ ...run, jobId: data.job_id });
    } catch {}
    toast(SOMETHING_WRONG);
  };

  const saveProfile = async (edited: ProfileFields, saved: ProfileFields) => {
    const patch = toPatch(edited, saved);
    if (!Object.keys(patch).length) return true;
    try {
      const { data } = await api.PATCH("/v1/brands/{brand_id}/profile", {
        params: { path: { brand_id: run!.brandId } },
        body: { base_version: profile.data!.version!, fields: patch },
      });
      if (data) {
        queryClient.setQueryData(["profile", run!.brandId], data);
        // The proposed strategy follows the profile.
        void queryClient.invalidateQueries({ queryKey: ["strategy", run!.brandId] });
        return true;
      }
    } catch {}
    toast({
      variant: "error",
      title: "Couldn't save changes",
      description: "Check your connection and try again.",
    });
    return false;
  };

  // The first Continue makes the brand; files go up once each, and a failed one does not stop
  // the wizard.
  const saveBusiness = async (business: WizardBusiness) => {
    let brandId = manual;
    if (!brandId) {
      try {
        const { data } = await api.POST("/v1/workspaces/{workspace_id}/brands/manual", {
          params: { path: { workspace_id: workspace } },
          body: {
            name: business.name.trim(),
            description: business.description.trim(),
            vertical: business.industry,
          },
        });
        brandId = data?.brand_id ?? null;
        setManualJob(data?.job_id ?? null);
      } catch {}
      if (!brandId) {
        toast(SOMETHING_WRONG);
        return false;
      }
      setManual(brandId);
      void setZone(brandId);
    }
    for (const f of business.files) {
      if (uploaded.current.has(f.file)) continue;
      uploaded.current.add(f.file);
      const form = new FormData();
      form.append("file", f.file);
      let sent = 0;
      try {
        ({ status: sent } = await upload(
          `/v1/brands/${encodeURIComponent(brandId)}/assets`,
          form,
          () => {},
          true,
        ));
      } catch {}
      if (sent !== 201)
        toast({
          variant: "error",
          title: `Couldn't upload ${f.name}`,
          description: "Add it later in Assets.",
        });
    }
    return true;
  };

  const sendPhotos = async (path: WizardPath, ask: WizardAsk): Promise<SentRequest | string> => {
    const brandId = path === "website" ? run!.brandId : manual!;
    try {
      const { data, error, response } = await api.POST("/v1/brands/{brand_id}/photo-requests", {
        params: { path: { brand_id: brandId } },
        body: {
          email: ask.email,
          brand_name: ask.brandName,
          vertical: ask.vertical || null,
          pin: ask.pin,
        },
      });
      if (data)
        return {
          email: ask.email,
          pin: data.pin,
          token: data.url.split("/").pop()!,
          expires: format(new Date(data.expires_at), "d MMM yyyy"),
        };
      return photoRequestError(response.status, new ApiError(response.status, error).code);
    } catch {
      return photoRequestError(0, undefined);
    }
  };

  const toCalendar = (brandId: string | null | undefined) => ({
    label: "Go to calendar",
    href: `/brands/${brandId}/calendar`,
  });

  return (
    <OnboardingWizard
      crawl={crawl}
      read={read}
      cancel={cancel}
      retry={retry}
      saveProfile={saveProfile}
      saveBusiness={saveBusiness}
      photos={{ website: NO_PHOTOS, none: NO_PHOTOS }}
      sendPhotos={sendPhotos}
      strategySteps={{ website: website.step, none: none.step }}
      firstCalendars={{ website: website.first, none: none.first }}
      finish={{ website: toCalendar(run?.brandId), none: toCalendar(manual) }}
      basePath=""
      hideLogo
    />
  );
}
