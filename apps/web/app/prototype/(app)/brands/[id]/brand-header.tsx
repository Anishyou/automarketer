import * as React from "react";
import { BrandHeader as SharedHeader } from "@/components/brand/brand-header";

export { BrandTitle, type HeaderBrand } from "@/components/brand/brand-header";

// The prototype's brand screens link inside /prototype.
export function BrandHeader(props: Omit<React.ComponentProps<typeof SharedHeader>, "basePath">) {
  return <SharedHeader basePath="/prototype" {...props} />;
}
