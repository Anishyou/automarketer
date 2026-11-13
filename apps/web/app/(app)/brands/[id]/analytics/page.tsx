import type { Metadata } from "next";
import { ApiAnalytics } from "./api-analytics";

export const metadata: Metadata = { title: "Analytics · AutoMarketer" };

export default async function AnalyticsPage({ params }: { params: Promise<{ id: string }> }) {
  return <ApiAnalytics brandId={(await params).id} />;
}
