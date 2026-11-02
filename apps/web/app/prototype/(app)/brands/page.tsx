import type { Metadata } from "next";
import { agencyBrands } from "@/mocks/agency-brands";
import { brandCovers } from "@/mocks/assets";
import { workspaces } from "@/mocks/workspaces";
import { BrandList } from "./brand-list";

export const metadata: Metadata = { title: "Brands · AutoMarketer" };

export default function BrandsPage() {
  // The first three agency brands are the shell's fixture brands, with their accounts.
  const listed = agencyBrands.map((b) => ({ ...b, covers: brandCovers(b.id) }));
  return (
    <BrandList
      brands={listed.slice(0, 3)}
      agency={listed}
      workspaces={Object.fromEntries(workspaces.map((w) => [w.id, w.name]))}
    />
  );
}
