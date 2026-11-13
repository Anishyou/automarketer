import type { Metadata } from "next";
import { brands } from "@/mocks/brands";
import { analytics } from "@/mocks/insights";
import NotDesignedYet from "../../../[...slug]/page";
import { PrototypeAnalytics } from "./analytics-screen";

export const metadata: Metadata = { title: "Analytics · AutoMarketer" };

export default async function AnalyticsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const brand = brands.find((b) => b.id === id);
  if (!brand) return <NotDesignedYet />;
  return (
    <PrototypeAnalytics brand={brand} timezone={brand.timezone} data={analytics[id] ?? null} />
  );
}
