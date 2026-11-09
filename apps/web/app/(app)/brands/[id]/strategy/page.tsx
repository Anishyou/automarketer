import type { Metadata } from "next";
import { ApiStrategy } from "./api-strategy";

export const metadata: Metadata = { title: "Strategy · AutoMarketer" };

export default async function StrategyPage({ params }: { params: Promise<{ id: string }> }) {
  return <ApiStrategy brandId={(await params).id} />;
}
