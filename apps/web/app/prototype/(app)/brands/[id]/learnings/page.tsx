import type { Metadata } from "next";
import { brands } from "@/mocks/brands";
import { learnings } from "@/mocks/insights";
import { NOW } from "@/mocks/now";
import NotDesignedYet from "../../../[...slug]/page";
import { PrototypeLearnings } from "./prototype-learnings";

export const metadata: Metadata = { title: "Learnings · AutoMarketer" };

export default async function LearningsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const brand = brands.find((b) => b.id === id);
  if (!brand) return <NotDesignedYet />;
  return (
    <PrototypeLearnings
      brand={brand}
      timezone={brand.timezone}
      data={learnings[id] ?? null}
      now={NOW}
    />
  );
}
