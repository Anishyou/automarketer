"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { ChevronLeft, ChevronRight } from "lucide-react";
import type { Post, VideoTemplate } from "@/components/post/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Switch } from "@/components/ui/switch";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";
import { BrandHeader, BrandTitle, type HeaderBrand } from "../../../brands/[id]/brand-header";
import { BackLink } from "@/components/post/post-detail";

type Show = "ready" | "rendering" | "failed" | "cancelled";

const templates: { value: VideoTemplate; title: string; description: string }[] = [
  { value: "caption-bar", title: "Caption bar", description: "Text in a bar along the bottom" },
  { value: "big-type", title: "Big type", description: "Large words in the middle" },
  { value: "minimal", title: "Minimal", description: "A small label in the top corner" },
];

// Each template places the scene's on-screen text differently over the photo.
const overlay: Record<VideoTemplate, string> = {
  "caption-bar":
    "inset-x-3 bottom-8 rounded-lg bg-background/90 px-3 py-2 text-body font-semibold text-foreground",
  "big-type":
    "inset-x-4 top-1/2 -translate-y-1/2 rounded-lg bg-foreground px-3 py-2 text-center text-title text-background",
  minimal:
    "top-7 left-3 max-w-[70%] rounded-md bg-background/90 px-2 py-1 text-caption font-semibold text-foreground",
};

export function VideoPreview({
  post,
  video,
  brand,
}: {
  post: Post;
  video: NonNullable<Post["video"]>;
  brand: HeaderBrand & { timezone: string };
}) {
  const { show: toast } = useToast();
  const [show, setShow] = React.useState<Show>("ready");
  const [progress, setProgress] = React.useState(0);
  const [rendered, setRendered] = React.useState(false);
  const [template, setTemplate] = React.useState(video.template);
  const [voice, setVoice] = React.useState(video.voice);
  const [music, setMusic] = React.useState(video.music);
  const [current, setCurrent] = React.useState(0);
  const scenes = video.scenes;
  const scene = scenes[current];
  const seconds = scenes.reduce((n, s) => n + s.seconds, 0);
  const rendering = show === "rendering";

  const change =
    <T,>(set: (v: T) => void) =>
    (v: T) => {
      set(v);
      setRendered(false);
    };
  const render = () => {
    setProgress(0);
    setRendered(false);
    setShow("rendering");
  };
  React.useEffect(() => {
    if (show !== "rendering") return;
    if (progress < 100) {
      const t = setTimeout(() => setProgress(Math.min(100, progress + 5)), 200);
      return () => clearTimeout(t);
    }
    setShow("ready");
    setRendered(true);
    toast({
      variant: "success",
      title: "Video rendered",
      description: `It goes out with the post ${formatInTimeZone(post.at, brand.timezone, "EEE d MMM, HH:mm")}.`,
    });
  }, [show, progress, toast, post.at, brand.timezone]);

  return (
    <div data-toasts="top" className="flex flex-col gap-8">
      <BrandHeader brand={brand} current="calendar" />
      <div className="flex flex-col gap-2">
        <BackLink href={`/prototype/posts/${post.id}`}>Post</BackLink>
        <BrandTitle
          title="Video preview"
          badge={rendered && <Badge variant="success">Rendered</Badge>}
          caption={`${scenes.length} scenes, ${seconds} seconds, 9:16 for Reels and Stories`}
          actions={
            <Button onClick={render} loading={rendering}>
              Render video
            </Button>
          }
        />
      </div>

      {rendering && (
        <div className="flex flex-col gap-2 rounded-xl bg-card p-3">
          <div className="flex items-center justify-between gap-3 text-caption">
            <span className="font-medium">Rendering the video</span>
            <span className="tabular-nums">{`${progress}%`}</span>
          </div>
          <Progress value={progress} aria-label="Rendering the video" />
          <Button
            variant="secondary"
            size="sm"
            className="w-max"
            onClick={() => setShow("cancelled")}
          >
            Cancel render
          </Button>
        </div>
      )}
      {show === "failed" && (
        <Banner
          variant="danger"
          title="Couldn't render the video"
          description="The music track didn't load. Try again, or turn music off and render without it."
          action={
            <Button variant="secondary" size="sm" onClick={render}>
              Try again
            </Button>
          }
        />
      )}
      {show === "cancelled" && (
        <Banner
          title="Render cancelled"
          description="Nothing changed on the post. Render again when you're ready."
          action={
            <Button variant="secondary" size="sm" onClick={render}>
              Render again
            </Button>
          }
        />
      )}

      <div className="grid gap-8 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)] lg:items-start">
        <div className="mx-auto flex w-full max-w-64 flex-col gap-3 lg:mx-0 lg:max-w-xs">
          <figure
            aria-label={`Preview, scene ${current + 1} of ${scenes.length}`}
            className="relative aspect-[9/16] w-full overflow-hidden rounded-2xl bg-muted"
          >
            {/* eslint-disable-next-line @next/next/no-img-element -- a local fixture image */}
            <img src={scene.photo.src} alt={scene.photo.alt} className="size-full object-cover" />
            <div aria-hidden className="absolute inset-x-2 top-2 flex gap-1">
              {scenes.map((s, i) => (
                <span
                  key={i}
                  className={cn(
                    "h-1 flex-1 rounded-full",
                    i <= current ? "bg-background" : "bg-background/40",
                  )}
                />
              ))}
            </div>
            <figcaption className={cn("absolute", overlay[template])}>{scene.text}</figcaption>
          </figure>
          <div className="flex items-center justify-between gap-2">
            <Button
              variant="ghost"
              size="icon"
              aria-label="Previous scene"
              disabled={current === 0}
              onClick={() => setCurrent(current - 1)}
            >
              <ChevronLeft aria-hidden />
            </Button>
            <span className="text-caption text-muted-foreground tabular-nums">
              {`Scene ${current + 1} of ${scenes.length}, ${scene.seconds} seconds`}
            </span>
            <Button
              variant="ghost"
              size="icon"
              aria-label="Next scene"
              disabled={current === scenes.length - 1}
              onClick={() => setCurrent(current + 1)}
            >
              <ChevronRight aria-hidden />
            </Button>
          </div>
        </div>

        <div className="flex flex-col gap-8">
          <section aria-labelledby="script" className="flex flex-col gap-3">
            <h2 id="script" className="text-headline">
              Script
            </h2>
            <ol className="flex flex-col gap-1">
              {scenes.map((s, i) => (
                <li key={i}>
                  <button
                    type="button"
                    aria-current={i === current ? "true" : undefined}
                    onClick={() => setCurrent(i)}
                    className="flex w-full items-center gap-3 rounded-xl p-2 text-left transition-colors hover:bg-accent aria-[current=true]:bg-primary-subtle"
                  >
                    <span className="h-16 w-9 shrink-0 overflow-hidden rounded-md bg-muted">
                      {/* eslint-disable-next-line @next/next/no-img-element -- a local fixture image */}
                      <img src={s.photo.src} alt="" className="size-full object-cover" />
                    </span>
                    <span className="flex min-w-0 flex-1 flex-col">
                      <span className="text-caption text-muted-foreground">{`Scene ${i + 1}`}</span>
                      <span className="font-medium">{s.text}</span>
                    </span>
                    <span className="text-caption text-muted-foreground tabular-nums">
                      {`${s.seconds} s`}
                    </span>
                  </button>
                </li>
              ))}
            </ol>
          </section>

          <section aria-labelledby="template" className="flex flex-col gap-3">
            <h2 id="template" className="text-headline">
              Template
            </h2>
            <RadioGroup
              aria-labelledby="template"
              value={template}
              onValueChange={change((v: string) => setTemplate(v as VideoTemplate))}
              className="sm:grid-cols-3"
            >
              {templates.map((t) => (
                <RadioGroupItem
                  key={t.value}
                  value={t.value}
                  title={t.title}
                  description={t.description}
                />
              ))}
            </RadioGroup>
          </section>

          <section aria-labelledby="sound" className="flex flex-col gap-1">
            <h2 id="sound" className="mb-2 text-headline">
              Sound
            </h2>
            {(
              [
                ["voice", "Voice-over", "Reads the on-screen text aloud", voice, setVoice],
                ["music", "Music", "A calm track from the free library", music, setMusic],
              ] as const
            ).map(([id, label, hint, on, set]) => (
              <div key={id} className="flex min-h-11 items-center justify-between gap-4">
                <div className="flex flex-col">
                  <Label htmlFor={id}>{label}</Label>
                  <span className="text-caption text-muted-foreground">{hint}</span>
                </div>
                <Switch id={id} checked={on} onCheckedChange={change(set)} />
              </div>
            ))}
          </section>
        </div>
      </div>

      <PrototypeStates hint="See the video ready to render, while rendering, after a failed render or after you cancel one.">
        <PrototypeShow
          value={show}
          options={[
            { value: "ready", label: "Ready" },
            { value: "rendering", label: "Rendering" },
            { value: "failed", label: "Render failed" },
            { value: "cancelled", label: "Render cancelled" },
          ]}
          onChange={(v) => {
            setRendered(false);
            setProgress(v === "rendering" ? 35 : 0);
            setShow(v);
          }}
        />
      </PrototypeStates>
    </div>
  );
}
