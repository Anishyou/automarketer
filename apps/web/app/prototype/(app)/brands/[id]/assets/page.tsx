import type { Metadata } from "next";
import { assets } from "@/mocks/assets";
import { brands } from "@/mocks/brands";
import { NOW } from "@/mocks/now";
import { photoRequests, requestPin, shotLists } from "@/mocks/photo-requests";
import { user } from "@/mocks/users";
import NotDesignedYet from "../../../[...slug]/page";
import { AssetLibrary } from "./asset-library";

export const metadata: Metadata = { title: "Assets · AutoMarketer" };

export default async function AssetsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const brand = brands.find((b) => b.id === id);
  if (!brand) return <NotDesignedYet />;
  return (
    <AssetLibrary
      brand={{
        id: brand.id,
        name: brand.name,
        website: brand.website,
        ownerEmail: brand.ownerEmail,
        timezone: brand.timezone,
      }}
      assets={assets.filter((a) => a.brandId === id)}
      requests={photoRequests.filter((r) => r.brandId === id)}
      shots={shotLists[brand.vertical]}
      pin={requestPin}
      userName={user.name}
      now={NOW}
    />
  );
}
