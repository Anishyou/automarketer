import { Film } from "lucide-react";
import { BrandMark } from "@/components/brand/brand-mark";
import { platform, type Platform } from "@/components/brand/types";

export type ApprovalPost = {
  brand: { name: string; logo: string | null; colour: string | null };
  // null: a post without an image, or one whose image has gone.
  photo: { src: string; alt: string } | null;
  morePhotos?: { src: string; alt: string }[]; // a carousel's photos after `photo`
  // A video post (not played here): "Slideshow video of 4 photos" or "Video", shown without a photo.
  videoNote?: string | null;
  caption: string;
  hashtags: string[];
  // Already formatted in the brand's timezone: "Fri 23 Oct, 18:00".
  goesOut: string;
  platforms: Platform[];
};

export const whereText = (platforms: Platform[]) =>
  platforms.map((id) => platform(id).short).join(", ");

// A post as it will appear, for the approval email and its landing pages. The actions go in
// children, under the details.
export function PostPreview({
  post,
  children,
}: {
  post: ApprovalPost;
  children?: React.ReactNode;
}) {
  return (
    <article className="flex flex-col overflow-hidden rounded-2xl border">
      {post.photo ? (
        <div className="aspect-[4/5] bg-muted">
          {/* eslint-disable-next-line @next/next/no-img-element -- a fixture or signed storage URL */}
          <img src={post.photo.src} alt={post.photo.alt} className="size-full object-cover" />
        </div>
      ) : (
        post.videoNote && (
          <div className="flex aspect-video flex-col items-center justify-center gap-2 bg-muted text-muted-foreground">
            <Film className="size-8" aria-hidden />
            <span className="text-caption">{post.videoNote}</span>
          </div>
        )
      )}
      {post.photo && post.morePhotos && post.morePhotos.length > 0 && (
        <div className="flex flex-col gap-2 px-4 pt-4 sm:px-6">
          <ul className="flex gap-2">
            {post.morePhotos.map((p) => (
              <li
                key={p.src}
                className="aspect-[4/5] w-1/4 max-w-24 overflow-hidden rounded-lg bg-muted"
              >
                {/* eslint-disable-next-line @next/next/no-img-element -- a fixture or signed storage URL */}
                <img src={p.src} alt={p.alt} className="size-full object-cover" />
              </li>
            ))}
          </ul>
          <p className="text-caption text-muted-foreground">
            Carousel of {post.morePhotos.length + 1} photos
          </p>
        </div>
      )}
      <div className="flex flex-col gap-4 p-4 sm:p-6">
        <div className="flex items-center gap-3">
          <BrandMark
            name={post.brand.name}
            logo={post.brand.logo}
            colour={post.brand.colour}
            size={40}
            className="rounded-full"
          />
          <h2 className="min-w-0 truncate text-headline font-bold">
            {post.brand.name}
            <span className="sr-only">{`, ${post.goesOut}`}</span>
          </h2>
        </div>
        <div className="flex flex-col gap-2">
          <p className="text-body text-pretty whitespace-pre-line">{post.caption}</p>
          {post.hashtags.length > 0 && (
            <p className="text-caption text-muted-foreground">
              {post.hashtags.map((h) => `#${h}`).join(" ")}
            </p>
          )}
        </div>
        <dl className="grid gap-2 sm:grid-cols-2">
          <div className="rounded-xl bg-card p-3">
            <dt className="text-caption text-muted-foreground">Goes out</dt>
            <dd className="font-semibold">{post.goesOut}</dd>
          </div>
          <div className="rounded-xl bg-card p-3">
            <dt className="text-caption text-muted-foreground">Where</dt>
            <dd className="flex flex-wrap items-center gap-x-3 font-semibold">
              {post.platforms.map((id) => {
                const P = platform(id);
                return (
                  <span key={id} className="inline-flex items-center gap-1">
                    <P.Icon className="size-4 text-muted-foreground" aria-hidden />
                    {P.short}
                  </span>
                );
              })}
            </dd>
          </div>
        </dl>
        {children}
      </div>
    </article>
  );
}
