import type { Metadata } from "next";
import { ApiApprovalPage } from "./api-approval-page";

type Props = { params: Promise<{ token: string }> };

// The token in the URL is a credential: never indexed, never sent on as a referrer.
export const metadata: Metadata = {
  title: "Approve a post · AutoMarketer",
  robots: { index: false },
  referrer: "no-referrer",
};

// The public page an Approve or Skip link from the approval email lands on (FR-G7), on the API.
export default async function ApprovalLinkPage({ params }: Props) {
  return <ApiApprovalPage token={(await params).token} />;
}
