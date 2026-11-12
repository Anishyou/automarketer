import type { Metadata } from "next";
import { ApiPostDetail } from "./api-post-detail";

export const metadata: Metadata = { title: "Post · AutoMarketer" };

export default async function PostPage({ params }: { params: Promise<{ id: string }> }) {
  return <ApiPostDetail postId={(await params).id} />;
}
