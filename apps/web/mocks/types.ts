// Prototype fixture types. D2/D3 extend these as the screens need more fields.
// Screen-level shapes live with the components that render them; fixtures reuse them here.
import type { BrandProfile, Platform, Shot } from "@/components/brand/types";

export type {
  BrandProfile,
  CalendarSlot,
  Cadence,
  Day,
  Evidence,
  Objective,
  Pillar,
  Platform,
  ProfileField,
  ProfileFields,
  Shot,
  SocialAccount,
  Strategy,
} from "@/components/brand/types";
export type { Asset, AssetSource, AssetType, AssetVersion } from "@/components/assets/types";
export type { Post, PostStatus, Scene, VideoTemplate } from "@/components/post/types";
export type {
  Analytics,
  BrandLearnings,
  CampaignPlan,
  CampaignVersion,
  Creative,
  DailyMetric,
  Learning,
  PastLearning,
  TopPost,
} from "@/components/insights/types";
export type {
  ApiKey,
  Member,
  NotificationPrefs,
  Usage,
  UsageMeter,
  Webhook,
  WorkspaceSettings,
} from "@/components/settings/types";

export type User = {
  id: string;
  name: string;
  email: string;
  role: "owner" | "admin" | "editor" | "viewer";
};

export type Workspace = {
  id: string;
  name: string;
  overQuota: boolean;
};

export type Brand = {
  id: string;
  workspaceId: string;
  name: string;
  vertical: string; // open taxonomy (FR-B4)
  website: string | null;
  timezone: string;
  ownerEmail: string;
  postCount: number;
  nextPost: { at: string; platform: Platform } | null;
  needsReview: number;
  logo: string | null;
  colour: string | null; // the first profile colour; fixture content, never a token
};

export type CrawlStep = {
  pagesRead: number;
  pagesFound: number;
  paths: string[]; // pages read in this step
  groupsReady: number; // how many of crawlFieldGroups are done
  photosFound: number; // how many of crawlPhotos the sheet shows so far
  result?: BrandProfile; // on the last step
};

export type CrawlFailure = {
  url: string;
  kind: "bad_url" | "blocked" | "timeout";
  afterSteps: number; // fails once this many steps have run
  succeedsOnRetry: boolean;
};

export type PhotoRequest = {
  id: string;
  token: string;
  brandId: string;
  sentBy: string;
  sentTo: string;
  sentAt: string;
  expiresAt: string;
  pin: string | null;
  status: "sent" | "received" | "expired";
  filesReceived: number;
};

export type ShotList = Record<string, Shot[]>; // by vertical

export type Invite = {
  id: string;
  workspace: string;
  inviter: string;
  role: User["role"];
  email: string;
  expiresAt: string;
};
