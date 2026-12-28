"use client";

import * as React from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import type { Asset } from "@/components/assets/types";
import { BrandHeader, BrandTitle, type HeaderBrand } from "@/components/brand/brand-header";
import { useReturnFocus } from "@/components/brand/return-focus";
import { PhotoPicker, type PhotoPage } from "@/components/post/photo-picker";
import { BackLink } from "@/components/post/post-detail";
import type { VideoEdit, VideoScene, VideoTemplate } from "@/components/post/types";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Field, FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { DisabledReason } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

const MAX_WORDS = 12; // the API's limits
const MAX_CHARS = 80;
const tooLong = (text: string) => text.trim().split(/\s+/).length > MAX_WORDS;

// The API's aspects, written out so Tailwind finds the classes.
const frames: Record<string, string> = {
  "9:16": "aspect-[9/16] max-w-64 lg:max-w-xs",
  "1:1": "aspect-square max-w-xs",
  "16:9": "aspect-video max-w-md lg:max-w-xs",
};

export type RenderState =
  | { state: "idle" }
  | { state: "rendering"; progress: number }
  | { state: "rendered" }
  | { state: "stopped"; title: string; description: string };

// A slideshow video's script (FR-F3) and template (FR-F7): the words and the photo of each scene, a
// frame of the scene as the video will show it, and rendering the video again.
export function VideoEditor({
  basePath,
  brand,
  back,
  aspect,
  templates,
  video,
  photos,
  wantPhoto,
  frame,
  render,
  onRender,
  onCancel,
  locked,
  loadPhotos,
  sound,
  children,
}: {
  basePath: string;
  brand: HeaderBrand;
  back: { href: string; label: string };
  aspect: string;
  templates: VideoTemplate[];
  video: VideoEdit; // as it was rendered; changes stay here until Render video
  photos: Record<string, string | null | undefined>; // URL per asset id, null when it is gone
  wantPhoto: (assetId: string) => void;
  frame: (template: string, scene: VideoScene) => React.ReactNode;
  render: RenderState;
  onRender: (edit: VideoEdit) => Promise<void>;
  onCancel: () => void;
  locked?: string; // why the video can't be changed now
  loadPhotos: (brandId: string, cursor: string | null) => Promise<PhotoPage>;
  sound?: React.ReactNode;
  children?: React.ReactNode;
}) {
  const [edit, setEdit] = React.useState(video);
  const [current, setCurrent] = React.useState(0);
  const [picking, setPicking] = React.useState(false);
  const [sending, setSending] = React.useState(false);
  const [sent, setSent] = React.useState<VideoEdit | null>(null);
  const pickerFocus = useReturnFocus();
  const id = React.useId();
  const { scenes, template } = edit;
  const scene = scenes[current];
  const rendering = render.state === "rendering";
  const off = Boolean(locked) || rendering;

  React.useEffect(() => scenes.forEach((s) => wantPhoto(s.assetId)), [scenes, wantPhoto]);

  const change = (n: number, patch: Partial<VideoScene>) =>
    setEdit((e) => ({ ...e, scenes: e.scenes.map((s, i) => (i === n ? { ...s, ...patch } : s)) }));
  const send = async () => {
    const wrong = scenes.findIndex((s) => tooLong(s.caption));
    if (wrong >= 0) {
      setCurrent(wrong);
      return document.getElementById(`${id}-scene-${wrong}`)?.focus();
    }
    setSending(true);
    setSent(edit);
    await onRender(edit);
    setSending(false);
  };

  return (
    <div data-toasts="top" className="flex flex-col gap-8">
      <BrandHeader basePath={basePath} brand={brand} current="calendar" />
      <div className="flex flex-col gap-2">
        <BackLink href={back.href}>{back.label}</BackLink>
        <BrandTitle
          title="Video preview"
          badge={
            render.state === "rendered" &&
            edit === sent && <Badge variant="success">Rendered</Badge>
          }
          caption={`${scenes.length} scenes, ${aspect}`}
          actions={
            <DisabledReason reason={locked}>
              <Button
                onClick={() => void send()}
                loading={sending || rendering}
                disabled={Boolean(locked)}
              >
                Render video
              </Button>
            </DisabledReason>
          }
        />
      </div>

      {rendering && (
        <div className="flex flex-col gap-2 rounded-xl bg-card p-3">
          <div className="flex items-center justify-between gap-3 text-caption">
            <span className="font-medium">Rendering the video</span>
            <span className="tabular-nums">{`${render.progress}%`}</span>
          </div>
          <Progress value={render.progress} aria-label="Rendering the video" />
          <Button variant="secondary" size="sm" className="w-max" onClick={onCancel}>
            Cancel render
          </Button>
        </div>
      )}
      {render.state === "stopped" && (
        <Banner
          title={render.title}
          description={render.description}
          action={
            !locked && (
              <Button variant="secondary" size="sm" onClick={() => void send()} loading={sending}>
                Render again
              </Button>
            )
          }
        />
      )}

      <div className="grid gap-8 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)] lg:items-start">
        <div className="mx-auto flex w-full flex-col items-center gap-3 lg:mx-0 lg:max-w-xs">
          <figure
            aria-label={`Preview, scene ${current + 1} of ${scenes.length}`}
            className={cn("relative w-full overflow-hidden rounded-2xl bg-muted", frames[aspect])}
          >
            {frame(template, scene)}
          </figure>
          <div className="flex w-full items-center justify-between gap-2">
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
              {`Scene ${current + 1} of ${scenes.length}`}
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
          <section aria-labelledby={`${id}-script`} className="flex flex-col gap-3">
            <div className="flex flex-col gap-1">
              <h2 id={`${id}-script`} className="text-headline">
                Script
              </h2>
              <p className="text-caption text-muted-foreground">
                {`Up to ${MAX_WORDS} words on each photo. Leave a scene empty to show only the photo.`}
              </p>
            </div>
            <ol className="flex flex-col gap-1">
              {scenes.map((s, i) => {
                const src = photos[s.assetId];
                const input = `${id}-scene-${i}`;
                const error = tooLong(s.caption);
                return (
                  <li
                    key={i}
                    aria-current={i === current ? "true" : undefined}
                    onFocus={() => setCurrent(i)}
                    className="flex items-start gap-3 rounded-xl p-2 aria-[current=true]:bg-primary-subtle"
                  >
                    <button
                      type="button"
                      aria-label={`Show scene ${i + 1}${src === null ? ", its photo is gone" : ""}`}
                      onClick={() => setCurrent(i)}
                      className="h-16 w-11 shrink-0 overflow-hidden rounded-md bg-muted text-caption text-muted-foreground"
                    >
                      {src === null && "Gone"}
                      {src && (
                        // eslint-disable-next-line @next/next/no-img-element -- a signed URL or a fixture
                        <img src={src} alt="" className="size-full object-cover" />
                      )}
                    </button>
                    <Field className="max-w-none min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <Label htmlFor={input}>{`Scene ${i + 1}`}</Label>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          disabled={off}
                          aria-label={`Change photo of scene ${i + 1}`}
                          onClick={() => {
                            setCurrent(i);
                            pickerFocus.remember();
                            setPicking(true);
                          }}
                        >
                          Change photo
                        </Button>
                      </div>
                      <Input
                        id={input}
                        value={s.caption}
                        maxLength={MAX_CHARS}
                        disabled={off}
                        aria-invalid={error ? true : undefined}
                        aria-describedby={error ? `${input}-error` : undefined}
                        onChange={(e) => change(i, { caption: e.target.value })}
                      />
                      {error && (
                        <FieldError
                          id={`${input}-error`}
                        >{`Use at most ${MAX_WORDS} words.`}</FieldError>
                      )}
                    </Field>
                  </li>
                );
              })}
            </ol>
          </section>

          <section aria-labelledby={`${id}-template`} className="flex flex-col gap-3">
            <h2 id={`${id}-template`} className="text-headline">
              Template
            </h2>
            <RadioGroup
              aria-labelledby={`${id}-template`}
              value={template}
              disabled={off}
              onValueChange={(v) => setEdit((e) => ({ ...e, template: v }))}
              className="sm:grid-cols-3"
            >
              {templates.map((t) => (
                <RadioGroupItem
                  key={t.id}
                  value={t.id}
                  title={t.label}
                  description={t.description}
                />
              ))}
            </RadioGroup>
          </section>
          {sound}
        </div>
      </div>

      <PhotoPicker
        realOnly
        open={picking}
        onOpenChange={setPicking}
        brandId={brand.id}
        current={scene.assetId}
        loadPhotos={loadPhotos}
        onChoose={(a: Asset) => {
          change(current, { assetId: a.id });
          setPicking(false);
        }}
        assetsHref={`${basePath}/brands/${encodeURIComponent(brand.id)}/assets`}
        onCloseAutoFocus={pickerFocus.onCloseAutoFocus}
      />
      {children}
    </div>
  );
}
