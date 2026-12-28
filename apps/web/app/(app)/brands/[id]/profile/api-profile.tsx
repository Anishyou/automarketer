"use client";

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ProfileEditor, type SaveResult } from "@/components/brand/profile-editor";
import type { ProfileFields } from "@/components/brand/types";
import { VoicePanel } from "@/components/brand/voice-panel";
import { useToast } from "@/components/ui/toast";
import { api, ApiError } from "@/lib/api/client";
import { useJob } from "@/lib/api/jobs";
import { useMembership } from "@/lib/api/me";
import { toFields, toPatch } from "@/lib/api/profile";
import type { components } from "@/lib/api/schema";
import { useVoice } from "@/lib/api/voice";

type Me = components["schemas"]["MeOut"];
type Conflict = { error?: { details?: { current_version?: number } } };

const HEX = /^#[0-9a-f]{6}$/i;
const FINISHED = ["succeeded", "dead", "cancelled"];
const INSTAGRAM_NOTE = "From your Instagram posts"; // of a draft the voice import left (FR-N3)
const TIMEZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

// The brand profile editor on the API (FR-M1, FR-B5): the current version, its history, the
// re-crawl draft and the re-crawl job (FR-K2). No API says whether the brand has a website, so
// Re-crawl website is always offered and the masthead has no website line.
export function ApiProfile({ brandId }: { brandId: string }) {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  // The (app) layout renders its children only once GET /v1/me answered.
  const meId = queryClient.getQueryData<Me>(["me"])?.id;
  const path = { params: { path: { brand_id: brandId } } };

  const profile = useQuery({
    queryKey: ["profile", brandId],
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/profile", path);
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  const versions = useQuery({
    queryKey: ["profile-versions", brandId],
    queryFn: async () => {
      const { data, error, response } = await api.GET(
        "/v1/brands/{brand_id}/profile/versions",
        path,
      );
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  const draft = useQuery({
    queryKey: ["profile-draft", brandId],
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/profile/draft", path);
      if (response.status === 404) return null; // no draft waiting
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  const [recrawlJob, setRecrawlJob] = React.useState<string | null>(null);
  const job = useJob(recrawlJob);

  const fields = React.useMemo(() => profile.data && toFields(profile.data), [profile.data]);
  const draftFields = React.useMemo(() => draft.data && toFields(draft.data), [draft.data]);

  // When the re-crawl finishes, a draft holds what changed; none means nothing did.
  const status = job.data?.status;
  const refetchDraft = draft.refetch;
  React.useEffect(() => {
    if (!recrawlJob || !status || !FINISHED.includes(status)) return;
    setRecrawlJob(null);
    if (status === "succeeded")
      void refetchDraft().then(({ data }) => {
        if (!data) toast({ title: "No changes found. Your profile is up to date." });
      });
    else
      toast({
        variant: "error",
        title: "Couldn't re-crawl the website",
        description: "Try again, or come back later.",
      });
  }, [recrawlJob, status, refetchDraft, toast]);

  const findDraft = React.useCallback(() => void refetchDraft(), [refetchDraft]);
  const { onImport, onUse, onExample, ...voice } = useVoice(brandId, findDraft);
  const role = useMembership(brandId)?.role;
  const canEdit = role !== undefined && role !== "viewer";

  const saved = (data: components["schemas"]["ProfileVersionOut"]) => {
    queryClient.setQueryData(["profile", brandId], data);
    void queryClient.invalidateQueries({ queryKey: ["profile-versions", brandId] });
    // The brand list and the shell switcher show the profile's name, industry and colour.
    void queryClient.invalidateQueries({ queryKey: ["brands"] });
  };

  const save = async (
    edited: ProfileFields,
    from: ProfileFields,
    base: number,
  ): Promise<SaveResult> => {
    try {
      const { data, error, response } = await api.PATCH("/v1/brands/{brand_id}/profile", {
        ...path,
        body: { base_version: base, fields: toPatch(edited, from) },
      });
      if (data) {
        saved(data);
        return { saved: data.version! };
      }
      const newer = (error as Conflict).error?.details?.current_version;
      if (new ApiError(response.status, error).code === "profile_version_conflict" && newer)
        return {
          conflict: {
            version: newer,
            title: "Someone saved a newer version",
            lead: `Version ${newer} was saved while you were editing. Compare first so you don't undo their changes.`,
          },
        };
    } catch {}
    return "error";
  };

  const loadVersion = async (version: number) => {
    try {
      const { data } = await api.GET("/v1/brands/{brand_id}/profile", {
        params: { path: { brand_id: brandId }, query: { version } },
      });
      return data ? toFields(data) : null;
    } catch {
      return null;
    }
  };

  const acceptDraft = async () => {
    try {
      const { data } = await api.POST("/v1/brands/{brand_id}/profile/draft/accept", path);
      if (data) {
        saved(data);
        queryClient.setQueryData(["profile-draft", brandId], null);
        return data.version;
      }
    } catch {}
    return null;
  };

  const discardDraft = async () => {
    try {
      const { response } = await api.DELETE("/v1/brands/{brand_id}/profile/draft", path);
      if (response.ok) {
        queryClient.setQueryData(["profile-draft", brandId], null);
        return true;
      }
    } catch {}
    return false;
  };

  const onRecrawl = async () => {
    try {
      const { data, error, response } = await api.POST("/v1/brands/{brand_id}/recrawl", path);
      if (data) return setRecrawlJob(data.job_id);
      const code = new ApiError(response.status, error).code;
      if (code === "draft_pending")
        return toast({ title: "A draft is already waiting. Accept or discard it first." });
      if (code === "profile_busy")
        return toast({ title: "Your profile is being updated. Try again in a minute." });
      if (code === "no_website") return toast({ title: "This brand has no website to re-crawl." });
    } catch {}
    toast({
      variant: "error",
      title: "Couldn't re-crawl the website",
      description: "Try again, or come back later.",
    });
  };

  const data = profile.data;
  return (
    <ProfileEditor
      brand={{
        id: brandId,
        name: fields?.name.value ?? "",
        logo: null,
        colour: fields?.colours.value.find((c) => HEX.test(c)) ?? null,
      }}
      basePath=""
      photos={[]}
      timezone={TIMEZONE}
      load={
        profile.isError || versions.isError
          ? "error"
          : data && fields && versions.data
            ? "ready"
            : "loading"
      }
      onRetry={() => {
        void profile.refetch();
        void versions.refetch();
      }}
      current={
        data && fields
          ? {
              version: data.version!,
              savedAt: data.created_at,
              savedBy: data.created_by === meId ? "you" : undefined,
              note: data.note,
              fields,
            }
          : null
      }
      versions={[...(versions.data ?? [])]
        .reverse()
        .map((v) => ({ version: v.version, savedAt: v.created_at, note: v.note }))}
      draft={
        draft.data && draftFields
          ? {
              savedAt: draft.data.created_at,
              note: draft.data.note,
              fields: draftFields,
              source: draft.data.note === INSTAGRAM_NOTE ? "instagram" : "website",
            }
          : null
      }
      loadVersion={loadVersion}
      save={save}
      acceptDraft={acceptDraft}
      discardDraft={discardDraft}
      recrawl={recrawlJob ? (job.data?.progress ?? 0) : null}
      onRecrawl={onRecrawl}
      hideLogo
      voice={
        <VoicePanel
          {...voice}
          timezone={TIMEZONE}
          connectHref={`/settings/social-accounts?brand=${brandId}`}
          onImport={canEdit ? onImport : undefined}
          onUse={canEdit ? onUse : undefined}
          onExample={canEdit ? onExample : undefined}
        />
      }
    />
  );
}
