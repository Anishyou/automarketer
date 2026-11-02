import type { Metadata } from "next";
import { brands } from "@/mocks/brands";
import { campaignPlans, campaignRegenerated } from "@/mocks/insights";
import { NOW } from "@/mocks/now";
import NotDesignedYet from "../../../[...slug]/page";
import { CampaignScreen } from "./campaign-screen";

export const metadata: Metadata = { title: "Campaigns · AutoMarketer" };

export default async function CampaignsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const brand = brands.find((b) => b.id === id);
  if (!brand) return <NotDesignedYet />;
  return (
    <CampaignScreen
      brand={brand}
      timezone={brand.timezone}
      plan={campaignPlans[id] ?? null}
      regenerated={campaignRegenerated}
      now={NOW}
    />
  );
}
