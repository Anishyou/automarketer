import type {
  ApiKey,
  Member,
  NotificationPrefs,
  Usage,
  Webhook,
  WorkspaceSettings,
} from "@/components/settings/types";

// Settings for the current workspace, Sato Hospitality (Maya is its owner).
export const workspaceSettings: WorkspaceSettings = {
  id: "ws-sato",
  name: "Sato Hospitality",
  logo: null,
  timezone: "Europe/London",
};

export const members: Member[] = [
  { id: "usr-maya", name: "Maya Sato", email: "maya@example.com", role: "owner", invited: false },
  { id: "usr-aiko", name: "Aiko Mori", email: "aiko@example.com", role: "admin", invited: false },
  { id: "usr-ken", name: "Ken Ito", email: "ken@example.com", role: "editor", invited: false },
  { id: "usr-sam", name: "Sam Patel", email: "sam@example.com", role: "viewer", invited: false },
  {
    id: "inv-jo",
    name: "jo@norikitchen.example",
    email: "jo@norikitchen.example",
    role: "editor",
    invited: true,
  },
];

export const apiKeys: ApiKey[] = [
  {
    id: "key-zapier",
    name: "Zapier",
    prefix: "am_live_3f9a",
    role: "editor",
    createdAt: "2026-09-02T10:15:00Z",
    createdBy: "Maya Sato",
    lastUsedAt: "2026-10-22T08:12:00Z",
  },
  {
    id: "key-report",
    name: "Weekly report script",
    prefix: "am_live_b41c",
    role: "viewer",
    createdAt: "2026-10-14T16:40:00Z",
    createdBy: "Ken Ito",
    lastUsedAt: null,
  },
];

// The key the Create key dialog "creates". A made-up value, never a real secret.
export const newApiKeySecret = "am_live_7c2e1b9d4f6a8e0c3b5d7f9a1c3e5b7d";

const meters = (posts: number, images: number, videos: number, api: number, budget: number) => [
  {
    id: "posts" as const,
    label: "Posts written",
    description: "Captions we wrote for your brands",
    used: posts,
    limit: 300,
  },
  {
    id: "images" as const,
    label: "Images made",
    description: "Graphics and photo edits",
    used: images,
    limit: 600,
  },
  {
    id: "videos" as const,
    label: "Videos made",
    description: "Short videos for Reels and Stories",
    used: videos,
    limit: 20,
  },
  {
    id: "api" as const,
    label: "API calls",
    description: "Requests from your own tools with an API key",
    used: api,
    limit: 10000,
  },
  {
    id: "budget" as const,
    label: "Spend",
    description: "What this month's work has cost so far",
    used: budget,
    limit: 100,
    money: true,
  },
];

export const usage: Usage = {
  plan: "Studio",
  resetsAt: "2026-11-01T00:00:00Z",
  meters: meters(124, 212, 6, 1840, 38.2),
};
export const usageNearLimit: Usage = { ...usage, meters: meters(284, 431, 18, 6120, 81.5) };
export const usageAtLimit: Usage = { ...usage, meters: meters(300, 488, 20, 7410, 92.4) };

export const notificationPrefs: NotificationPrefs = {
  digest: "daily",
  approvalEmails: ["usr-maya", "usr-ken"],
};

export const webhooks: Webhook[] = [
  {
    id: "wh-zapier",
    url: "https://hooks.example.com/catch/48213/automarketer",
    events: ["post.needs_review", "post.published"],
    lastDelivery: { at: "2026-10-22T08:40:00Z", status: 200 },
    off: false,
  },
  {
    id: "wh-ops",
    url: "https://ops.satohospitality.example/automarketer",
    events: ["post.failed"],
    lastDelivery: { at: "2026-10-21T18:02:00Z", status: 500 },
    off: false,
  },
];
