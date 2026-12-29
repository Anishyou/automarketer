import * as React from "react";
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import type { HeaderBrand } from "@/components/brand/brand-header";
import type {
  CalendarSlot,
  Cadence,
  PillarSuggestion,
  Platform,
  Strategy,
  StrategySave,
} from "@/components/brand/types";
import { api, ApiError } from "./client";
import { useJob } from "./jobs";
import type { components } from "./schema";

type Out = components["schemas"]["StrategyOut"];
type In = components["schemas"]["StrategyIn"];
type SlotOut = components["schemas"]["SlotOut"];

const FINISHED = ["succeeded", "dead", "cancelled"];
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
// The API calls Google Business Profile `gbp`; every other platform id is the same.
export const toView = (p: string) => (p === "gbp" ? "google_business" : p) as Platform;
export const toApi = (p: Platform) => (p === "google_business" ? "gbp" : p);
const languageNames = new Intl.DisplayNames(["en"], { type: "language" });
const languageName = (tag: string) => {
  try {
    return languageNames.of(tag) ?? tag;
  } catch {
    return tag; // not a tag Intl knows
  }
};

// The API strategy as the view's. Languages keep the API's order, so a row maps back to its tag
// by position.
export function toStrategy(out: Out): Strategy {
  return {
    brandId: out.brand_id,
    objective: out.objective,
    cadence: Object.fromEntries(
      Object.entries(out.cadence).map(([p, c]) => [
        toView(p),
        { perWeek: c.per_week, auto: c.auto, days: c.days, time: c.time },
      ]),
    ),
    pillars: out.pillars,
    languages: out.languages.map((tag) => ({ name: languageName(tag), on: true })),
    mix: out.mix,
    country: out.country,
    autopilot: out.autopilot,
    proposed: out.proposed,
    savedAt: out.saved_at,
  };
}

// The PUT body: the view's choices on the strategy they were loaded from (its language tags and
// campaign dates), with names trimmed and blank angles dropped. The country is the brand's own
// setting, not in it.
export function toStrategyIn(view: Strategy, out: Out): In {
  return {
    objective: view.objective,
    cadence: Object.fromEntries(
      (Object.entries(view.cadence) as [Platform, Cadence][]).map(([p, c]) => [
        toApi(p),
        { per_week: c.perWeek, auto: c.auto, days: c.days, time: c.time },
      ]),
    ),
    pillars: view.pillars.map((p) => ({
      name: p.name.trim(),
      angles: p.angles.map((a) => a.trim()).filter(Boolean),
    })),
    languages: out.languages.filter((_, i) => view.languages[i]?.on),
    mix: view.mix,
    campaign_starts_on: out.campaign_starts_on,
    campaign_ends_on: out.campaign_ends_on,
    autopilot: view.autopilot,
  };
}

export const FORMATS = { image: "Image", carousel: "Carousel", video: "Video" } as const;

export const toSlot = (s: SlotOut, brandId: string): CalendarSlot => ({
  id: s.id,
  brandId,
  at: s.starts_at,
  platform: toView(s.platform),
  pillar: s.pillar,
  format: FORMATS[s.format],
  idea: s.idea,
  whyNow: s.why_now,
  postId: s.post_id,
  postStatus: s.post_status,
});

export const strategyQuery = (brandId: string) =>
  queryOptions({
    queryKey: ["strategy", brandId],
    retry: false, // the load-error Banner's Try again is the retry
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/strategy", {
        params: { path: { brand_id: brandId } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });

// A brand's strategy as a form (FR-M1): loads it, holds the edits, suggests pillars once per visit
// when a proposed strategy has none (FR-D2) and saves with PUT, after the brand's country when that
// changed. `brandId` null waits. `guess` is the country a strategy not saved yet starts with when
// the brand has none.
export function useStrategy(brandId: string | null, guess: string | null = null) {
  const queryClient = useQueryClient();
  const path = { params: { path: { brand_id: brandId ?? "" } } };
  const query = useQuery({ ...strategyQuery(brandId ?? ""), enabled: brandId !== null });
  const out = query.data;
  const loaded = React.useMemo(
    () => out && toStrategy(out.proposed ? { ...out, country: out.country ?? guess } : out),
    [out, guess],
  );
  // Edits belong to the strategy they were made on: language rows map to its tags by position, so
  // a different strategy underneath (another brand, a new proposal) starts the form again.
  const [edits, setEdits] = React.useState<{ out: Out; value: Strategy } | null>(null);
  const value = (edits && edits.out === out ? edits.value : loaded) ?? null;
  const setValue = (v: Strategy) => out && setEdits({ out, value: v });

  const [pillarsJob, setPillarsJob] = React.useState<string | null>(null);
  const [failed, setFailed] = React.useState(false);
  const asked = React.useRef<string | null>(null);
  const job = useJob(pillarsJob);
  const refetch = query.refetch;

  const suggest = React.useCallback(async () => {
    if (!brandId) return;
    setFailed(false);
    setPillarsJob(null);
    try {
      const { data, error, response } = await api.POST("/v1/brands/{brand_id}/strategy/pillars", {
        params: { path: { brand_id: brandId } },
      });
      if (data) return setPillarsJob(data.job_id);
      // Saved meanwhile: the saved strategy is what there is to show.
      if (new ApiError(response.status, error).code === "strategy_saved") return void refetch();
    } catch {}
    setFailed(true);
  }, [brandId, refetch]);

  React.useEffect(() => {
    if (!brandId || !out?.proposed || out.pillars.length > 0 || asked.current === brandId) return;
    asked.current = brandId;
    void suggest();
  }, [brandId, out, suggest]);

  // The suggested pillars go into the form only while it still has none.
  const status = job.data?.status;
  React.useEffect(() => {
    if (!pillarsJob || !status || !FINISHED.includes(status)) return;
    setPillarsJob(null);
    if (status !== "succeeded") return setFailed(true);
    void refetch().then(({ data }) => {
      if (!data) return;
      setEdits((e) =>
        e && same(e.out.languages, data.languages)
          ? {
              out: data,
              value: e.value.pillars.length ? e.value : { ...e.value, pillars: data.pillars },
            }
          : null,
      );
    });
  }, [pillarsJob, status, refetch]);

  const save = async (v: Strategy): Promise<StrategySave> => {
    if (!out) return "error";
    try {
      if (v.country !== out.country) {
        const { data, response } = await api.PATCH("/v1/brands/{brand_id}", {
          ...path,
          body: { country: v.country },
        });
        if (!data) return response.status === 422 ? "invalid" : "error";
        // Saved, whatever the PUT answers; the other edits stay in the form.
        const now = queryClient.setQueryData<Out>(["strategy", brandId], {
          ...out,
          country: data.country,
        });
        setEdits(now ? { out: now, value: v } : null);
      }
      const { data, response } = await api.PUT("/v1/brands/{brand_id}/strategy", {
        ...path,
        body: toStrategyIn(v, out),
      });
      if (data) {
        queryClient.setQueryData(["strategy", brandId], data);
        setEdits(null);
        return "saved";
      }
      if (response.status === 422) return "invalid";
    } catch {}
    return "error";
  };

  return {
    // A failed refetch keeps what was loaded.
    load: value ? ("ready" as const) : query.isError ? ("error" as const) : ("loading" as const),
    value,
    setValue,
    suggestion: (pillarsJob
      ? { progress: job.data?.progress ?? 0 }
      : failed
        ? "failed"
        : null) as PillarSuggestion,
    suggest,
    reload: () => void refetch(),
    save,
  };
}

const HEX = /^#[0-9a-f]{6}$/i;

// The masthead of the strategy and calendar pages: the profile's name and first valid colour.
export function useBrandHeader(brandId: string): HeaderBrand {
  const profile = useQuery({
    queryKey: ["profile", brandId],
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/profile", {
        params: { path: { brand_id: brandId } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  const fields = profile.data?.fields;
  return {
    id: brandId,
    name: fields?.name.value ?? "",
    logo: null,
    colour: fields?.colours.value.find((c) => HEX.test(c)) ?? null,
  };
}
