import type { ApprovalPost } from "./post-preview";

export type { ApprovalPost };

// The page an Approve or Skip link from the approval email lands on (FR-G7), as the API names it.
export type ApprovalState =
  "approved" | "skipped" | "undone" | "already_approved" | "used" | "changed" | "open_in_app";
export type ApprovalAction = "approve" | "skip";
export type OpenInAppReason = "rewriting" | "blocked" | "past" | "failed";

// One difference between the email and the post now; times already formatted. photo and other
// have no before/after.
export type ApprovalChange = {
  field: "caption" | "starts_at" | "photo" | "other";
  before: string | null;
  after: string | null;
};

// A link's answer, every time already formatted in the brand's zone ("Wed 21 Oct, 16:20").
export type ApprovalLinkView = {
  state: ApprovalState;
  reason: OpenInAppReason | null;
  decision: ApprovalAction | null;
  at: string | null;
  by: string | null;
  // "HH:mm"
  undoUntil: string | null;
  // The version on screen: decisions send it.
  version: number;
  changes: ApprovalChange[];
  // already_approved: the slot time has passed, so there is no goes-out clause.
  passed: boolean;
  post: ApprovalPost;
  calendarHref: string;
};

export type ApprovalScreenView =
  | { kind: "loading" }
  | { kind: "load-error" }
  | { kind: "unknown" }
  | {
      kind: "expired";
      brand: ApprovalPost["brand"];
      // "Mon 26 Oct, 08:00"
      endedOn: string;
      waiting: boolean;
    }
  | { kind: "link"; link: ApprovalLinkView };
