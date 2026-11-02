import type { Metadata } from "next";
import { brands } from "@/mocks/brands";
import { reviewPosts } from "@/mocks/review";
import { ReviewQueue } from "./review-queue";

export const metadata: Metadata = { title: "Review · AutoMarketer" };

export default function ReviewPage() {
  const posts = reviewPosts.map(({ brandId, ...p }) => {
    const b = brands.find((x) => x.id === brandId)!;
    return {
      ...p,
      brand: { id: b.id, name: b.name, logo: b.logo, colour: b.colour, timezone: b.timezone },
    };
  });
  return <ReviewQueue posts={posts} />;
}
