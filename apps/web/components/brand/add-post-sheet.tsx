"use client";

import * as React from "react";
import { flushSync } from "react-dom";
import Link from "next/link";
import { fromZonedTime } from "date-fns-tz";
import { FUTURE } from "@/components/post/edit-form";
import type { Answer } from "@/components/post/types";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { zoneName } from "./calendar-preview";
import { platforms, type CalendarSlot, type Platform, type Strategy } from "./types";

export const AHEAD = 366 * 86_400_000; // the latest a post may move to or be added at, as the API allows
const MAX_IDEA = 120;
const FORMATS: CalendarSlot["format"][] = ["Image", "Carousel", "Video"];

export type NewSlot = Pick<CalendarSlot, "at" | "platform" | "pillar" | "format" | "idea">;

// Adding, removing and a new idea for a slot (FR-D4). The callbacks change the calendar's items
// before they resolve, and never reject: a refusal carries the API's status and code. `onNewIdea`
// resolves once its job ends: code "skipped" for a skipped one, "failed" for a dead one.
export type SlotEditing = {
  strategy: Pick<Strategy, "cadence" | "pillars"> | null; // the saved one; null: no Add post
  onAdd: (slot: NewSlot) => Promise<Answer<string>>; // the new slot's id
  onRemove: (id: string) => Promise<Answer<null>>;
  onNewIdea: (id: string) => Promise<Answer<null>>;
};

export type Refusal = Extract<Answer<never>, { ok: false }>;
export const needsStrategy = (r: Refusal) => r.code === "strategy_not_saved";

// What a refused change says, by the API's code.
export function refusalCopy(
  action: "add" | "remove" | "idea",
  { status, code }: Refusal,
): { title: string; description: string } {
  const failed = {
    add: "Couldn't add the post",
    remove: "Couldn't remove the post",
    idea: "Couldn't write a new idea",
  }[action];
  const [title, description] =
    code === "slot_has_post"
      ? ["This post is written or being written", "Change it in Review."]
      : code === "slot_started"
        ? ["This post's time has passed", "Only upcoming posts can change."]
        : code === "calendar_slot_not_found"
          ? ["This post isn't on the calendar any more", "We loaded the calendar again."]
          : code === "strategy_not_saved"
            ? ["Save your strategy first", "We plan the calendar from your saved strategy."]
            : code === "unknown_platform" || code === "unknown_pillar"
              ? ["Your strategy changed", "Choose the platform and pillar again."]
              : status === 403
                ? [
                    `You can't ${action === "add" ? "add" : "change"} posts for this brand`,
                    "Ask someone who can edit it.",
                  ]
                : code === "skipped"
                  ? [failed, "The post or your strategy changed while we wrote it. Try again."]
                  : code === "failed"
                    ? [failed, "This idea stays as it is. Try again, or come back later."]
                    : status === 422
                      ? [failed, "Check what you entered and try again."]
                      : [failed, "Check your connection and try again."];
  return { title, description };
}

// The add form. It opens on `day`; closing it keeps the idea and choices until they are added.
export function AddPostSheet({
  open,
  onOpenChange,
  onCloseAutoFocus,
  strategy,
  strategyHref,
  onAdd,
  day,
  today,
  lastDay,
  now,
  tz,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCloseAutoFocus: (e: Event) => void;
  strategy: NonNullable<SlotEditing["strategy"]>;
  strategyHref: string;
  onAdd: SlotEditing["onAdd"];
  day: string;
  today: string;
  lastDay: string;
  now: number;
  tz: string;
}) {
  const id = React.useId();
  const [idea, setIdea] = React.useState("");
  const [pickedPlatform, setPlatform] = React.useState<Platform | null>(null);
  const [pickedPillar, setPillar] = React.useState<string | null>(null);
  const [pickedFormat, setFormat] = React.useState<CalendarSlot["format"]>("Image");
  const [date, setDate] = React.useState(day);
  const [pickedTime, setTime] = React.useState<string | null>(null);
  const [errors, setErrors] = React.useState<{ idea?: string; when?: string }>({});
  const [refusal, setRefusal] = React.useState<Refusal | null>(null);
  const [sending, setSending] = React.useState(false);
  const ideaRef = React.useRef<HTMLTextAreaElement>(null);
  const timeRef = React.useRef<HTMLInputElement>(null);
  const whenRef = React.useRef<HTMLFieldSetElement>(null);
  const submitRef = React.useRef<HTMLButtonElement>(null);

  React.useEffect(() => {
    if (!open) return;
    setDate(day);
    setTime(null);
    setErrors({});
    setRefusal(null);
  }, [open, day]);

  // The time takes focus; its error is under it, below a phone's fold.
  React.useEffect(() => {
    if (errors.when) whenRef.current?.scrollIntoView({ block: "nearest" });
  }, [errors]);

  // Choices the strategy no longer has fall back to its first ones.
  const offered = platforms.filter((p) => strategy.cadence[p.id]);
  const where = offered.find((p) => p.id === pickedPlatform) ?? offered[0];
  const pillar = strategy.pillars.find((p) => p.name === pickedPillar) ?? strategy.pillars[0];
  if (!where || !pillar) return null;
  const imagesOnly = where.id === "google_business";
  const format = imagesOnly ? "Image" : pickedFormat;
  const time = pickedTime ?? strategy.cadence[where.id]!.time;

  const submit = async () => {
    const at = fromZonedTime(`${date}T${time}:00`, tz);
    const ahead = at.getTime() - now;
    const found = {
      idea: idea.trim() ? undefined : "Write an idea in a few words.",
      when: ahead > 0 && ahead <= AHEAD ? undefined : FUTURE,
    };
    setErrors(found);
    setRefusal(null);
    if (found.idea) return ideaRef.current?.focus();
    if (found.when) return timeRef.current?.focus();
    setSending(true);
    const answer = await onAdd({
      at: at.toISOString(),
      platform: where.id,
      pillar: pillar.name,
      format,
      idea: idea.trim(),
    });
    const when = answer.ok
      ? undefined
      : answer.code === "slot_too_close"
        ? `Another ${where.short} post is less than 2 hours away. Pick another time.`
        : answer.code === "invalid_slot_time"
          ? FUTURE
          : undefined;
    // Rendered now, so the button can take focus back.
    flushSync(() => {
      setSending(false);
      if (answer.ok) setIdea("");
      else if (when) setErrors({ when });
      else setRefusal(answer);
    });
    if (!answer.ok) (when ? timeRef : submitRef).current?.focus();
  };

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        onOpenAutoFocus={(e) => {
          e.preventDefault();
          ideaRef.current?.focus();
        }}
        onCloseAutoFocus={onCloseAutoFocus}
      >
        <SheetHeader>
          <SheetTitle>Add a post</SheetTitle>
          <SheetDescription>
            We write it from your idea. Until it&apos;s written, generating the next 4 weeks again
            replaces it.
          </SheetDescription>
        </SheetHeader>
        <form
          className="flex flex-col gap-5"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          <Field className="max-w-none">
            <Label htmlFor={`${id}-idea`}>Idea</Label>
            <Textarea
              ref={ideaRef}
              id={`${id}-idea`}
              rows={3}
              maxLength={MAX_IDEA}
              value={idea}
              aria-invalid={errors.idea ? true : undefined}
              aria-describedby={`${id}-idea-help${errors.idea ? ` ${id}-idea-error` : ""}`}
              // The API takes one line: a pasted or typed line break becomes a space.
              onChange={(e) => setIdea(e.target.value.replace(/\p{Cc}+/gu, " "))}
            />
            <FieldDescription id={`${id}-idea-help`}>
              {`What the post is about, in up to ${MAX_IDEA} characters.`}
            </FieldDescription>
            {errors.idea && <FieldError id={`${id}-idea-error`}>{errors.idea}</FieldError>}
          </Field>
          <Field className="max-w-none">
            <Label htmlFor={`${id}-platform`}>Platform</Label>
            <Select value={where.id} onValueChange={(v) => setPlatform(v as Platform)}>
              <SelectTrigger id={`${id}-platform`}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {offered.map((p) => (
                  <SelectItem key={p.id} value={p.id}>
                    {p.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field className="max-w-none">
            <Label htmlFor={`${id}-pillar`}>Pillar</Label>
            <Select value={pillar.name} onValueChange={setPillar}>
              <SelectTrigger id={`${id}-pillar`}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {strategy.pillars.map((p) => (
                  <SelectItem key={p.name} value={p.name}>
                    {p.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field className="max-w-none">
            <span id={`${id}-format`} className="text-caption font-medium">
              Format
            </span>
            <ToggleGroup
              type="single"
              aria-labelledby={`${id}-format`}
              aria-describedby={imagesOnly ? `${id}-format-help` : undefined}
              value={format}
              onValueChange={(v) => v && setFormat(v as CalendarSlot["format"])}
            >
              {FORMATS.map((f) => (
                <ToggleGroupItem key={f} value={f} disabled={imagesOnly && f !== "Image"}>
                  {f}
                </ToggleGroupItem>
              ))}
            </ToggleGroup>
            {imagesOnly && (
              <FieldDescription id={`${id}-format-help`}>
                Google Business Profile posts are images.
              </FieldDescription>
            )}
          </Field>
          <fieldset ref={whenRef} className="flex flex-col gap-2">
            <legend className="sr-only">When</legend>
            <div className="flex flex-wrap gap-3">
              <Field className="w-auto">
                <Label htmlFor={`${id}-date`}>Date</Label>
                <Input
                  id={`${id}-date`}
                  type="date"
                  min={today}
                  max={lastDay}
                  value={date}
                  aria-invalid={errors.when ? true : undefined}
                  aria-describedby={`${id}-zone${errors.when ? ` ${id}-when-error` : ""}`}
                  onChange={(e) => setDate(e.target.value)}
                />
              </Field>
              <Field className="w-auto">
                <Label htmlFor={`${id}-time`}>Time</Label>
                <Input
                  ref={timeRef}
                  id={`${id}-time`}
                  type="time"
                  value={time}
                  aria-invalid={errors.when ? true : undefined}
                  aria-describedby={`${id}-zone${errors.when ? ` ${id}-when-error` : ""}`}
                  onChange={(e) => setTime(e.target.value)}
                />
              </Field>
            </div>
            <FieldDescription id={`${id}-zone`}>{zoneName(tz)}</FieldDescription>
            {errors.when && <FieldError id={`${id}-when-error`}>{errors.when}</FieldError>}
          </fieldset>
          {refusal && (
            <Banner
              variant="danger"
              {...refusalCopy("add", refusal)}
              action={
                needsStrategy(refusal) && (
                  <Button variant="secondary" size="sm" asChild>
                    <Link href={strategyHref}>Go to strategy</Link>
                  </Button>
                )
              }
            />
          )}
          <Button ref={submitRef} type="submit" loading={sending} className="self-start">
            Add post
          </Button>
        </form>
      </SheetContent>
    </Sheet>
  );
}
