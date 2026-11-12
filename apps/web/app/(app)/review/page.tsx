import type { Metadata } from "next";
import { ApiReview } from "./api-review";

export const metadata: Metadata = { title: "Review · AutoMarketer" };

export default function ReviewPage() {
  return <ApiReview />;
}
