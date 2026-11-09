"use client";

import * as React from "react";
import { format } from "date-fns";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  OnboardingWizard,
  type WizardAsk,
  type WizardBusiness,
  type WizardCrawl,
  type WizardFailure,
  type WizardPath,
} from "@/components/brand/onboarding-wizard";
import { photoRequestError, type SentRequest } from "@/components/brand/photo-request-form";
import type { ProfileFields } from "@/components/brand/types";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { api, ApiError, isUnauthenticated } from "@/lib/api/client";
import { jobQuery, useJob } from "@/lib/api/jobs";
import { toFields, toPatch } from "@/lib/api/profile";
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

// The onboarding wizard on the API (FR-M1): POST a brand from the address, poll its crawl job
// (FR-K2), then the profile it made. Strategy, accounts and the first calendar have no API yet.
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
      } catch {}
      if (!brandId) {
        toast(SOMETHING_WRONG);
        return false;
      }
      setManual(brandId);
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

  const toProfile = (brandId: string | null | undefined) => ({
    label: "Go to brand profile",
    href: `/brands/${brandId}/profile`,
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
      finish={{ website: toProfile(run?.brandId), none: toProfile(manual) }}
      basePath=""
      hideLogo
    />
  );
}
