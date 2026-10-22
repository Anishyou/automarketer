"use client";

import * as React from "react";
import { Camera, CircleCheck, Clock } from "lucide-react";
import { UploadQueue } from "@/components/assets/upload-queue";
import { PrototypeStates, PrototypeSwitch } from "@/components/prototype/prototype-states";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { initials } from "@/lib/utils";
import { useSimulatedUploads } from "@/app/prototype/simulated-uploads";

const CAP = 30;

type Request = {
  brandName: string;
  logo: string | null;
  shots: string[];
  pin: string | null;
  expired: boolean;
  until: string;
};

function BrandMark({ name, logo }: { name: string; logo: string | null }) {
  return (
    <Avatar size="lg" shape="square" aria-hidden>
      {logo && <AvatarImage src={logo} alt="" />}
      <AvatarFallback>{initials(name)}</AvatarFallback>
    </Avatar>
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

  const frame = (children: React.ReactNode) => (
    <main className="mx-auto flex min-h-dvh w-full max-w-md flex-col gap-6 px-4 py-8">
      {children}
    </main>
  );

  if (!request || request.expired)
    return frame(
      <div className="flex flex-col items-start gap-4">
        <Clock className="size-8 text-muted-foreground" aria-hidden />
        <h1 className="text-display">
          {request ? "This link has expired" : "This link doesn't work"}
        </h1>
        <p className="text-body text-muted-foreground">
          {request
            ? `Links work for 7 days. Ask ${sender.name} for a new one.`
            : "Check you opened the whole link, or ask the person who sent it."}
        </p>
        {request && (
          <Button asChild variant="secondary" size="lg" className="w-full">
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
        <BrandMark name={request.brandName} logo={request.logo} />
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
            className="tabular-nums"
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
        <Button type="submit" size="lg" className="w-full">
          Continue
        </Button>
      </form>,
    );

  const items = uploads.items;
  const sent = items.filter((i) => i.status === "done").length;
  const busy = items.some((i) => i.status === "uploading");

  if (finished)
    return frame(
      <div className="flex flex-col items-start gap-4">
        <CircleCheck className="size-12 text-success" aria-hidden />
        <h1 className="text-display">{`Thanks, ${request.brandName} has your photos`}</h1>
        <p className="text-body text-muted-foreground">
          {`${sent} ${sent === 1 ? "photo" : "photos"} sent. You can close this page.`}
        </p>
        <Button
          variant="secondary"
          size="lg"
          className="w-full"
          onClick={() => {
            uploads.clear(() => true);
            setCapped(null);
            setFinished(false);
          }}
        >
          Send more photos
        </Button>
      </div>,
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
  };

  return frame(
    <>
      <div className="flex flex-col items-start gap-4">
        <BrandMark name={request.brandName} logo={request.logo} />
        <h1 className="text-display">{`Send photos to ${request.brandName}`}</h1>
        <p className="text-body text-muted-foreground">
          {`${sender.name} is setting up ${request.brandName}'s posts and would love a few real photos.`}
        </p>
      </div>
      <Card>
        <h2 className="text-headline">What to send</h2>
        <ul className="flex flex-col gap-2">
          {request.shots.map((s) => (
            <li key={s} className="flex items-center gap-2 text-body">
              <Camera className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              {s}
            </li>
          ))}
        </ul>
        <p className="text-caption text-muted-foreground">
          Phone photos are fine. Daylight works best.
        </p>
      </Card>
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
        <UploadQueue items={items} doneLabel="Sent" thumbSize="lg" onRetry={uploads.retry} />
      )}
      <p className="sr-only" aria-live="polite">
        {items.length ? `${sent} of ${items.length} sent` : ""}
      </p>
      <div className="flex flex-col gap-3">
        {items.length > 0 && (
          <p className="text-caption text-muted-foreground tabular-nums">{`${items.length} of ${CAP} photos`}</p>
        )}
        <Button
          variant={items.length ? "secondary" : "default"}
          size="lg"
          className="w-full"
          disabled={items.length >= CAP}
          onClick={() => input.current?.click()}
        >
          {items.length ? "Add more photos" : "Choose photos"}
        </Button>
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
        {sent > 0 && (
          <Button size="lg" className="w-full" disabled={busy} onClick={() => setFinished(true)}>
            Done
          </Button>
        )}
      </div>
      <p className="text-caption text-muted-foreground">{`This link works until ${request.until}.`}</p>
      <p className="text-caption text-muted-foreground">Sent with AutoMarketer</p>
      <PrototypeStates>
        <PrototypeSwitch label="Fail the next file" checked={fail} onChange={setFail} />
        <Button
          variant="outline"
          size="sm"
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
        </Button>
      </PrototypeStates>
    </>,
  );
}
