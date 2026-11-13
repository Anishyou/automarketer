import type { Metadata } from "next";
import { ApiBrands } from "./api-brands";

export const metadata: Metadata = { title: "Brands · AutoMarketer" };

export default function BrandsPage() {
  return <ApiBrands />;
}
