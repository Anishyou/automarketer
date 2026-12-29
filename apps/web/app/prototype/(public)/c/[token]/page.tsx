import type { Metadata } from "next";
import { addDays } from "date-fns";
import { formatInTimeZone } from "date-fns-tz";
import type { ClientReviewView } from "@/components/approval/client-review-screen";
import { brands } from "@/mocks/brands";
import { clientComment, clientLinks, clientReviewToken } from "@/mocks/client-links";
import { reviewPosts } from "@/mocks/review";
import { ClientReviewPrototype } from "./client-review-prototype";

export const metadata: Metadata = { title: "Review posts · AutoMarketer" };

type Props = { params: Promise<{ token: string }> };

const brand = brands.find((b) => b.id === "nori-kitchen")!;
const when = (at: string) => formatInTimeZone(at, brand.timezone, "EEE d MMM, HH:mm");
const ready: ClientReviewView = {
  kind: "ready",
  name: clientLinks[0].name,
  brand: brand.name,
  endsOn: when(clientLinks[0].expiresAt),
  posts: reviewPosts
    .filter((p) => p.brandId === brand.id)
    .map((p) => ({
      id: p.id,
      version: 1,
      approved: false,
      canApprove: !(p.flags ?? []).some((f) => f.level === "block"),
      comments:
        p.id === clientComment.postId
          ? [{ body: clientComment.body, at: when(clientComment.at) }]
          : [],
      post: {
        brand: { name: brand.name, logo: brand.logo, colour: brand.colour },
        photo: p.photo,
        morePhotos: p.slides?.map((src, i) => ({ src, alt: `Photo ${i + 2}` })),
        caption: p.caption,
        hashtags: p.hashtags,
        goesOut: when(p.at),
        platforms: p.platforms,
      },
    })),
};

// What a client sees after opening their review link (FR-G5).
export default async function ClientReviewPage({ params }: Props) {
  const { token } = await params;
  const now = formatInTimeZone(
    addDays(new Date(clientComment.at), 1),
    brand.timezone,
    "EEE d MMM, HH:mm",
  );
  return <ClientReviewPrototype ready={ready} known={token === clientReviewToken} now={now} />;
}
