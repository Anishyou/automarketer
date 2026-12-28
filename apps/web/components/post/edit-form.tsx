"use client";

import * as React from "react";
import { formatInTimeZone, fromZonedTime } from "date-fns-tz";
import { zoneName } from "@/components/brand/calendar-preview";
import type { Platform } from "@/components/brand/types";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Alternatives } from "./alternatives";
import type { Alternative, Answer, PostEditValues, ReviewPost, ReviewVariant } from "./types";

// The API's limits (PLATFORM_RULES): the composed caption in code points, and hashtags.
export const CAPTION_LIMIT: Record<Platform, number> = {
  instagram: 2200,
  facebook: 63206,
  google_business: 1500,
  linkedin: 3000,
};
const maxTags = (p: Platform) => (p === "instagram" ? 5 : 15);
const MAX_TAG = 30;
const MAX_ALT = 250;
export const MAX_PHOTOS = 5; // the API's MAX_SLIDES
const YEAR_MS = 366 * 24 * 60 * 60 * 1000;
export const FUTURE = "Pick a time in the future, at most 366 days ahead.";

export type EditField = "caption" | "hashtags" | "photo" | "alt" | "when";

// The open form: the values it opened with (and their version), and what the inputs hold now.
export type EditState = {
  postId: string;
  opened: PostEditValues;
  text: string;
  tags: string;
  comment: string;
  altText: string;
  assetId: string | null;
  slideIds: string[];
  ai: boolean; // a draft photo is AI generated
  date: string;
  time: string;
  errors: Partial<Record<EditField, string>>;
  banner: { title: string; description: string } | null;
  conflict: boolean; // a 409 version conflict: Cancel loads their version
};

const length = (s: string) => Array.from(s).length;
// The caption as the API composes it: text, a blank line, then the hashtags.
export const compose = (text: string, tags: string[]) =>
  tags.length ? `${text}\n\n${tags.map((t) => `#${t}`).join(" ")}` : text;
// NFKC first, as the API does ("＃" and "，" count), then whitespace and commas split; one "#" goes.
export const parseTags = (s: string) =>
  s
    .normalize("NFKC")
    .split(/[\s,]+/)
    .map((t) => t.replace(/^#/, ""))
    .filter(Boolean);
const norm = (t: string) =>
  t
    .normalize("NFKC")
    .replace(/\p{Cf}/gu, "")
    // Python's casefold: upper then lower folds "ß" to "ss" as well.
    .toUpperCase()
    .toLowerCase();

export function openEdit(post: ReviewPost, v: ReviewVariant): EditState {
  const tz = post.brand.timezone;
  const opened: PostEditValues = {
    version: post.version,
    platform: v.platform,
    text: v.text,
    hashtags: v.hashtags,
    firstComment: v.firstComment,
    altText: v.altText,
    assetId: v.assetId,
    slideIds: v.slideIds,
    date: formatInTimeZone(post.startsAt, tz, "yyyy-MM-dd"),
    time: formatInTimeZone(post.startsAt, tz, "HH:mm"),
    startsAt: post.startsAt,
  };
  return {
    postId: post.id,
    opened,
    text: v.text,
    tags: v.hashtags.map((h) => `#${h}`).join(" "),
    comment: v.firstComment ?? "",
    altText: v.altText,
    assetId: v.assetId,
    slideIds: v.slideIds,
    ai: v.aiGenerated,
    date: opened.date,
    time: opened.time,
    errors: {},
    banner: null,
    conflict: false,
  };
}

// What the form holds, in the shape it opened with (an untouched empty comment stays as it was).
export function draftOf(e: EditState): PostEditValues {
  const o = e.opened;
  return {
    ...o,
    text: e.text,
    hashtags: o.platform === "google_business" ? o.hashtags : parseTags(e.tags),
    firstComment: e.comment === (o.firstComment ?? "") ? o.firstComment : e.comment,
    altText: e.altText,
    assetId: e.assetId,
    slideIds: e.slideIds,
    date: e.date,
    time: e.time,
  };
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
export const unchanged = (e: EditState) => same(draftOf(e), e.opened);

// The API's checks, run only on what will be sent.
export function checkEdit(e: EditState, tz: string, now: number) {
  const d = draftOf(e);
  const o = e.opened;
  const errors: EditState["errors"] = {};
  const textSent = d.text !== o.text;
  const tagsSent = !same(d.hashtags, o.hashtags);
  if (textSent && d.text.trim() === "") errors.caption = "Write a caption.";
  else if (textSent || tagsSent) {
    const n = length(compose(d.text, d.hashtags));
    const limit = CAPTION_LIMIT[o.platform];
    if (n > limit) errors.caption = `Keep it under ${limit} characters. It's ${n} now.`;
  }
  if (tagsSent) {
    const seen = new Set(d.hashtags.map(norm));
    const max = maxTags(o.platform);
    if (d.hashtags.length > max) errors.hashtags = `Use up to ${max} hashtags.`;
    else if (d.hashtags.some((t) => length(t) > MAX_TAG))
      errors.hashtags = `Each hashtag can be up to ${MAX_TAG} characters.`;
    else if (d.hashtags.some((t) => /[#\p{Cc}\p{Cf}]/u.test(t)))
      errors.hashtags = "Hashtags can't contain # or spaces.";
    else if (seen.size !== d.hashtags.length) errors.hashtags = "Use each hashtag once.";
  }
  if (d.assetId && (d.assetId !== o.assetId || d.altText !== o.altText)) {
    if (!d.altText.trim()) errors.alt = "Describe the photo in a few words.";
    else if (length(d.altText) > MAX_ALT)
      errors.alt = `Keep it under ${MAX_ALT} characters. It's ${length(d.altText)} now.`;
  }
  if (d.date !== o.date || d.time !== o.time) {
    const at = fromZonedTime(`${d.date}T${d.time}:00`, tz).getTime();
    if (!(at > now && at - now <= YEAR_MS)) errors.when = FUTURE;
  }
  return errors;
}

// A 422 the form can place on a field, in the form's own words.
export function fieldError(code: string | undefined, details: unknown): EditState["errors"] | null {
  const d = (details ?? {}) as { limit?: number; length?: number };
  if (code === "caption_too_long")
    return { caption: `Keep it under ${d.limit} characters. It's ${d.length} now.` };
  if (code === "too_many_hashtags") return { hashtags: `Use up to ${d.limit} hashtags.` };
  if (code === "alt_text_required") return { alt: "Describe the photo in a few words." };
  if (code === "invalid_schedule_time") return { when: FUTURE };
  if (code === "asset_not_usable") return { photo: "That photo can't be used for this post." };
  if (code === "photo_repeated") return { photo: "Each photo can be in the post once." };
  return null;
}

// The in-card edit form for one variant (FR-G2). The card shows the draft in its preview.
export function EditForm({
  edit,
  onChange,
  onSave,
  onCancel,
  onEscape,
  onChangePhoto,
  onAddPhoto,
  onUsePhoto,
  alternatives,
  photos,
  saving,
  photo,
  slides,
  photoButton,
  addButton,
  tz,
  video = false,
}: {
  edit: EditState;
  onChange: (change: Partial<EditState>) => void;
  onSave: () => void;
  onCancel: () => void;
  onEscape: () => void;
  onChangePhoto: () => void;
  onAddPhoto: () => void;
  onUsePhoto: (photo: { id: string; ai: boolean; altText: string }) => void;
  alternatives: (kind: "caption" | "image") => Promise<Answer<Alternative[]>>;
  photos: Record<string, string | null>;
  saving: boolean;
  photo: string | null | undefined; // the draft photo's URL (a video's poster)
  slides: (string | null | undefined)[]; // the URLs of the photos after the first
  photoButton: React.Ref<HTMLButtonElement>;
  addButton: React.RefObject<HTMLButtonElement | null>;
  tz: string;
  video?: boolean; // the draft still holds the post's video
}) {
  const id = React.useId();
  const { errors } = edit;
  const platform = edit.opened.platform;
  const draft = draftOf(edit);
  const described = (field: EditField, help?: string) =>
    [help, errors[field] && `${id}-${field}-error`].filter(Boolean).join(" ") || undefined;
  const error = (field: EditField) =>
    errors[field] && <FieldError id={`${id}-${field}-error`}>{errors[field]}</FieldError>;

  return (
    <form
      className="flex flex-col gap-5"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        onSave();
      }}
      onKeyDown={(e) => {
        // Escape in a Sheet or Dialog opened from here belongs to that layer (portals bubble here).
        if (e.key !== "Escape" || e.defaultPrevented) return;
        if (!e.currentTarget.contains(e.target as Node)) return;
        e.preventDefault();
        onEscape();
      }}
    >
      {edit.banner && (
        <Banner variant="danger" title={edit.banner.title} description={edit.banner.description} />
      )}
      <Field className="max-w-none">
        <Label htmlFor={`${id}-caption`}>Caption</Label>
        <Textarea
          id={`${id}-caption`}
          autoFocus
          rows={6}
          value={edit.text}
          aria-invalid={errors.caption ? true : undefined}
          aria-describedby={described("caption", `${id}-caption-help`)}
          onChange={(e) => onChange({ text: e.target.value })}
        />
        <FieldDescription id={`${id}-caption-help`}>
          {length(compose(draft.text, draft.hashtags))} of {CAPTION_LIMIT[platform]} characters
        </FieldDescription>
        {error("caption")}
        <Alternatives
          kind="caption"
          ask={() => alternatives("caption")}
          inForm={(a) => a.text === edit.text}
          onUse={(a) =>
            onChange({
              text: a.text,
              ...(platform !== "google_business" && {
                tags: a.hashtags.map((h) => `#${h}`).join(" "),
              }),
              ...(platform === "instagram" && { comment: a.firstComment ?? "" }),
              errors: { ...errors, caption: undefined, hashtags: undefined },
            })
          }
        />
      </Field>
      {platform !== "google_business" && (
        <Field className="max-w-none">
          <Label htmlFor={`${id}-tags`}>Hashtags</Label>
          <Input
            id={`${id}-tags`}
            value={edit.tags}
            aria-invalid={errors.hashtags ? true : undefined}
            aria-describedby={described("hashtags", `${id}-tags-help`)}
            onChange={(e) => onChange({ tags: e.target.value })}
          />
          <FieldDescription id={`${id}-tags-help`}>
            Up to {maxTags(platform)}, separated by spaces.
          </FieldDescription>
          {error("hashtags")}
        </Field>
      )}
      {platform === "instagram" && (
        <Field className="max-w-none">
          <Label htmlFor={`${id}-comment`}>First comment</Label>
          <Textarea
            id={`${id}-comment`}
            rows={2}
            maxLength={500}
            value={edit.comment}
            aria-describedby={`${id}-comment-help`}
            onChange={(e) => onChange({ comment: e.target.value })}
          />
          <FieldDescription id={`${id}-comment-help`}>
            Posted under the photo. Leave it empty for none.
          </FieldDescription>
        </Field>
      )}
      <Field>
        <span className="text-caption font-medium">Photo</span>
        {video && (
          <FieldDescription id={`${id}-photo-help`}>
            This post is a video. Choosing a photo replaces the video.
          </FieldDescription>
        )}
        <div className="flex items-center gap-3">
          <span className="size-14 shrink-0 overflow-hidden rounded-lg bg-muted">
            {photo && (
              // eslint-disable-next-line @next/next/no-img-element -- a signed URL or a fixture
              <img src={photo} alt="" className="size-full object-cover" />
            )}
          </span>
          <Button
            ref={photoButton}
            type="button"
            variant="secondary"
            aria-invalid={errors.photo ? true : undefined}
            aria-describedby={described("photo", video ? `${id}-photo-help` : undefined)}
            onClick={onChangePhoto}
          >
            Change photo
          </Button>
        </div>
        {edit.assetId && !video && platform !== "google_business" && (
          <>
            {slides.length > 0 && (
              <ol className="flex flex-wrap gap-3" aria-label="More photos">
                {slides.map((src, i) => (
                  <li key={edit.slideIds[i]} className="flex flex-col items-center gap-1">
                    <span className="grid size-14 place-items-center overflow-hidden rounded-lg bg-muted text-caption text-muted-foreground">
                      {src === null && "Deleted"}
                      {src && (
                        // eslint-disable-next-line @next/next/no-img-element -- a signed URL or a fixture
                        <img src={src} alt="" className="size-full object-cover" />
                      )}
                    </span>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      aria-label={`Remove photo ${i + 2}`}
                      onClick={() => {
                        onChange({ slideIds: edit.slideIds.filter((_, n) => n !== i) });
                        // This button goes away with its photo.
                        requestAnimationFrame(() => addButton.current?.focus());
                      }}
                    >
                      Remove
                    </Button>
                  </li>
                ))}
              </ol>
            )}
            {slides.length + 1 < MAX_PHOTOS && (
              <Button
                ref={addButton}
                type="button"
                variant="secondary"
                size="sm"
                className="w-fit"
                onClick={onAddPhoto}
              >
                Add a photo
              </Button>
            )}
            <FieldDescription>
              {slides.length > 0
                ? `A carousel of ${slides.length + 1} photos. It can have up to ${MAX_PHOTOS}.`
                : `Add up to ${MAX_PHOTOS - 1} more to make it a carousel.`}
            </FieldDescription>
          </>
        )}
        {error("photo")}
        <Alternatives
          kind="image"
          ask={() => alternatives("image")}
          inForm={(a) => a.assetId === edit.assetId}
          onUse={(a) => onUsePhoto({ id: a.assetId!, ai: a.ai, altText: a.altText })}
          photos={photos}
        />
      </Field>
      {edit.assetId && (
        <Field className="max-w-none">
          <Label htmlFor={`${id}-alt`}>{video ? "Video description" : "Photo description"}</Label>
          <Input
            id={`${id}-alt`}
            maxLength={MAX_ALT}
            value={edit.altText}
            aria-invalid={errors.alt ? true : undefined}
            aria-describedby={described("alt", `${id}-alt-help`)}
            onChange={(e) => onChange({ altText: e.target.value })}
          />
          <FieldDescription id={`${id}-alt-help`}>
            Read out to people who can&apos;t see the {video ? "video" : "photo"}.
          </FieldDescription>
          {error("alt")}
        </Field>
      )}
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 text-caption font-medium">Goes out</legend>
        <div className="flex flex-wrap gap-3">
          <Field className="w-auto">
            <Label htmlFor={`${id}-date`}>Date</Label>
            <Input
              id={`${id}-date`}
              type="date"
              value={edit.date}
              aria-invalid={errors.when ? true : undefined}
              aria-describedby={described("when", `${id}-zone`)}
              onChange={(e) => onChange({ date: e.target.value })}
            />
          </Field>
          <Field className="w-auto">
            <Label htmlFor={`${id}-time`}>Time</Label>
            <Input
              id={`${id}-time`}
              type="time"
              value={edit.time}
              aria-invalid={errors.when ? true : undefined}
              aria-describedby={described("when", `${id}-zone`)}
              onChange={(e) => onChange({ time: e.target.value })}
            />
          </Field>
        </div>
        <FieldDescription id={`${id}-zone`}>{zoneName(tz)}</FieldDescription>
        {error("when")}
      </fieldset>
      <div className="flex gap-2">
        <Button type="submit" loading={saving}>
          Save changes
        </Button>
        <Button type="button" variant="secondary" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
