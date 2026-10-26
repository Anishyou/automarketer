import type { Platform } from "@/components/brand/types";

// View types for the analytics, learnings and campaign screens. Data comes in as props.

export type Photo = { src: string; alt: string };

// One platform's numbers for one day (dates are yyyy-MM-dd in the brand's timezone).
export type DailyMetric = {
  date: string;
  platform: Platform;
  reach: number;
  engagements: number;
  clicks: number;
  followers: number;
};

export type TopPost = {
  id: string;
  photo: Photo;
  caption: string;
  platform: Platform;
  pillar: string;
  format: "Image" | "Carousel" | "Video";
  publishedAt: string;
  reach: number;
  engagementRate: number; // percent
  saves: number;
  clicks: number;
};

export type Callout = { value: string; detail: string };

export type Analytics = {
  brandId: string;
  connected: Platform[];
  notConnected: Platform[]; // planned in the strategy but no account connected
  daily: DailyMetric[];
  topPosts: TopPost[];
  best: { pillar: Callout; format: Callout; time: Callout };
};

export type Learning = {
  id: string;
  text: string;
  since: string;
  pinned: boolean;
  evidence: { summary: string; posts: (Photo & { metric: string })[] };
};

export type PastLearning = { id: string; text: string; from: string; to: string; why: string };

export type BrandLearnings = {
  brandId: string;
  updatedAt: string;
  nextUpdate: string;
  current: Learning[];
  history: PastLearning[];
};

export type Creative = {
  id: string;
  photo: Photo;
  placement: string;
  headline: string;
  copy: string;
  cta: string;
};

export type CampaignVersion = {
  version: number;
  createdAt: string;
  tweak: string | null;
  goal: { objective: string; summary: string };
  groundedIn: string[];
  audience: { summary: string; details: { label: string; value: string }[] };
  budget: { total: number; days: number; split: { label: string; share: number }[] };
  schedule: { start: string; end: string; notes: string[] };
  reach: { low: number; high: number } | null; // optional: rendered safely when missing
  creatives: Creative[];
};

export type CampaignPlan = {
  brandId: string;
  name: string;
  versions: CampaignVersion[]; // oldest first
};
