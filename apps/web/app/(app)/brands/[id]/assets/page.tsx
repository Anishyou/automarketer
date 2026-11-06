import type { Metadata } from "next";
import { ApiAssets } from "./api-assets";

export const metadata: Metadata = { title: "Assets · AutoMarketer" };

export default async function AssetsPage({ params }: { params: Promise<{ id: string }> }) {
  return <ApiAssets brandId={(await params).id} />;
}
