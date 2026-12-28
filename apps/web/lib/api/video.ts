import type { VideoEdit, VideoScene } from "@/components/post/types";
import { api, ApiError } from "./client";
import { answer } from "./post-detail";
import type { components } from "./schema";

type VideoOut = components["schemas"]["VideoOut"];

const path = (postId: string) => ({ params: { path: { post_id: postId } } });

// GET /v1/posts/{post_id}/video (FR-F3): the script, or null while the post has no slideshow.
export async function getVideo(postId: string): Promise<VideoOut | null> {
  const { data, error, response } = await api.GET("/v1/posts/{post_id}/video", path(postId));
  if (data) return data;
  const e = new ApiError(response.status, error);
  if (e.code === "not_a_video") return null;
  throw e;
}

export const toVideoEdit = (v: VideoOut): VideoEdit => ({
  template: v.template,
  scenes: v.scenes.map((s) => ({
    assetId: s.asset_id,
    caption: s.caption ?? "",
    voiceOver: s.voice_over ?? null,
  })),
});

const toScene = (s: VideoScene) => ({
  asset_id: s.assetId,
  caption: s.caption,
  voice_over: s.voiceOver,
});

export const renderVideo = (postId: string, version: number, edit: VideoEdit) =>
  answer(
    api.POST("/v1/posts/{post_id}/video", {
      ...path(postId),
      body: {
        base_version: version,
        template: edit.template,
        scenes: edit.scenes.map(toScene),
      },
    }),
  );

// The scene as the video will show it (FR-F7), as a data URL: nothing to revoke later.
export async function getFrame(postId: string, template: string, scene: VideoScene) {
  const { data, error, response } = await api.POST("/v1/posts/{post_id}/video/preview", {
    ...path(postId),
    body: { template, scene: toScene(scene) },
    parseAs: "blob",
  });
  if (!data) throw new ApiError(response.status, error);
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(data as unknown as Blob);
  });
}
