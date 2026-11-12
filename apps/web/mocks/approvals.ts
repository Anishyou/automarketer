// The one-tap links in the weekly approval email (FR-G7) and the state each one lands on.
// The digest went out Mon 19 Oct, 08:00 London; links work for 7 days and only once.
export type ApprovalState =
  "approved" | "skipped" | "already-approved" | "changed" | "expired" | "used";

export type ApprovalTokenFixture = {
  token: string;
  postId: string;
  state: ApprovalState;
  // changed: the caption as it reads now (the email showed the one in review.ts) and who edited it.
  newCaption?: string;
  changedBy?: string;
  // already-approved and used: when the earlier decision happened; expired: when the link ended.
  at?: string;
  // used: the decision that used the link.
  decision?: "approve" | "skip";
};

export const digest = {
  sentAt: "2026-10-19T07:00:00Z",
  from: "AutoMarketer <approvals@automarketer.example>",
  postIds: ["post-nori-fri", "post-nori-sat", "post-pulse-fri"],
};

// The Approve and Skip buttons on each post in the digest.
export const digestLinks: Record<string, { approve: string; skip: string }> = {
  "post-nori-fri": { approve: "nori-fri-approve", skip: "nori-fri-skip" },
  "post-nori-sat": { approve: "nori-sat-approve", skip: "nori-sat-skip" },
  "post-pulse-fri": { approve: "pulse-fri-approve", skip: "pulse-fri-skip" },
};

export const approvalTokens: ApprovalTokenFixture[] = [
  { token: "nori-fri-approve", postId: "post-nori-fri", state: "approved" },
  { token: "nori-fri-skip", postId: "post-nori-fri", state: "skipped" },
  {
    token: "nori-sat-approve",
    postId: "post-nori-sat",
    state: "changed",
    newCaption:
      "Salmon nigiri, cut to order at the counter. Eight seats, no rush. The 7pm sitting is full, so try the 8:30 or your luck at the door.",
    changedBy: "Maya Sato",
    at: "2026-10-21T15:20:00Z",
  },
  { token: "nori-sat-skip", postId: "post-nori-sat", state: "skipped" },
  { token: "pulse-fri-approve", postId: "post-pulse-fri", state: "approved" },
  { token: "pulse-fri-skip", postId: "post-pulse-fri", state: "skipped" },
  // Not in this week's digest: the same Approve link tapped twice, the other button after a
  // decision, and a link from an older email.
  {
    token: "nori-fri-approved-earlier",
    postId: "post-nori-fri",
    state: "already-approved",
    at: "2026-10-21T19:12:00Z",
  },
  {
    token: "pulse-fri-used",
    postId: "post-pulse-fri",
    state: "used",
    decision: "approve",
    at: "2026-10-21T07:40:00Z",
  },
  {
    token: "nori-sat-expired",
    postId: "post-nori-sat",
    state: "expired",
    at: "2026-10-19T07:00:00Z",
  },
];
