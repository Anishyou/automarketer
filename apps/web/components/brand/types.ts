import {
  Armchair,
  Briefcase,
  Camera,
  DoorOpen,
  MapPin,
  Scissors,
  ThumbsUp,
  Users,
  Utensils,
  Wine,
  type LucideIcon,
} from "lucide-react";
import type { ReviewStatus } from "@/components/post/types";

// View types for the brand screens. Data comes in as props, like the app shell.

export type Platform = "instagram" | "facebook" | "google_business" | "linkedin";

// lucide has no brand logos, so each platform gets a neutral stand-in icon.
export const platforms: { id: Platform; name: string; short: string; Icon: LucideIcon }[] = [
  { id: "instagram", name: "Instagram", short: "Instagram", Icon: Camera },
  { id: "facebook", name: "Facebook Page", short: "Facebook", Icon: ThumbsUp },
  {
    id: "google_business",
    name: "Google Business Profile",
    short: "Google Business",
    Icon: MapPin,
  },
  { id: "linkedin", name: "LinkedIn", short: "LinkedIn", Icon: Briefcase },
];
export const platform = (id: Platform) => platforms.find((p) => p.id === id)!;

export const industries = [
  { value: "restaurant", label: "Restaurant" },
  { value: "nightlife", label: "Bar or nightclub" },
  { value: "salon", label: "Salon or spa" },
  { value: "venue", label: "Event venue" },
  { value: "shop", label: "Shop" },
  { value: "service", label: "Local service" },
  { value: "other", label: "Something else" },
];
export const industryLabel = (value: string) =>
  industries.find((i) => i.value === value)?.label ?? value;

export type SocialAccount = {
  brandId: string;
  platform: Platform;
  handle: string;
  status: "connected" | "expiring";
  expiresAt: string | null;
};

// A line of a photo request's shot list, with the icon that illustrates it.
export const shotIcons = {
  dish: Utensils,
  room: Armchair,
  team: Users,
  door: DoorOpen,
  bar: Wine,
  chair: Scissors,
  camera: Camera,
} satisfies Record<string, LucideIcon>;
export type Shot = { text: string; icon: keyof typeof shotIcons };

export type Evidence = { url: string; snippet: string };

export type ProfileField<T> = {
  value: T;
  confidence: number;
  evidence: Evidence | null;
  source: "crawl" | "manual";
};

export type ProfileFields = {
  name: ProfileField<string>;
  tagline: ProfileField<string>;
  description: ProfileField<string>;
  industry: ProfileField<{ vertical: string; speciality: string }>;
  products: ProfileField<{ name: string; description: string }[]>;
  usps: ProfileField<string[]>;
  audiences: ProfileField<{ who: string; wants: string }[]>;
  tone: ProfileField<{ words: string; dos: string[]; donts: string[] }>;
  colours: ProfileField<string[]>;
  logo: ProfileField<string | null>;
  fonts: ProfileField<string[]>;
  locations: ProfileField<string[]>;
  languages: ProfileField<string[]>;
  offers: ProfileField<{ what: string; when: string }[]>;
  hashtags: ProfileField<string>;
  competitors: ProfileField<string[]>;
};

export type BrandProfile = {
  brandId: string;
  version: number;
  savedAt: string;
  savedBy: string;
  note: string;
  draft?: boolean;
  fields: ProfileFields;
};

export type Objective = "awareness" | "traffic" | "engagement" | "conversions" | "leads" | "sales";
export type Day = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";
export type Cadence = { perWeek: number; auto: boolean; days: Day[]; time: string };
export type Pillar = { name: string; angles: string[] };

export type Strategy = {
  brandId: string;
  objective: Objective;
  cadence: Partial<Record<Platform, Cadence>>;
  pillars: Pillar[];
  languages: { name: string; on: boolean }[];
  mix: { images: number; carousels: number; videos: number };
  country: string | null; // the brand's, as an ISO code; its holidays and seasons (FR-D6)
  autopilot: boolean;
  proposed: boolean;
  savedAt: string | null;
};

// A strategy save: "invalid" when the API refused the values (422).
export type StrategySave = "saved" | "invalid" | "error";

// While pillars are suggested (FR-D2): the job's progress; "failed" once it or its request failed.
export type PillarSuggestion = { progress: number } | "failed" | null;

export type CalendarSlot = {
  id?: string; // the API slot's id, the React key where present
  brandId: string;
  at: string;
  platform: Platform;
  pillar: string;
  format: "Image" | "Carousel" | "Video";
  idea: string;
  whyNow: string;
  postId?: string | null; // the slot's post on the API; a slot with one moves in Review
  postStatus?: ReviewStatus | null; // that post's status
};
