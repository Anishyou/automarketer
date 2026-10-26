import type { Metadata } from "next";
import { NOW } from "@/mocks/now";
import { posts } from "@/mocks/posts";
import type { PostStatus } from "@/components/post/types";
import NotDesignedYet from "../../[...slug]/page";
import { postContext } from "./context";
import { PostDetail } from "./post-detail";

export const metadata: Metadata = { title: "Post · AutoMarketer" };

const statuses: PostStatus[] = ["needs_review", "approved", "scheduled", "published", "failed"];

export default async function PostPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const ctx = postContext(id);
  if (!ctx) return <NotDesignedYet />;
  // One post in each status, this brand's first, so the Prototype states pill can open it.
  const examples = Object.fromEntries(
    statuses.map((s) => {
      const p =
        posts.find((x) => x.status === s && x.brandId === ctx.brand.id) ??
        posts.find((x) => x.status === s)!;
      return [s, p.id];
    }),
  ) as Record<PostStatus, string>;
  return <PostDetail key={id} {...ctx} examples={examples} now={NOW} />;
}
