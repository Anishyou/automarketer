import type { Metadata } from "next";
import { ApiVideo } from "./api-video";

export const metadata: Metadata = { title: "Video preview · AutoMarketer" };

export default async function VideoPage({ params }: { params: Promise<{ id: string }> }) {
  return <ApiVideo postId={(await params).id} />;
}
