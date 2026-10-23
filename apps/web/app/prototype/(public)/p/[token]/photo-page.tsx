"use client";

import * as React from "react";
import { CircleCheck, Clock } from "lucide-react";
import { UploadQueue } from "@/components/assets/upload-queue";
import { BrandMark } from "@/components/brand/brand-mark";
import { shotIcons, type Shot } from "@/components/brand/types";
import {
  PrototypeAction,
  PrototypeStates,
  PrototypeSwitch,
} from "@/components/prototype/prototype-states";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import { useSimulatedUploads } from "@/app/prototype/simulated-uploads";

const CAP = 30;

type Request = {
  brandName: string;
  logo: string | null;
  colour: string | null;
  shots: Shot[];
  pin: string | null;
  expired: boolean;
  until: string;
};

// The brand's colour band with its mark overlapping it, so the owner recognises their business.
function Masthead({ request }: { request: Request }) {
  return (
    <div className="flex flex-col">
      <div
        className={cn("h-24 ring-1 ring-border ring-inset", !request.colour && "bg-card")}
        style={request.colour ? { backgroundColor: request.colour } : undefined}
      />
      <div className="mx-auto -mt-8 w-full max-w-md px-4">
        <BrandMark
          name={request.brandName}
          logo={request.logo}
          colour={request.colour}
          size={64}
          className="ring-4 ring-background"
        />
      </div>
    </div>
  );
}

// Fixed at the bottom on every width, over a blur, clear of the safe area.
function ActionBar({ children }: { children: React.ReactNode }) {
  return (
    <div className="fixed inset-x-0 bottom-0 z-30 border-t bg-background px-4 pt-4 pb-[calc(16px+env(safe-area-inset-bottom))] supports-[backdrop-filter]:bg-background/80 supports-[backdrop-filter]:backdrop-blur-xl">
      <div className="mx-auto flex w-full max-w-md gap-2">{children}</div>
    </div>
  );
}

export function PhotoPage({
  request,
  sender,
  samples,
}: {
  request: Request | null;
  sender: { name: string; email: string };
  samples: string[];
}) {
  const [unlocked, setUnlocked] = React.useState(false);
  const [pin, setPin] = React.useState("");
  const [pinError, setPinError] = React.useState(false);
  const [fail, setFail] = React.useState(false);
  const [capped, setCapped] = React.useState<number | null>(null);
  const [finished, setFinished] = React.useState(false);
  const uploads = useSimulatedUploads("Couldn't send this photo.", () => {});
  const input = React.useRef<HTMLInputElement>(null);
  const heading = React.useRef<HTMLHeadingElement>(null);
  const queue = React.useRef<HTMLElement>(null);

  // Done and Send more photos swap the whole page: start it at the top, focus on its h1.
  const swapped = React.useRef(false);
  React.useEffect(() => {
    if (!swapped.current) {
      swapped.current = true;
      return;
    }
    if (document.scrollingElement) document.scrollingElement.scrollTop = 0;
    heading.current?.focus({ preventScroll: true });
  }, [finished]);

  // The pill sits 16 px above the action bar.
  const frame = (children: React.ReactNode, band = true) => (
    <div className="flex min-h-dvh flex-col [--bottom-bar:calc(76px+env(safe-area-inset-bottom))]">
      {band && request && <Masthead request={request} />}
      <main className="mx-auto flex w-full max-w-md flex-1 flex-col gap-8 px-4 pt-6 pb-40">
        {children}
      </main>
    </div>
  );

  if (!request || request.expired)
    return frame(
      <div className="flex flex-col items-start gap-4">
        {request ? (
          <Clock className="size-12 text-muted-foreground" aria-hidden />
        ) : (
          <div aria-hidden className="size-16 rounded-lg border-2 border-dashed border-input" />
        )}
        <h1 className="text-display">
          {request ? "This link has expired" : "This link doesn't work"}
        </h1>
        <p className="text-body text-muted-foreground">
          {request
            ? `Links work for 7 days. Ask ${sender.name} for a new one.`
            : "Check you opened the whole link, or ask the person who sent it."}
        </p>
        {request && (
          <Button asChild size="lg" className="w-full">
            <a
              href={`mailto:${sender.email}?subject=New%20photo%20link`}
            >{`Email ${sender.name}`}</a>
          </Button>
        )}
      </div>,
    );

  if (request.pin && !unlocked)
    return frame(
      <form
        noValidate
        className="flex flex-col items-start gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (pin === request.pin) setUnlocked(true);
          else setPinError(true);
        }}
      >
        <h1 className="text-display">Enter your PIN</h1>
        <p className="text-body text-muted-foreground">
          {`${request.brandName} gave you a 4-digit PIN with this link.`}
        </p>
        <div className="flex w-full flex-col gap-2">
          <Label htmlFor="photo-pin">PIN</Label>
          <Input
            id="photo-pin"
            inputMode="numeric"
            maxLength={4}
            autoComplete="one-time-code"
            className="h-14 max-w-48 text-title tracking-widest tabular-nums"
            value={pin}
            aria-invalid={pinError || undefined}
            aria-describedby={pinError ? "photo-pin-error" : undefined}
            onChange={(e) => setPin(e.target.value)}
          />
          {pinError && (
            <FieldError id="photo-pin-error">
              {`That PIN isn't right. Check the message from ${request.brandName} and try again.`}
            </FieldError>
          )}
        </div>
        <ActionBar>
          <Button type="submit" size="lg" className="flex-1">
            Continue
          </Button>
        </ActionBar>
      </form>,
    );

  const items = uploads.items;
  const sent = items.filter((i) => i.status === "done").length;
  const busy = items.some((i) => i.status === "uploading");

  if (finished)
    return frame(
      <>
        <div className="flex flex-col items-start gap-4">
          <CircleCheck className="size-12 text-success" aria-hidden />
          <h1 ref={heading} tabIndex={-1} className="text-display focus:outline-none">
            {`Thanks, ${request.brandName} has your photos`}
          </h1>
          <p className="text-body text-muted-foreground">
            {`${sent} ${sent === 1 ? "photo" : "photos"} sent. You can close this page.`}
          </p>
        </div>
        <ul className="grid grid-cols-2 gap-2 min-[480px]:grid-cols-3">
          {items
            .filter((i) => i.status === "done" && i.thumb)
            .map((i) => (
              <li key={i.id}>
                {/* eslint-disable-next-line @next/next/no-img-element -- a just-picked file */}
                <img
                  src={i.thumb!}
                  alt=""
                  className="aspect-square w-full rounded-md object-cover"
                />
              </li>
            ))}
        </ul>
        <ActionBar>
          <Button
            variant="secondary"
            size="lg"
            className="flex-1"
            onClick={() => {
              uploads.clear(() => true);
              setCapped(null);
              setFinished(false);
            }}
          >
            Send more photos
          </Button>
        </ActionBar>
      </>,
    );

  const pick = (files: File[]) => {
    const room = CAP - items.length;
    const fits = files.slice(0, room);
    setCapped(files.length > room ? fits.length : null);
    uploads.add(
      fits.map((f) => ({ name: f.name, size: f.size, thumb: URL.createObjectURL(f) })),
      fail,
    );
    if (fail && fits.length) setFail(false);
    // The picked photos sit below the shot list; show them.
    setTimeout(() => queue.current?.scrollIntoView({ block: "start" }));
  };

  return frame(
    <>
      <div className="flex flex-col gap-3">
        <h1 ref={heading} tabIndex={-1} className="text-display focus:outline-none">
          {`Send photos to ${request.brandName}`}
        </h1>
        <p className="text-body text-muted-foreground">
          {`${sender.name} is setting up ${request.brandName}'s posts and would love a few real photos.`}
        </p>
      </div>
      <section className="flex flex-col gap-2">
        <h2 className="text-headline">What to send</h2>
        <ul className="flex flex-col">
          {request.shots.map((s) => {
            const Icon = shotIcons[s.icon];
            return (
              <li key={s.text} className="flex min-h-11 items-center gap-3 text-body">
                <Icon className="size-5 shrink-0 text-muted-foreground" aria-hidden />
                {s.text}
              </li>
            );
          })}
        </ul>
        <p className="text-caption text-muted-foreground">
          Phone photos are fine. Daylight works best.
        </p>
      </section>
      {(capped !== null || items.length > 0) && (
        <section ref={queue} className="flex scroll-mt-6 flex-col gap-4">
          {capped !== null && (
            <Banner
              variant="warning"
              title={`You can send up to ${CAP} photos`}
              description={
                capped ? `We added the first ${capped} you picked.` : "None of these were added."
              }
            />
          )}
          {items.length > 0 && (
            <UploadQueue items={items} doneLabel="Sent" layout="grid" onRetry={uploads.retry} />
          )}
          <p className="sr-only" aria-live="polite">
            {items.length ? `${sent} of ${items.length} sent` : ""}
          </p>
        </section>
      )}
      <div className="flex flex-col gap-1">
        {items.length > 0 && (
          <p className="text-caption text-muted-foreground tabular-nums">{`${items.length} of ${CAP} photos`}</p>
        )}
        <p className="text-caption text-muted-foreground">{`This link works until ${request.until}.`}</p>
        <p className="text-caption text-muted-foreground">Sent with AutoMarketer</p>
      </div>
      <input
        ref={input}
        type="file"
        multiple
        accept="image/*"
        className="hidden"
        onChange={(e) => {
          pick(Array.from(e.target.files ?? []));
          e.target.value = "";
        }}
      />
      <ActionBar>
        <Button
          variant={items.length ? "secondary" : "default"}
          size="lg"
          className={items.length ? "" : "flex-1"}
          disabled={items.length >= CAP}
          onClick={() => input.current?.click()}
        >
          {items.length ? "Add more photos" : "Choose photos"}
        </Button>
        {sent > 0 && (
          <Button size="lg" className="flex-1" disabled={busy} onClick={() => setFinished(true)}>
            Done
          </Button>
        )}
      </ActionBar>
      <PrototypeStates hint="Make the next photo fail to send, or fill the page close to the 30-photo cap.">
        <PrototypeSwitch label="Fail the next file" checked={fail} onChange={setFail} />
        <PrototypeAction
          disabled={items.length + 29 > CAP}
          onClick={() =>
            uploads.addDone(
              Array.from({ length: 29 }, (_, i) => ({
                name: `sample-${i + 1}.jpg`,
                size: 1_800_000,
                thumb: samples[i % samples.length],
              })),
            )
          }
        >
          Add 29 sample photos
        </PrototypeAction>
      </PrototypeStates>
    </>,
  );
}
