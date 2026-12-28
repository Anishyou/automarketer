// View types for the settings screens. Data comes in as props, like the app shell.

export type Role = "owner" | "admin" | "editor" | "viewer";

// The roles in docs/PRODUCT.md FR-A3, in plain words.
export const roles: { value: Role; label: string; description: string }[] = [
  { value: "owner", label: "Owner", description: "Everything, including deleting the workspace" },
  { value: "admin", label: "Admin", description: "Everything except deleting the workspace" },
  { value: "editor", label: "Editor", description: "Plans, edits and approves posts" },
  { value: "viewer", label: "Viewer", description: "Sees everything, changes nothing" },
];
export const roleLabel = (r: Role) => roles.find((x) => x.value === r)!.label;

export type WorkspaceSettings = {
  id: string;
  name: string;
  logo: string | null;
  timezone: string;
};

export type Member = {
  id: string;
  name: string;
  email: string;
  role: Role;
  invited: boolean; // invite sent, not accepted yet
  expired?: boolean; // the invite's link stopped working
  approvalEmails?: boolean;
};

export type ApiKey = {
  id: string;
  name: string;
  prefix: string; // the only part we keep readable, e.g. am_live_3f9a
  role: Role;
  createdAt: string;
  createdBy: string;
  lastUsedAt: string | null;
};

export type UsageMeter = {
  id: string;
  label: string;
  description: string;
  used: number;
  limit: number;
  money?: boolean; // USD
};

export type UsageGroup = {
  label: string;
  period: string; // "this month's"
  resets: string; // when its limits start again, as shown
  raise?: string; // what helps once a limit is reached
  meters: UsageMeter[];
};

export type Usage = { plan: string; resetsAt: string; meters: UsageMeter[] };

export type WebhookEvent = "post.needs_review" | "post.published" | "post.failed";
export const webhookEvents: { value: WebhookEvent; label: string }[] = [
  { value: "post.needs_review", label: "A post needs review" },
  { value: "post.published", label: "A post went out" },
  { value: "post.failed", label: "A post failed to go out" },
];

export type Webhook = {
  id: string;
  url: string;
  events: WebhookEvent[];
  lastDelivery: { at: string; status: number | null } | null; // a null status: no answer
  off: boolean; // failed so often that nothing is sent until a test gets through
};

export type Digest = "daily" | "weekly" | "off";
export type NotificationPrefs = { digest: Digest; approvalEmails: string[] }; // member ids

// The latest copy of a workspace's data; `url` and `expiresAt` once it is ready.
export type DataExport = {
  status: "preparing" | "ready" | "failed";
  expiresAt: string | null;
  url: string | null;
};
