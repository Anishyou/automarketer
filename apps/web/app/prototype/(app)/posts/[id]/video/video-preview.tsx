"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import type { HeaderBrand } from "@/components/brand/brand-header";
import type { Post } from "@/components/post/types";
import { VideoEditor, type RenderState } from "@/components/post/video-editor";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";
import { assets } from "@/mocks/assets";
import { videoTemplates } from "@/mocks/posts";

type Show = "ready" | "rendering" | "failed" | "cancelled";

// Where each template puts the words; the real page shows a frame drawn by the API.
const overlay: Record<string, string> = {
  clean: "inset-x-3 bottom-8 rounded-lg bg-foreground/60 px-3 py-2 text-background",
  bold: "inset-x-0 top-1/2 -translate-y-1/2 bg-foreground px-3 py-2 text-title text-background uppercase",
  story: "inset-x-4 top-7 rounded-md bg-background px-2 py-1 font-semibold text-foreground",
};
const photos = Object.fromEntries(assets.map((a) => [a.id, a.src]));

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
  const [show, setShow] = React.useState<Show | "rendered">("ready");
  const [progress, setProgress] = React.useState(0);
  const [voice, setVoice] = React.useState(video.voice);
  const [music, setMusic] = React.useState(video.music);

  React.useEffect(() => {
    if (show !== "rendering") return;
    if (progress < 100) {
      const t = setTimeout(() => setProgress(Math.min(100, progress + 5)), 200);
      return () => clearTimeout(t);
    }
    setShow("rendered");
    toast({
      variant: "success",
      title: "Video rendered",
      description: `It goes out with the post ${formatInTimeZone(post.at, brand.timezone, "EEE d MMM, HH:mm")}.`,
    });
  }, [show, progress, toast, post.at, brand.timezone]);

  const render: RenderState =
    show === "rendering"
      ? { state: "rendering", progress }
      : show === "failed"
        ? {
            state: "stopped",
            title: "The video wasn't changed",
            description: "The new video couldn't be made, so this is the earlier one.",
          }
        : show === "cancelled"
          ? {
              state: "stopped",
              title: "The video wasn't changed",
              description: "The new video was cancelled, so this is the earlier one.",
            }
          : { state: show === "rendered" ? "rendered" : "idle" };

  return (
    <VideoEditor
      basePath="/prototype"
      brand={brand}
      back={{ href: `/prototype/posts/${post.id}`, label: "Post" }}
      aspect="9:16"
      templates={videoTemplates}
      video={{ template: video.template, scenes: video.scenes }}
      photos={photos}
      wantPhoto={() => {}}
      frame={(template, scene) => (
        <>
          {/* eslint-disable-next-line @next/next/no-img-element -- a local fixture image */}
          <img
            src={photos[scene.assetId] ?? ""}
            alt={assets.find((a) => a.id === scene.assetId)?.alt ?? ""}
            className="size-full object-cover"
          />
          {scene.caption && (
            <figcaption className={cn("absolute text-center", overlay[template])}>
              {scene.caption}
            </figcaption>
          )}
        </>
      )}
      render={render}
      onRender={async () => {
        setProgress(0);
        setShow("rendering");
      }}
      onCancel={() => setShow("cancelled")}
      loadPhotos={async (brandId) => ({
        items: assets.filter((a) => a.brandId === brandId),
        next: null,
      })}
      sound={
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
              <Switch id={id} checked={on} onCheckedChange={set} />
            </div>
          ))}
        </section>
      }
    >
      <PrototypeStates hint="See the video ready to render, while rendering, after a failed render or after you cancel one.">
        <PrototypeShow
          value={show === "rendered" ? "ready" : show}
          options={[
            { value: "ready", label: "Ready" },
            { value: "rendering", label: "Rendering" },
            { value: "failed", label: "Render failed" },
            { value: "cancelled", label: "Render cancelled" },
          ]}
          onChange={(v) => {
            setProgress(v === "rendering" ? 35 : 0);
            setShow(v);
          }}
        />
      </PrototypeStates>
    </VideoEditor>
  );
}
