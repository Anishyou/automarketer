import type { Metadata } from "next";
import { addMinutes } from "date-fns";
import { formatInTimeZone } from "date-fns-tz";
import { approvalTokens } from "@/mocks/approvals";
import { brands } from "@/mocks/brands";
import { NOW } from "@/mocks/now";
import { reviewPosts } from "@/mocks/review";
import { ApprovalPage, type ApprovalLink } from "./approval-page";

export const metadata: Metadata = { title: "Approve a post · AutoMarketer" };

type Props = { params: Promise<{ token: string }> };

const UNDO_MINUTES = 10;

// Every fixture token, resolved, so the Prototype states pill can switch between them.
const links: ApprovalLink[] = approvalTokens.map((t) => {
  const p = reviewPosts.find((x) => x.id === t.postId)!;
  const b = brands.find((x) => x.id === p.brandId)!;
  const f = (at: string, fmt: string) => formatInTimeZone(at, b.timezone, fmt);
  return {
    token: t.token,
    state: t.state,
    brandId: b.id,
    post: {
      brand: { name: b.name, logo: b.logo, colour: b.colour },
      photo: p.photo,
      morePhotos: p.slides?.map((src, i) => ({ src, alt: `Photo ${i + 2}` })),
      caption: t.newCaption ?? p.caption,
      hashtags: p.hashtags,
      goesOut: f(p.at, "EEE d MMM, HH:mm"),
      platforms: p.platforms,
    },
    emailCaption: t.newCaption ? p.caption : null,
    changedBy: t.changedBy ?? null,
    at: t.at ? f(t.at, "EEE d MMM, HH:mm") : null,
    undoUntil: f(addMinutes(new Date(NOW), UNDO_MINUTES).toISOString(), "HH:mm"),
    decision: t.decision ?? null,
  };
});

// The public page an owner lands on after tapping Approve or Skip in the approval email (FR-G7).
export default async function ApprovalLinkPage({ params }: Props) {
  const { token } = await params;
  return <ApprovalPage links={links} initial={token} />;
}
