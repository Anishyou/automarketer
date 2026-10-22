import type { Metadata } from "next";
import { brands } from "@/mocks/brands";
import { NOW } from "@/mocks/now";
import { strategies } from "@/mocks/strategies";
import NotDesignedYet from "../../../[...slug]/page";
import { StrategyScreen } from "./strategy-screen";

export const metadata: Metadata = { title: "Strategy · AutoMarketer" };

export default async function StrategyPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const brand = brands.find((b) => b.id === id);
  if (!brand) return <NotDesignedYet />;
  return (
    <StrategyScreen
      brand={{ id: brand.id, name: brand.name, website: brand.website }}
      strategy={strategies[id]}
      now={NOW}
    />
  );
}
