import type { Platform } from "@/components/brand/types";

// View types for the post screens (calendar, post detail, video preview). Data comes in as props.

export type PostStatus = "needs_review" | "approved" | "scheduled" | "published" | "failed";

export const statusLabel: Record<PostStatus, string> = {
  needs_review: "Needs review",
  approved: "Approved",
  scheduled: "Scheduled",
  published: "Published",
  failed: "Failed",
};

// Quiet unless it needs you: only Needs review is blue, a failed publish red, published green.
export const statusVariant = {
  needs_review: "accent",
  approved: "neutral",
  scheduled: "neutral",
  published: "success",
  failed: "danger",
} as const satisfies Record<PostStatus, string>;

export type Scene = { photo: { src: string; alt: string }; text: string; seconds: number };

export type Post = {
  id: string;
  brandId: string;
  at: string;
  platforms: Platform[];
  photo: { src: string; alt: string };
  caption: string;
  hashtags: string[];
  pillar: string;
  format: "Image" | "Carousel" | "Video";
  status: PostStatus;
  // A platform's own caption when it differs from `caption`.
  variants?: Partial<Record<Platform, string>>;
  history: { what: "Generated" | "Edited" | "Approved"; by: string; at: string }[];
  attempts: { at: string; platform: Platform; ok: boolean; reason?: string }[];
  liveUrl: string | null;
  metrics: { reach: number; likes: number; clicks: number } | null;
  video?: { template: VideoTemplate; voice: boolean; music: boolean; scenes: Scene[] };
};

export type VideoTemplate = "caption-bar" | "big-type" | "minimal";
