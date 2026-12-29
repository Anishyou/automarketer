import { queryOptions } from "@tanstack/react-query";
import type { BrandLearnings } from "@/components/insights/types";
import { api, ApiError, retryUnlessFinal } from "./client";
import type { components } from "./schema";

type LearningsOut = components["schemas"]["LearningsOut"];
type PostOut = components["schemas"]["LearningPostOut"];

const num = new Intl.NumberFormat("en-GB");
const METRICS: Record<NonNullable<PostOut["metric"]>, (n: string, one: boolean) => string> = {
  reach: (n) => `${n} reached`,
  engagements: (n, one) => `${n} ${one ? "engagement" : "engagements"}`,
  saves: (n, one) => `${n} ${one ? "save" : "saves"}`,
  link_clicks: (n, one) => `${n} ${one ? "click" : "clicks"}`,
};

// GET /v1/brands/{brand_id}/learnings (FR-I5), as the view's.
export const learningsQuery = (brandId: string) =>
  queryOptions({
    queryKey: ["learnings", brandId],
    retry: retryUnlessFinal,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/learnings", {
        params: { path: { brand_id: brandId } },
      });
      if (!data) throw new ApiError(response.status, error);
      return { timezone: data.timezone, learnings: toLearnings(data) };
    },
  });

export const toLearnings = (out: LearningsOut): BrandLearnings => ({
  brandId: out.brand_id,
  updatedAt: out.updated_at,
  nextUpdate: out.next_update_at,
  current: out.items.map((l) => ({
    id: l.id,
    text: l.text,
    since: l.since,
    pinned: l.pinned,
    evidence: {
      summary: l.evidence,
      posts: l.posts.map((p) => ({
        src: p.image_url,
        alt: p.alt_text,
        metric:
          p.metric === null || p.value === null
            ? null
            : METRICS[p.metric](num.format(p.value), p.value === 1),
      })),
    },
  })),
  history: out.history.map((h) => ({
    id: h.id,
    text: h.text,
    from: h.from,
    to: h.to,
    why:
      h.reason === "replaced"
        ? "Replaced by a weekly update."
        : h.removed_by
          ? `Removed by ${h.removed_by}.`
          : "Removed.",
  })),
});
