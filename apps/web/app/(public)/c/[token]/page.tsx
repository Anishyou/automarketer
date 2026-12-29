import type { Metadata } from "next";
import { ApiClientReview } from "./api-client-review";

type Props = { params: Promise<{ token: string }> };

// The token in the URL is a credential: never indexed, never sent on as a referrer.
export const metadata: Metadata = {
  title: "Review posts · AutoMarketer",
  robots: { index: false },
  referrer: "no-referrer",
};

// The public page of a client review link (FR-G5), on the API.
export default async function ClientReviewPage({ params }: Props) {
  return <ApiClientReview token={(await params).token} />;
}
