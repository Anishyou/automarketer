import type { Metadata } from "next";
import { agencyBrands } from "@/mocks/agency-brands";
import { workspaces } from "@/mocks/workspaces";
import { BrandList } from "./brand-list";

export const metadata: Metadata = { title: "Brands · AutoMarketer" };

export default function BrandsPage() {
  // The first three agency brands are the shell's fixture brands, with their accounts.
  return (
    <BrandList
      brands={agencyBrands.slice(0, 3)}
      agency={agencyBrands}
      workspaces={Object.fromEntries(workspaces.map((w) => [w.id, w.name]))}
    />
  );
}
