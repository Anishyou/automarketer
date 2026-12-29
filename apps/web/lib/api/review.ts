import { fromZonedTime } from "date-fns-tz";
import type {
  Alternative,
  PostEditValues,
  ReviewBrand,
  ReviewPost,
  ReviewVariant,
} from "@/components/post/types";
import type { components } from "./schema";
import { toApi, toView } from "./strategy";

type PostOut = components["schemas"]["PostOut"];
type VariantEditIn = components["schemas"]["VariantEditIn"];
// The PATCH body; `variants` is left out when no variant field changed.
export type PostEdit = Omit<components["schemas"]["PostEditIn"], "variants"> & {
  variants?: VariantEditIn[];
};

// An API post as the review queue's view.
export function toReviewPost(post: PostOut, brand: ReviewBrand): ReviewPost {
  return {
    id: post.id,
    brand,
    status: post.status,
    version: post.version,
    pendingJobId: post.pending_job_id,
    startsAt: post.starts_at,
    autoApproveAt: post.auto_approve_at,
    pillar: post.pillar,
    whyNow: post.why_now,
    comments: post.comments.map((c) => ({ author: c.author, body: c.body, at: c.created_at })),
    variants: post.variants.map((v): ReviewVariant => ({
      platform: toView(v.platform),
      text: v.text,
      hashtags: v.hashtags,
      caption: v.caption,
      altText: v.alt_text,
      firstComment: v.first_comment,
      assetId: v.asset_id,
      slideIds: v.slide_ids,
      video: v.video,
      posterAssetId: v.poster_asset_id,
      visualSource: v.visual_source,
      aiGenerated: v.ai_generated,
      visualReason: v.visual_reason,
      flags: v.review_flags.map((f) => ({ ...f, match: f.match ?? null })),
    })),
  };
}

export function toAlternative(a: components["schemas"]["AlternativeOut"]): Alternative {
  return {
    id: a.id,
    text: a.text ?? "",
    hashtags: a.hashtags ?? [],
    firstComment: a.first_comment,
    assetId: a.asset_id,
    altText: a.alt_text ?? "",
    ai: a.ai_generated,
  };
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
// No first comment and a blank one are the same; the API clears it with "".
const comment = (c: string | null) => ((c ?? "").trim() ? c! : "");

// The PATCH body for an edit: only what changed since the form opened, on the version it opened
// with. The time is sent only when its inputs changed (the stored instant may carry seconds), and
// a new photo always carries the description.
export function toPostEdit(opened: PostEditValues, draft: PostEditValues, tz: string): PostEdit {
  const v: VariantEditIn = { platform: toApi(draft.platform) };
  if (draft.text !== opened.text) v.text = draft.text;
  if (!same(draft.hashtags, opened.hashtags)) v.hashtags = draft.hashtags;
  if (comment(draft.firstComment) !== comment(opened.firstComment))
    v.first_comment = comment(draft.firstComment);
  if (draft.assetId !== opened.assetId) {
    v.asset_id = draft.assetId;
    v.alt_text = draft.altText;
  } else if (draft.altText !== opened.altText) v.alt_text = draft.altText;
  if (!same(draft.slideIds, opened.slideIds)) v.slide_ids = draft.slideIds;
  const body: PostEdit = { base_version: opened.version };
  if (draft.date !== opened.date || draft.time !== opened.time)
    body.starts_at = fromZonedTime(`${draft.date}T${draft.time}:00`, tz).toISOString();
  if (Object.keys(v).length > 1) body.variants = [v];
  return body;
}
