import type { AssetSource } from "@/components/assets/types";
import type { Platform } from "@/components/brand/types";
import type { components } from "@/lib/api/schema";

type PostOut = components["schemas"]["PostOut"];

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

// A slideshow video's script (FR-F3): the photo and the words of each scene.
export type VideoScene = { assetId: string; caption: string; voiceOver: string | null };
export type VideoEdit = { template: string; scenes: VideoScene[] };
export type VideoTemplate = { id: string; label: string; description: string };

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
  video?: VideoEdit & { voice: boolean; music: boolean };
  clip?: { src: string; poster: string }; // the rendered video the Instagram tab plays
};

// ---- The review queue (FR-G1..G3). Statuses and flags are the API's own values. ----

export type ReviewStatus = PostOut["status"];

// Every API status: a new one fails tsc here until it has a label.
export const reviewStatusLabel: Record<ReviewStatus, string> = {
  needs_review: "Needs review",
  draft: "Draft",
  generating: "Writing",
  approved: "Approved",
  rejected: "Rejected",
  skipped: "Skipped",
  scheduled: "Scheduled",
  publishing: "Publishing",
  published: "Published",
  exported: "Exported",
  failed: "Failed",
};

export const reviewStatusVariant = {
  needs_review: "accent",
  draft: "neutral",
  generating: "neutral",
  approved: "success",
  rejected: "neutral",
  skipped: "neutral",
  scheduled: "neutral",
  publishing: "neutral",
  published: "success",
  exported: "neutral",
  failed: "danger",
} as const satisfies Record<ReviewStatus, string>;

export type ReviewFlag = {
  level: "block" | "warn";
  code: string;
  message: string;
  match: string | null;
};

export type ReviewVariant = {
  platform: Platform;
  text: string;
  hashtags: string[]; // without "#"
  caption: string; // text and hashtags as the platform posts them
  altText: string;
  firstComment: string | null;
  assetId: string | null;
  slideIds: string[]; // a carousel's photos after `assetId`, in order
  video: boolean; // the asset is a video (`assetId` is its MP4)
  posterAssetId: string | null; // a rendered video's first scene photo
  visualSource: AssetSource | "none";
  aiGenerated: boolean;
  visualReason: string;
  flags: ReviewFlag[];
};

// A brand as the queue shows it. `name` null while its profile loads; a failed load reads "Brand".
export type ReviewBrand = {
  id: string;
  name: string | null;
  logo: string | null;
  colour: string | null;
  timezone: string;
};

export type ReviewComment = { author: string; body: string; at: string }; // `at` UTC

export type ReviewPost = {
  id: string;
  brand: ReviewBrand;
  status: ReviewStatus;
  version: number;
  pendingJobId: string | null;
  startsAt: string; // UTC
  autoApproveAt: string | null; // UTC; when autopilot approves it, unless someone decides first
  pillar: string;
  whyNow: string;
  comments: ReviewComment[]; // what clients wrote on their review link, oldest first
  variants: ReviewVariant[];
};

// The edit form's values for one variant: what it opened with, or what it holds now. Date and
// time are the inputs' values in the brand zone.
export type PostEditValues = {
  version: number;
  platform: Platform;
  text: string;
  hashtags: string[];
  firstComment: string | null;
  altText: string;
  assetId: string | null;
  slideIds: string[];
  date: string; // yyyy-MM-dd
  time: string; // HH:mm
  startsAt: string;
};

// One of three other captions or photos offered while a post is edited (FR-E6).
export type Alternative = {
  id: string;
  text: string; // a caption's; "" for a photo
  hashtags: string[];
  firstComment: string | null;
  assetId: string | null; // a photo's
  altText: string;
  ai: boolean;
};

export type RejectReason = "off_brand" | "wrong_facts" | "bad_image" | "tone" | "other";

// An async callback's answer: the value, or the API error (status 0 when the request failed).
export type Answer<T> =
  | { ok: true; value: T }
  | { ok: false; status: number; code?: string; message?: string; details?: unknown };

// A post change that may start a job the screen follows (edit, undo, retry).
export type Changed = { post: ReviewPost; jobId: string | null };

// ---- Post detail (FR-H6, FR-I3, FR-I7): what the screen shows, worked out by its route. ----

export type DetailVariant = {
  platform: Platform;
  caption: string; // as the platform posts it
  photo: { src?: string; alt: string } | null; // null: "No photo"; no `src` yet: still loading
  slides?: (string | undefined)[]; // a carousel's photos after `photo`
  video?: { src?: string; poster?: string }; // a video variant: the MP4 and its poster
  ai: boolean;
  handle: string;
};

export type AttemptOutcome =
  "published" | "exported" | "failed" | "sending" | "unknown" | "unpublished";

export const attemptBadge = {
  published: { label: "Published", variant: "success" },
  exported: { label: "Exported", variant: "neutral" },
  failed: { label: "Failed", variant: "danger" },
  sending: { label: "Sending", variant: "neutral" },
  unknown: { label: "Not confirmed", variant: "warning" },
  unpublished: { label: "Removed", variant: "neutral" },
} as const satisfies Record<AttemptOutcome, { label: string; variant: string }>;

export type DetailAttempt = {
  id: string;
  platform: Platform;
  at: string; // UTC
  round: number;
  outcome: AttemptOutcome;
  message: string | null;
};

export type PostDetailView = {
  id: string;
  brandId: string;
  startsAt: string; // UTC
  status: ReviewStatus;
  badge: { label: string; variant: "accent" | "neutral" | "success" | "danger" };
  caption: string; // under the title
  variants: DetailVariant[];
};

// What depends on the publish attempts; left out while they can't be read.
export type PublishView = {
  when: { label: "Went out" | "Exported" | "Was due" | "Goes out"; at: string };
  live: { platform: Platform; url: string }[]; // one link per live attempt with a safe URL
  unlinked: Platform[]; // live without a link
  takeDown: Platform[]; // a line each on deleting it in that app
  removable: Platform[]; // live, and we can remove it: a Remove button each
  removed: { platform: Platform; at: string }[]; // removed from that platform at `at` (UTC)
  exports: { platform: Platform; url: string }[];
  failure: { title: string; description: string; reconnect: string | null } | null;
  attempts: DetailAttempt[];
};

export type ResultTile = { label: "Reach" | "Likes" | "Clicks"; value: number | null };

export type ResultsView =
  | { state: "loading" }
  | { state: "error"; onRetry: () => Promise<boolean> }
  // No tiles: "No numbers yet", or with `removed` (every live variant removed) why there are none.
  | { state: "ready"; tiles: ResultTile[]; notes: string[]; removed: boolean };

// The platforms whose live posts we can remove (the API's UNPUBLISHABLE, in view ids).
export const REMOVABLE_ON: Platform[] = ["facebook", "google_business", "linkedin"];
