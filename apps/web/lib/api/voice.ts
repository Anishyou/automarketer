import * as React from "react";
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Voice } from "@/components/brand/voice-panel";
import { useToast } from "@/components/ui/toast";
import { api, ApiError } from "./client";
import { FINISHED, useJob } from "./jobs";
import type { components } from "./schema";

type VoiceOut = components["schemas"]["VoiceOut"];

export const toVoice = (v: VoiceOut): Voice => ({
  connected: v.connected,
  example: v.example,
  learnedAt: v.learned_at,
  reading: v.reading && {
    words: v.reading.words,
    emoji: v.reading.emoji,
    emojis: v.reading.emojis,
    hashtags: v.reading.hashtags,
    typicalLength: v.reading.typical_length,
    themes: v.reading.themes,
    posts: v.reading.posts,
  },
  posts: v.posts.map((p) => ({
    id: p.id,
    caption: p.caption,
    url: p.url,
    postedAt: p.posted_at,
    likes: p.likes,
    comments: p.comments,
    used: !p.excluded,
    example: v.examples.includes(p.id),
  })),
});

const voiceQuery = (brandId: string) =>
  queryOptions({
    queryKey: ["voice", brandId],
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/voice", {
        params: { path: { brand_id: brandId } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });

const failed = {
  variant: "error",
  title: "Couldn't read your Instagram posts",
  description: "Try again, or come back later.",
} as const;

const notSaved = {
  variant: "error",
  title: "Couldn't save changes",
  description: "Check your connection and try again.",
} as const;

// The brand's voice (FR-N3) with its import job. `onDraft` runs when an import ended, to look for
// the draft it may have left.
export function useVoice(brandId: string, onDraft: () => void) {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const query = useQuery(voiceQuery(brandId));
  const jobId = query.data?.job_id ?? null;
  const job = useJob(jobId);
  const status = job.data?.status;
  const result = job.data?.result as { outcome?: string; code?: string } | null | undefined;
  const { refetch } = query;

  const told = React.useRef<string | null>(null);
  React.useEffect(() => {
    if (!jobId || !status || !FINISHED.includes(status) || told.current === jobId) return;
    told.current = jobId;
    queryClient.setQueryData<VoiceOut>(["voice", brandId], (v) => (v ? { ...v, job_id: null } : v));
    void refetch();
    onDraft();
    const outcome = status === "succeeded" ? result?.outcome : "failed";
    if (outcome === "draft")
      toast({
        title: "We read your posts. Review the draft for your profile.",
        variant: "success",
      });
    else if (outcome === "unchanged")
      toast({
        title: "We read your posts. There's nothing to change in your profile.",
        variant: "success",
      });
    else if (outcome === "too_few_posts")
      toast({ title: "We need at least 3 posts with text to learn how you write." });
    else if (result?.code === "account_disconnected")
      toast({
        variant: "error",
        title: "Instagram is disconnected",
        description: "Connect it again in Settings, then try again.",
      });
    else toast(failed);
  }, [jobId, status, result, refetch, onDraft, toast, queryClient, brandId]);

  const onImport = async () => {
    try {
      const { data, error, response } = await api.POST("/v1/brands/{brand_id}/voice/import", {
        params: { path: { brand_id: brandId } },
      });
      if (data)
        return queryClient.setQueryData<VoiceOut>(["voice", brandId], (v) =>
          v ? { ...v, job_id: data.job_id } : v,
        );
      const code = new ApiError(response.status, error).code;
      if (code === "draft_pending")
        return toast({ title: "A draft is already waiting. Accept or discard it first." });
      if (code === "profile_busy")
        return toast({ title: "Your profile is being updated. Try again in a minute." });
      if (code === "instagram_not_connected") return void refetch();
    } catch {}
    toast(failed);
  };

  const mark = (id: string, excluded: boolean) =>
    queryClient.setQueryData<VoiceOut>(["voice", brandId], (v) =>
      v ? { ...v, posts: v.posts.map((p) => (p.id === id ? { ...p, excluded } : p)) } : v,
    );
  const onUse = async (id: string, used: boolean) => {
    mark(id, !used);
    try {
      const { response } = await api.PATCH("/v1/voice-posts/{voice_post_id}", {
        params: { path: { voice_post_id: id } },
        body: { excluded: !used },
      });
      if (response.ok) return void refetch(); // other posts may be the examples now
    } catch {}
    mark(id, used);
    toast(notSaved);
  };

  const onExample = async (example: string | null) => {
    try {
      const { data } = await api.PATCH("/v1/brands/{brand_id}", {
        params: { path: { brand_id: brandId } },
        body: { voice_example: example },
      });
      if (data) {
        queryClient.setQueryData<VoiceOut>(["voice", brandId], (v) =>
          v ? { ...v, example: data.voice_example } : v,
        );
        toast({ title: "Changes saved", variant: "success" });
        return true;
      }
    } catch {}
    toast(notSaved);
    return false;
  };

  const data = query.data;
  return {
    voice: data ? toVoice(data) : query.isError ? ("error" as const) : ("loading" as const),
    progress: jobId ? (job.data?.progress ?? 0) : null,
    onImport,
    onUse,
    onExample,
    onRetry: () => void refetch(),
  };
}
