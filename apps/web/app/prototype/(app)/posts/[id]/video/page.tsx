import type { Metadata } from "next";
import NotDesignedYet from "../../../[...slug]/page";
import { postContext } from "../context";
import { VideoPreview } from "./video-preview";

export const metadata: Metadata = { title: "Video preview · AutoMarketer" };

export default async function VideoPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const ctx = postContext(id);
  if (!ctx?.post.video) return <NotDesignedYet />;
  return <VideoPreview key={id} post={ctx.post} video={ctx.post.video} brand={ctx.brand} />;
}
