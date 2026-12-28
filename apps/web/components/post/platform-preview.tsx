"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import {
  Bookmark,
  ChevronLeft,
  ChevronRight,
  Film,
  Globe,
  Heart,
  ImageOff,
  MessageCircle,
  MoreHorizontal,
  Repeat2,
  Send,
  Share2,
  Sparkles,
  ThumbsUp,
} from "lucide-react";
import { BrandMark } from "@/components/brand/brand-mark";
import { Badge } from "@/components/ui/badge";
import { platform as platformInfo, type Platform } from "@/components/brand/types";

// How much of the caption each app shows before its "more" link, and the most it accepts.
export const captionRules: Partial<
  Record<Platform, { shows: number; max: number; more: string; tags: boolean }>
> = {
  instagram: { shows: 125, max: 2200, more: "more", tags: true },
  facebook: { shows: 240, max: 63206, more: "See more", tags: false },
  linkedin: { shows: 210, max: 3000, more: "see more", tags: true },
};

// The text a platform posts: its caption, then hashtags where that app uses them.
export function platformText(id: Platform, caption: string, hashtags: string[]) {
  const tags = captionRules[id]?.tags && hashtags.length > 0;
  return tags ? `${caption}\n\n${hashtags.map((h) => `#${h}`).join(" ")}` : caption;
}

type Brand = { name: string; logo: string | null; colour: string | null; timezone: string };

function Caption({ id, text, lead }: { id: Platform; text: string; lead?: string }) {
  const rule = captionRules[id] ?? { shows: 200, more: "more" };
  const [open, setOpen] = React.useState(false);
  // Apps count characters, not UTF-16 units, so an emoji is one.
  const chars = Array.from(text);
  const long = chars.length > rule.shows;
  return (
    <p className="text-body whitespace-pre-line">
      {lead && <span className="font-semibold">{lead} </span>}
      {long && !open ? `${chars.slice(0, rule.shows).join("").trimEnd()}…` : text}
      {/* The button stays once open, as "less", so focus is not lost. */}
      {long && (
        <>
          {" "}
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
            className="rounded-sm text-muted-foreground hover:underline"
          >
            {open ? "less" : rule.more}
          </button>
        </>
      )}
    </p>
  );
}

const facebookActions = [
  { Icon: ThumbsUp, label: "Like" },
  { Icon: MessageCircle, label: "Comment" },
  { Icon: Share2, label: "Share" },
];
const linkedinActions = [
  { Icon: ThumbsUp, label: "Like" },
  { Icon: MessageCircle, label: "Comment" },
  { Icon: Repeat2, label: "Repost" },
  { Icon: Send, label: "Send" },
];
const actions = "flex items-center gap-4 text-muted-foreground [&_svg]:size-5";

// The shape the API renders a video in: mirror VIDEO_ASPECT in apps/api/app/services/video_render.py.
const videoAspect: Record<Platform, string> = {
  instagram: "aspect-[9/16]",
  facebook: "aspect-square",
  linkedin: "aspect-square",
  google_business: "aspect-video",
};

function Video({
  src,
  poster,
  alt,
  aspect,
}: {
  src: string;
  poster?: string;
  alt: string;
  aspect: string;
}) {
  // The src that failed, so a new src (a fresh signed URL) tries again.
  const [failed, setFailed] = React.useState<string | null>(null);
  if (failed === src)
    return (
      <div
        className={`flex ${aspect} w-full flex-col items-center justify-center gap-2 bg-muted text-muted-foreground`}
      >
        <Film className="size-8" aria-hidden />
        <span className="text-caption">Couldn&apos;t load the video</span>
      </div>
    );
  return (
    <video
      src={src}
      poster={poster}
      muted
      controls
      playsInline
      preload="metadata"
      aria-label={alt || "Video"}
      onError={() => setFailed(src)}
      className={`${aspect} max-h-[60svh] w-full bg-muted object-contain`}
    />
  );
}

// A carousel: one photo at a time, as the apps show it.
function Slides({
  photos,
  alt,
  crop,
}: {
  photos: (string | undefined)[];
  alt: string;
  crop: string;
}) {
  const [at, setAt] = React.useState(0);
  const n = Math.min(at, photos.length - 1); // a photo was taken out
  const src = photos[n];
  const step = (by: number) => setAt((n + by + photos.length) % photos.length);
  const button =
    "absolute top-1/2 grid size-11 -translate-y-1/2 place-items-center rounded-full border bg-popover text-popover-foreground";
  return (
    <div role="group" aria-label={`Carousel of ${photos.length} photos`}>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element -- a fixture or signed URL
        <img
          src={src}
          alt={n === 0 ? alt : `Photo ${n + 1}`}
          className={`${crop} w-full bg-muted object-cover`}
        />
      ) : (
        <div className={`${crop} w-full bg-muted`} />
      )}
      <Badge
        className="absolute top-2 right-2 border bg-popover text-popover-foreground"
        role="status"
      >
        {n + 1} of {photos.length}
      </Badge>
      <button
        type="button"
        aria-label="Previous photo"
        onClick={() => step(-1)}
        className={`${button} left-2`}
      >
        <ChevronLeft className="size-5" aria-hidden />
      </button>
      <button
        type="button"
        aria-label="Next photo"
        onClick={() => step(1)}
        className={`${button} right-2`}
      >
        <ChevronRight className="size-5" aria-hidden />
      </button>
    </div>
  );
}

// A post as the app will show it: same order, same truncation, the photo at that app's crop.
// `photo` null shows a "No photo" block (no `src` yet: an empty one); `ai` badges an AI image as
// the asset tile does. `video` (with a non-null `photo`) plays the post's MP4 instead of the photo,
// at the rendered aspect; no `src` yet: an empty box. Key it per post and platform so a new post's
// caption starts cut again.
export function PlatformPreview({
  id,
  brand,
  handle,
  at,
  photo,
  text,
  slides = [],
  ai = false,
  video,
}: {
  id: Platform;
  brand: Brand;
  handle: string;
  at: string;
  photo: { src?: string; alt: string } | null;
  slides?: (string | undefined)[]; // a carousel's photos after `photo`
  text: string;
  ai?: boolean;
  video?: { src?: string; poster?: string };
}) {
  const mark = (size: 32 | 40) => (
    <BrandMark
      name={brand.name}
      logo={brand.logo}
      colour={brand.colour}
      size={size}
      className="rounded-full"
    />
  );
  // The crop the API posts: 4:5 on Instagram, square elsewhere (PLATFORM_RULES aspect).
  const crop = id === "instagram" ? "aspect-[4/5]" : "aspect-square";
  const aspect = videoAspect[id];
  const image = photo ? (
    <div className="relative">
      {video ? (
        video.src ? (
          <Video src={video.src} poster={video.poster} alt={photo.alt} aspect={aspect} />
        ) : (
          <div className={`${aspect} w-full bg-muted`} />
        )
      ) : slides.length > 0 ? (
        <Slides photos={[photo.src, ...slides]} alt={photo.alt} crop={crop} />
      ) : photo.src ? (
        // eslint-disable-next-line @next/next/no-img-element -- a fixture or signed URL
        <img src={photo.src} alt={photo.alt} className={`${crop} w-full bg-muted object-cover`} />
      ) : (
        <div className={`${crop} w-full bg-muted`} />
      )}
      {ai && (
        <Badge className="absolute top-2 left-2 border bg-popover text-popover-foreground">
          <Sparkles aria-hidden />
          AI image
        </Badge>
      )}
    </div>
  ) : (
    <div
      className={`flex ${crop} w-full flex-col items-center justify-center gap-2 bg-muted text-muted-foreground`}
    >
      <ImageOff className="size-8" aria-hidden />
      <span className="text-caption">No photo</span>
    </div>
  );
  const name = platformInfo(id).short;

  if (id === "instagram")
    return (
      <figure aria-label={`${name} preview`} className="flex flex-col gap-3 py-3">
        <div className="flex items-center gap-2 px-3">
          {mark(32)}
          <span className="font-semibold">{handle.replace(/^@/, "")}</span>
          <MoreHorizontal className="ml-auto size-5 text-muted-foreground" aria-hidden />
        </div>
        {image}
        <div className={`${actions} px-3`} aria-hidden>
          <Heart />
          <MessageCircle />
          <Send />
          <Bookmark className="ml-auto" />
        </div>
        <div className="flex flex-col gap-1 px-3">
          <Caption id={id} text={text} lead={handle.replace(/^@/, "")} />
          <span className="text-caption text-muted-foreground">
            {formatInTimeZone(at, brand.timezone, "d MMMM")}
          </span>
        </div>
      </figure>
    );

  return (
    <figure aria-label={`${name} preview`} className="flex flex-col gap-3 py-3">
      <div className="flex items-center gap-2 px-3">
        {mark(40)}
        <div className="flex min-w-0 flex-col">
          <span className="truncate font-semibold">{handle}</span>
          <span className="flex items-center gap-1 text-caption text-muted-foreground">
            {formatInTimeZone(at, brand.timezone, "d MMM, HH:mm")}
            <Globe className="size-3" aria-hidden />
          </span>
        </div>
        <MoreHorizontal className="ml-auto size-5 text-muted-foreground" aria-hidden />
      </div>
      <div className="px-3">
        <Caption id={id} text={text} />
      </div>
      {image}
      <div className={`${actions} justify-around border-t px-3 pt-3 text-caption`} aria-hidden>
        {(id === "linkedin" ? linkedinActions : facebookActions).map(({ Icon, label }) => (
          <span key={label} className="inline-flex items-center gap-1.5 font-medium">
            <Icon />
            {label}
          </span>
        ))}
      </div>
    </figure>
  );
}
