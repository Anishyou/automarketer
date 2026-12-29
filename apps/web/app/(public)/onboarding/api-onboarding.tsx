"use client";

import * as React from "react";
import { format } from "date-fns";
import { formatInTimeZone, fromZonedTime } from "date-fns-tz";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { flushSync } from "react-dom";
import { addDays } from "@/components/brand/calendar-screen";
import { saveFailed } from "@/components/brand/strategy-screen";
import {
  OnboardingWizard,
  type WizardAccounts,
  type WizardAsk,
  type WizardBusiness,
  type WizardCalendar,
  type WizardCrawl,
  type WizardFailure,
  type WizardPath,
  type WizardStrategy,
  type WizardVoice,
} from "@/components/brand/onboarding-wizard";
import {
  photoRequestError,
  recipient,
  type SentRequest,
} from "@/components/brand/photo-request-form";
import { platform, type Platform, type ProfileFields } from "@/components/brand/types";
import { focusHeading } from "@/components/post/post-detail";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { api, ApiError, isUnauthenticated } from "@/lib/api/client";
import { meQuery } from "@/lib/api/me";
import { jobQuery, useJob } from "@/lib/api/jobs";
import { toFields, toPatch } from "@/lib/api/profile";
import {
  connectSocialAccount,
  socialAccountsQuery,
  useSocialAccountsSync,
} from "@/lib/api/social-accounts";
import { toSlot, toView, useStrategy } from "@/lib/api/strategy";
import { upload } from "@/lib/api/upload";
import { whatsappQuery } from "@/lib/api/whatsapp";
import { workspaceQuery } from "@/lib/api/workspace";
import { browserCountry } from "@/lib/countries";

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
// brand has a profile, with the browser's country until one is saved; saving it (the country first)
// starts the first calendar's generation, shown from tomorrow in the brand's zone. `autoWrite` is the workspace's: without it no draft waits for anything.
function usePlan(brandId: string | null, ready: boolean, zone: string, autoWrite: boolean) {
  const { show: toast } = useToast();
  const [opened, setOpened] = React.useState(false);
  const strategy = useStrategy(ready && opened ? brandId : null, browserCountry());
  const [gen, setGen] = React.useState<string | null>(null); // the job, or "failed" (the POST)
  const [weeks, setWeeks] = React.useState(4); // what the job plans
  const job = useJob(gen && gen !== "failed" ? gen : null);
  const status = job.data?.status;
  // Saved again while it planned (a second Continue gets the running job back): plan again.
  const skipped =
    status === "succeeded" &&
    (job.data?.result as { outcome?: string } | null)?.outcome === "skipped";
  const from = addDays(formatInTimeZone(Date.now(), zone, "yyyy-MM-dd"), 1);
  const to = addDays(from, 7 * weeks);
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
        body: {},
      });
      if (data) {
        setWeeks(data.weeks);
        return setGen(data.job_id);
      }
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
        : calendar.isError && !calendar.data
          ? { state: "failed", onRetry: () => void calendar.refetch() }
          : calendar.data
            ? {
                state: "ready",
                slots: calendar.data.slots.map((s) => toSlot(s, brandId!)),
                timezone: zone,
                start: fromZonedTime(from, zone).toISOString(),
                weeks,
                // Only the server's latest answer: a skip releases the hold for good, and a link
                // sent after it holds nothing.
                held:
                  autoWrite &&
                  calendar.isSuccess &&
                  !calendar.isFetching &&
                  Date.parse(calendar.data.drafts_held_until ?? "") > Date.now(),
              }
            : { state: "planning", progress: skipped ? 0 : (job.data?.progress ?? 0) };
  return { step, first };
}

// One path's Voice step (FR-N4): the first arrival with a profile has three captions written, and
// later ones show the same until "Show three others".
function useVoiceSamples(brandId: string | null, ready: boolean): WizardVoice {
  const { show: toast } = useToast();
  const [opened, setOpened] = React.useState<string | null>(null); // the brand it was opened for
  const [run, setRun] = React.useState<{
    brandId: string;
    jobId: string | null;
    failed?: boolean;
  } | null>(null);
  const asked = run !== null && run.brandId === brandId;
  const jobId = (asked && run.jobId) || null; // null: the request runs, or failed
  const failed = asked && run.failed;
  const job = useJob(jobId);

  const write = React.useCallback(async () => {
    if (!brandId) return;
    setRun({ brandId, jobId: null });
    try {
      const { data } = await api.POST("/v1/brands/{brand_id}/voice/samples", {
        params: { path: { brand_id: brandId } },
      });
      if (data) return setRun({ brandId, jobId: data.job_id });
    } catch {}
    setRun({ brandId, jobId: null, failed: true });
  }, [brandId]);
  React.useEffect(() => {
    if (opened !== null && opened === brandId && ready && !asked) void write();
  }, [opened, brandId, ready, asked, write]);

  const status = job.data?.status;
  const result = job.data?.result as Pick<WizardVoice, "idea" | "captions"> | null | undefined;
  const done = status === "succeeded" && result ? result : null;
  return {
    load: done
      ? "ready"
      : failed || job.isError || FINISHED.includes(status ?? "")
        ? "failed"
        : "loading",
    idea: done?.idea ?? "",
    captions: done?.captions ?? [],
    onOpen: React.useCallback(() => setOpened(brandId), [brandId]),
    onMore: () => void write(),
    save: async (caption) => {
      try {
        const { data } = await api.PATCH("/v1/brands/{brand_id}", {
          params: { path: { brand_id: brandId! } },
          body: { voice_example: caption },
        });
        if (data) return true;
      } catch {}
      toast({
        variant: "error",
        title: "Couldn't save changes",
        description: "Check your connection and try again.",
      });
      return false;
    },
  };
}

const BLOCKED = {
  variant: "error" as const,
  title: "Couldn't open our partner's window",
  description: "Allow pop-ups for this site, then try again.",
};

// One visit to the Accounts step: everything a late answer checks before it acts.
type Visit = {
  alive: boolean;
  armed: boolean; // a return from the partner's window syncs
  syncing: boolean; // a return sync is in flight
  win: Window | null; // the latest partner window this visit opened
  waiting: boolean; // its connect request has not answered
  pressed: Platform | null;
  fresh: boolean; // a return sync started: it cancels the arrival's list request and replaces its sync
};

const focusAction = (p: Platform) => document.getElementById(`wizard-account-action-${p}`)?.focus();

// One path's Accounts step (FR-H8): each visit lists the brand's accounts again, then syncs once.
// Connect opens the partner in a new window, so the wizard keeps its state; coming back to this
// tab syncs until the pressed platform is connected. Leaving the step drops every late answer.
function useAccounts(brandId: string | null): WizardAccounts {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const list = useQuery({ ...socialAccountsQuery(brandId), enabled: false });
  const { problem, sync } = useSocialAccountsSync(brandId);
  const [pending, setPending] = React.useState<Platform | null>(null);
  const [failed, setFailed] = React.useState(false); // this visit's list request failed
  const visit = React.useRef<Visit | null>(null);

  // Lists again; answers whether there are rows now.
  const load = React.useCallback(async () => {
    if (!brandId) return false;
    const query = socialAccountsQuery(brandId);
    try {
      await queryClient.fetchQuery(query);
    } catch {}
    return queryClient.getQueryData(query.queryKey) !== undefined;
  }, [brandId, queryClient]);

  const onOpen = React.useCallback(() => {
    const now: Visit = {
      alive: true,
      armed: false,
      syncing: false,
      win: null,
      waiting: false,
      pressed: null,
      fresh: false,
    };
    visit.current = now;
    setFailed(false);
    void load().then((rows) => {
      if (!now.alive) return;
      setFailed(!rows);
      if (rows && !now.fresh) void sync();
    });
    const back = () => {
      if (document.visibilityState !== "visible" || !now.armed || now.syncing) return;
      now.syncing = true;
      now.fresh = true;
      const { win, pressed } = now;
      void sync().then(({ data, stale }) => {
        // A Connect pressed meanwhile owns the visit now: this answer is about an older window.
        if (!now.alive || now.win !== win) return;
        now.syncing = false;
        if (stale || !pressed) return;
        const name = platform(pressed).short;
        const on = data?.items.some(
          (i) => toView(i.platform) === pressed && i.status === "connected",
        );
        if (on) {
          now.armed = false;
          toast({ variant: "success", title: `${name} connected` });
          focusHeading();
        } else {
          if (data) toast({ title: `${name} isn't connected. Try again, or skip for now.` });
          focusAction(pressed);
        }
        if (win?.closed) now.armed = false;
      });
    };
    window.addEventListener("focus", back);
    document.addEventListener("visibilitychange", back);
    return () => {
      now.alive = false;
      window.removeEventListener("focus", back);
      document.removeEventListener("visibilitychange", back);
      // A window still waiting for its partner URL would stay blank; one on the partner stays.
      if (now.waiting) now.win?.close();
      setPending(null);
    };
  }, [load, sync, toast]);

  // The window opens inside the click, before any await, so pop-up blockers allow it.
  const onConnect = React.useCallback(
    (p: Platform) => {
      const now = visit.current;
      if (!now?.alive || !brandId) return;
      const win = window.open("", "_blank");
      if (!win) return toast(BLOCKED);
      win.opener = null;
      if (now.win && !now.win.closed) now.win.close();
      Object.assign(now, { win, waiting: true, armed: false, syncing: false, pressed: p });
      setPending(p);
      void connectSocialAccount(brandId).then((answer) => {
        if (!now.alive || now.win !== win) return;
        now.waiting = false;
        // Rendered at once, so the pressed button is enabled again before it gets focus back.
        flushSync(() => setPending(null));
        if (!("url" in answer)) {
          win.close();
          toast(answer.toast);
        } else if (!win.closed) {
          win.location.href = answer.url;
          now.armed = true;
          return;
        } // else closed by the user meanwhile: cancelled
        focusAction(p);
      });
    },
    [brandId, toast],
  );

  return {
    // A Try again keeps "failed" while it runs; a new visit shows Skeletons until its list answers.
    load: list.data ? "ready" : failed ? "failed" : "loading",
    items: (list.data?.items ?? []).map((i) => ({
      platform: toView(i.platform),
      status: i.status,
      handle: i.handle,
    })),
    problem,
    pending,
    onOpen,
    onConnect,
    onRetry: async () => {
      const now = visit.current;
      const rows = await load();
      if (!now?.alive) return rows;
      setFailed(!rows);
      if (rows) void sync();
      return rows;
    },
    onSyncRetry: async () => (await sync()).ok,
  };
}

// The onboarding wizard on the API (FR-M1): POST a brand from the address, poll its crawl job
// (FR-K2), then the profile it made; set the brand's zone to the browser's (FR-H7); load, save
// and plan the strategy (FR-D1, FR-D4); pick the caption that sounds like the brand (FR-N4); connect the brand's social accounts (FR-H8).
export function ApiOnboarding() {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const me = useQuery(meQuery);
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
  // The new brand goes to the first workspace this person may add one to.
  const memberships = me.data?.memberships ?? [];
  const workspaceId = memberships.find((m) => m.role !== "viewer")?.workspace_id;
  const settings = useQuery(workspaceQuery(workspaceId)).data;
  const whatsapp = useQuery(whatsappQuery(workspaceId)).data?.available;
  const autoWrite = settings?.auto_write ?? false;
  const website = usePlan(
    run?.brandId ?? null,
    Boolean(fields),
    zoneOf(run?.brandId ?? null),
    autoWrite,
  );
  const none = usePlan(manual, FINISHED.includes(manualStatus ?? ""), zoneOf(manual), autoWrite);
  const websiteVoice = useVoiceSamples(run?.brandId ?? null, Boolean(fields));
  const noneVoice = useVoiceSamples(manual, FINISHED.includes(manualStatus ?? ""));
  const websiteAccounts = useAccounts(run?.brandId ?? null);
  const noneAccounts = useAccounts(manual);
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
  if (!workspaceId)
    return (
      <main className="mx-auto max-w-2xl px-4 py-16">
        <Banner
          variant="info"
          title="You can't add a brand yet"
          description="Ask a workspace owner to make you an editor, then come back."
        />
      </main>
    );
  const workspace = workspaceId;

  // A new brand plans in the workspace's default zone (FR-L4), which it already has, else in the
  // browser's (FR-H7); when that fails it keeps the zone it was created in.
  const setZone = async (brandId: string) => {
    try {
      // Read again: an earlier copy may be missing or older than a zone set meanwhile.
      const own = (await queryClient.fetchQuery({ ...workspaceQuery(workspace), staleTime: 0 }))
        .timezone;
      if (own) return setZones((z) => ({ ...z, [brandId]: own }));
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

  // Sending or skipping the request changes the hold the first calendar speaks of. A read already
  // on its way could carry the old one, so it is dropped first.
  const rereadHold = async (brandId: string) => {
    await queryClient.cancelQueries({ queryKey: ["calendar", brandId] });
    void queryClient.invalidateQueries({ queryKey: ["calendar", brandId] });
  };

  const sendPhotos = async (path: WizardPath, ask: WizardAsk): Promise<SentRequest | string> => {
    const brandId = path === "website" ? run!.brandId : manual!;
    try {
      const { data, error, response } = await api.POST("/v1/brands/{brand_id}/photo-requests", {
        params: { path: { brand_id: brandId } },
        body: {
          ...recipient(ask.to),
          brand_name: ask.brandName,
          vertical: ask.vertical || null,
          pin: ask.pin,
        },
      });
      if (data) {
        await rereadHold(brandId);
        return {
          to: ask.to,
          pin: data.pin,
          token: data.url.split("/").pop()!,
          expires: format(new Date(data.expires_at), "d MMM yyyy"),
        };
      }
      return photoRequestError(response.status, new ApiError(response.status, error).code, ask.to);
    } catch {
      return photoRequestError(0, undefined, ask.to);
    }
  };

  // No photo request: the brand's drafts stop waiting for the owner's photos.
  const skipPhotos = async (path: WizardPath) => {
    const brandId = path === "website" ? run!.brandId : manual!;
    try {
      const { response } = await api.POST("/v1/brands/{brand_id}/photo-requests/skip", {
        params: { path: { brand_id: brandId } },
      });
      if (response.status === 204) {
        await rereadHold(brandId);
        return true;
      }
    } catch {}
    toast(SOMETHING_WRONG);
    return false;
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
      photos={{ website: { ...NO_PHOTOS, whatsapp }, none: { ...NO_PHOTOS, whatsapp } }}
      sendPhotos={sendPhotos}
      skipPhotos={skipPhotos}
      strategySteps={{ website: website.step, none: none.step }}
      voiceSteps={{ website: websiteVoice, none: noneVoice }}
      accountsSteps={{ website: websiteAccounts, none: noneAccounts }}
      firstCalendars={{ website: website.first, none: none.first }}
      finish={{ website: toCalendar(run?.brandId), none: toCalendar(manual) }}
      basePath=""
      hideLogo
    />
  );
}
