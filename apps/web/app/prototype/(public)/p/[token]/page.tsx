import type { Metadata } from "next";
import { formatInTimeZone } from "date-fns-tz";
import { assets } from "@/mocks/assets";
import { brands } from "@/mocks/brands";
import { newRequestLinks, photoRequests, shotLists } from "@/mocks/photo-requests";
import { user } from "@/mocks/users";
import { PhotoPage } from "./photo-page";

type Props = { params: Promise<{ token: string }> };

const find = (token: string) =>
  [...photoRequests, ...newRequestLinks].find((r) => r.token === token);

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const request = find((await params).token);
  return {
    title:
      request?.status === "expired" ? "Link expired · AutoMarketer" : "Send photos · AutoMarketer",
  };
}

// The public page an owner opens from the photo request link (FR-N1), phone first.
export default async function PhotoRequestPage({ params }: Props) {
  const request = find((await params).token);
  const brand = brands.find((b) => b.id === request?.brandId);
  // The prototype's "Add 29 sample photos" rows reuse the library's local images.
  const samples = assets.filter((a) => a.type === "image").map((a) => a.src!);

  return (
    <PhotoPage
      request={
        request && brand
          ? {
              brandName: brand.name,
              logo: brand.logo,
              colour: brand.colour,
              shots: shotLists[brand.vertical],
              pin: request.pin,
              expired: request.status === "expired",
              until: formatInTimeZone(request.expiresAt, brand.timezone, "d MMM"),
            }
          : null
      }
      sender={{ name: user.name, email: user.email }}
      samples={samples}
    />
  );
}
