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
  photo: Photo | null; // null: no picture to show any more
  caption: string;
  platform: Platform;
  pillar: string;
  format: "Image" | "Carousel" | "Video";
  publishedAt: string;
  // null: the platform gave no number
  reach: number | null;
  engagementRate: number | null; // percent
  saves: number | null;
  clicks: number;
  href?: string; // the post's page
  prompts?: { idea: string; image: string | null }; // what it was made from (FR-I3)
};

export type Callout = { value: string; detail: string };

export type Best = { pillar: Callout; format: Callout; time: Callout };

export type Analytics = {
  brandId: string;
  connected: Platform[];
  notConnected: Platform[]; // planned in the strategy but no account connected
  daily: DailyMetric[];
  topPosts: TopPost[];
  best: Best;
};

// `src` null: no picture to show any more; `metric` null: the evidence names no number.
export type LearningPost = { src: string | null; alt: string; metric: string | null };

export type Learning = {
  id: string;
  text: string;
  since: string;
  pinned: boolean;
  evidence: { summary: string; posts: LearningPost[] };
};

export type PastLearning = { id: string; text: string; from: string; to: string; why: string };

export type BrandLearnings = {
  brandId: string;
  updatedAt: string | null; // null: the weekly update hasn't found anything yet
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

// ---- The analytics overview (FR-I2): what the screen shows, worked out by its route. ----

export const periods = ["7", "28", "90"] as const;
export type Period = (typeof periods)[number];

export type Change = { dir: "up" | "down" | "same" | "none"; text: string };

// One KPI tile; `value` null reads "—" (no data). A percent value is already × 100.
export type KpiTile = {
  label: string;
  value: number | null;
  format: "count" | "percent" | "money";
  change: Change | null; // null: no change line
};

// Against the previous period: percent for counts, points for a rate; under the threshold "No
// change". Nothing to compare with (null, or 0 for a count) reads "No earlier numbers".
export function change(cur: number, prev: number | null, points = false): Change {
  if (prev === null || (!points && prev === 0)) return { dir: "none", text: "No earlier numbers" };
  const d = points ? cur - prev : ((cur - prev) / prev) * 100;
  const size = points ? `${Math.abs(d).toFixed(1)} points` : `${Math.round(Math.abs(d))}%`;
  if (Math.abs(d) < (points ? 0.05 : 0.5)) return { dir: "same", text: "No change" };
  return d > 0 ? { dir: "up", text: `Up ${size}` } : { dir: "down", text: `Down ${size}` };
}
