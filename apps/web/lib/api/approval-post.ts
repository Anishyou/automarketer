import { formatInTimeZone } from "date-fns-tz";
import type { ApprovalPost } from "@/components/approval/post-preview";
import type { components } from "@/lib/api/schema";

export const WHEN = "EEE d MMM, HH:mm";

// The API sends the caption as published: the text, a blank line, then the hashtags.
const textOf = (caption: string, hashtags: string[]) => {
  const tail = `\n\n${hashtags.map((h) => `#${h}`).join(" ")}`;
  return hashtags.length > 0 && caption.endsWith(tail) ? caption.slice(0, -tail.length) : caption;
};

// A post as the public approval pages show it (FR-G5, FR-G7), its time in the brand's zone.
export function toApprovalPost(
  post: components["schemas"]["ApprovalPostOut"],
  brand: string,
  timezone: string,
): ApprovalPost {
  return {
    // Brands have no logo or colour yet: the band is bg-card with the monogram.
    brand: { name: brand, logo: null, colour: null },
    photo: post.photo_url ? { src: post.photo_url, alt: post.photo_alt ?? "" } : null,
    morePhotos: post.more_photos.map((p) => ({ src: p.url, alt: p.alt })),
    videoNote: post.video_note,
    caption: textOf(post.caption, post.hashtags),
    hashtags: post.hashtags,
    goesOut: formatInTimeZone(post.starts_at, timezone, WHEN),
    // The API calls Google Business Profile `gbp`.
    platforms: post.platforms.map((p) => (p === "gbp" ? "google_business" : p)),
  };
}
