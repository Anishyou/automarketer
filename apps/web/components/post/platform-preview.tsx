"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import {
  Bookmark,
  Globe,
  Heart,
  MessageCircle,
  MoreHorizontal,
  Repeat2,
  Send,
  Share2,
  ThumbsUp,
} from "lucide-react";
import { BrandMark } from "@/components/brand/brand-mark";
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
  const cut = !open && text.length > rule.shows;
  return (
    <p className="text-body whitespace-pre-line">
      {lead && <span className="font-semibold">{lead} </span>}
      {cut ? `${text.slice(0, rule.shows).trimEnd()}…` : text}
      {cut && (
        <>
          {" "}
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="rounded-sm text-muted-foreground hover:underline"
          >
            {rule.more}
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

// A post as the app will show it: same order, same truncation, the photo at that app's crop.
export function PlatformPreview({
  id,
  brand,
  handle,
  at,
  photo,
  text,
}: {
  id: Platform;
  brand: Brand;
  handle: string;
  at: string;
  photo: { src: string; alt: string };
  text: string;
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
  const image = (
    // eslint-disable-next-line @next/next/no-img-element -- a local fixture image
    <img src={photo.src} alt={photo.alt} className="aspect-[4/5] w-full bg-muted object-cover" />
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
