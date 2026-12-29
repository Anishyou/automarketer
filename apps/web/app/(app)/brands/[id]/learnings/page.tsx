import type { Metadata } from "next";
import { ApiLearnings } from "./api-learnings";

export const metadata: Metadata = { title: "Learnings · AutoMarketer" };

export default async function LearningsPage({ params }: { params: Promise<{ id: string }> }) {
  return <ApiLearnings brandId={(await params).id} />;
}
